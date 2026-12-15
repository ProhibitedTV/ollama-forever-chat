"""Off-air station process supervisor; never launches OBS or public streaming."""
import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import tempfile
from time import monotonic,sleep
from playout_health import read as read_playout_health

SCHEMA="night-signal-supervisor-v1"
ROOT=Path(__file__).resolve().parent
SCRIPTS={"hosts":"service.py","tts":"audio_worker.py","callers":"call_console.py",
         "dashboard":"dashboard.py","telemetry":"station_health.py","voicemail":"voicemail.py","playout":"persistent_playout.py","presentation":"presentation.py"}
STATES=("starting","running","backoff","stopped","exhausted","failed","terminating")
OUTCOMES={"completed":0,"degraded":1,"disk_guard":1,"interrupted":130,"supervisor_error":1}
# Host exit 1 represents permanent failure; retry only its documented temporary status.
RETRY_CODES={"hosts":{75},"callers":{75},"tts":{1},"dashboard":{1},"telemetry":{1},"voicemail":{75},"playout":{75},"presentation":{1}}


@dataclass(frozen=True)
class Spec:
    role:str
    args:tuple
    retries:int=5
    heartbeat:Path | None=None
    target_frames:int=0


def load_config(path):
    with Path(path).open("rb") as f:
        raw=f.read(65537)
    if len(raw)>65536:raise ValueError("Oversized configuration")
    data=json.loads(raw)
    if not isinstance(data,dict) or set(data)!={"services"} or not isinstance(data["services"],list):
        raise ValueError("Invalid configuration")
    specs=[]
    for item in data["services"]:
        if (not isinstance(item,dict) or set(item)-{"role","args","retries"}
                or not {"role","args"}<=set(item)):
            raise ValueError("Invalid service")
        role,args,retries=item["role"],item["args"],item.get("retries",5)
        if (not isinstance(role,str) or role not in SCRIPTS
                or any(s.role==role for s in specs) or not isinstance(args,list)
                or len(args)>80 or any(not isinstance(a,str) or not a or len(a)>4096 or "\0" in a for a in args)
                or type(retries) is not int or not 0<=retries<=10):
            raise ValueError("Invalid service arguments")
        if role=="callers" and "--autonomous" not in args:
            raise ValueError("Supervised caller service must be autonomous")
        heartbeat=None
        target_frames=0
        if role=="playout":
            # Require unambiguous flags; never use a fixed evidence WAV on restart.
            if ("--confirm-off-air" not in args or "--reference" in args
                    or any(a.startswith("--reference=") or a.startswith("--playout-health=")
                           or a.startswith("--seconds=") for a in args)
                    or args.count("--playout-health")!=1 or args.count("--seconds")!=1):
                raise ValueError("Supervised playout requires explicit off-air health and seconds, no fixed reference")
            try:
                heartbeat=Path(args[args.index("--playout-health")+1])
                seconds=int(args[args.index("--seconds")+1])
            except (IndexError,ValueError):
                raise ValueError("Invalid playout heartbeat or duration") from None
            if not heartbeat.is_absolute() or not 10<=seconds<=3600:
                raise ValueError("Use an absolute heartbeat path and bounded rehearsal duration")
            heartbeat=heartbeat.resolve()
            target_frames=seconds*48000
        specs.append(Spec(role,tuple(args),retries,heartbeat,target_frames))
    if not specs:raise ValueError("At least one service required")
    if {"callers","voicemail"}<={s.role for s in specs}:
        raise ValueError("Choose either live callers or voicemail, not both")
    return specs


class Child:
    def __init__(self,spec):
        self.spec=spec
        self.process=None
        self.state="starting"
        self.started=None
        self.next_start=0
        self.restarts=0
        self.failures=0
        self.exit_code=None
        self.last_frames=0
        self.last_progress=None
        self.termination_started=None
        self.kill_sent=False

    def fail(self,now,code):
        self.exit_code=code
        self.process=None
        if code==0:
            self.state="stopped"
            return
        if code not in RETRY_CODES[self.spec.role]:
            self.state="failed"
            return
        if self.failures>=self.spec.retries:
            self.state="exhausted"
            return
        self.failures+=1
        self.next_start=now+min(60,2**self.failures)
        self.state="backoff"

    def watchdog(self,now):
        if self.spec.heartbeat is None:return
        data=read_playout_health(self.spec.heartbeat)
        if (data and not data['stale'] and data.get('pid')==self.process.pid
                and data['phase'] in ('speech','break','bumper','reserve')
                and data['frames']>self.last_frames):
            self.last_frames=data['frames']
            self.last_progress=now
        # Generous startup and finalization grace; ordinary stalls get 20 s.
        grace=120 if self.last_frames==0 or self.last_frames>=self.spec.target_frames else 20
        if now-self.last_progress>=grace:
            self.state='terminating'
            self.termination_started=now
            try:self.process.terminate()
            except OSError:pass

    def tick(self,now,launch):
        if self.process is not None:
            code=self.process.poll()
            if self.state=='terminating':
                if code is not None:
                    self.fail(now,75)
                elif now-self.termination_started>=5 and not self.kill_sent:
                    self.kill_sent=True
                    try:self.process.kill()
                    except OSError:pass
                return
            if code is None:
                self.watchdog(now)
                # A sustained healthy run resets consecutive failure budget.
                if now-self.started>=600 and self.state=='running' and (self.spec.heartbeat is None or now-self.last_progress<5):self.failures=0
                return
            if now-self.started>=600:self.failures=0
            self.fail(now,code)
            return
        if self.state not in ("starting","backoff") or now<self.next_start:
            return
        retry=self.state=="backoff"
        if retry:self.restarts+=1
        try:
            self.process=launch(self.spec)
            self.started=now
            self.last_progress=now
            self.last_frames=0
            self.kill_sent=False
            self.termination_started=None
            self.state="running"
        except OSError:
            # A missing executable or invalid working directory is configuration failure.
            self.state="failed"
            self.exit_code=None

    def report(self,now):
        return {"role":self.spec.role,"state":self.state,"restarts":self.restarts,
                "consecutive_failures":self.failures,"exit_code":self.exit_code,
                "uptime_seconds":round(max(0,now-self.started),1) if self.process is not None else 0,
                "retry_in_seconds":round(max(0,self.next_start-now),1) if self.state=="backoff" else 0}


def launch(spec):
    # No shell, no arbitrary scripts, no public broadcasting commands.
    # Pass only role-specific Night Signal secrets.
    env={k:v for k,v in os.environ.items() if not k.startswith("NIGHT_SIGNAL_")}
    needed={"hosts":("NIGHT_SIGNAL_HOST_KEY",),
            "callers":("NIGHT_SIGNAL_HOST_KEY","NIGHT_SIGNAL_CALLER_INVITE"),
            "voicemail":("NIGHT_SIGNAL_HOST_KEY","NIGHT_SIGNAL_CALLER_INVITE"),
            "telemetry":("NIGHT_SIGNAL_OBS_PASSWORD",)}.get(spec.role,())
    for key in needed:
        if key in os.environ:env[key]=os.environ[key]
    # Host stdout contains dialogue; caller stdout may contain local credentials.
    # Discard output rather than unintentionally persist it in supervisor logs.
    return subprocess.Popen([sys.executable,"-u",str(ROOT/SCRIPTS[spec.role]),*spec.args],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def read(path,*,now=None):
    try:
        with Path(path).open("rb") as f:raw=f.read(16385)
        if len(raw)>16384:return None
        d=json.loads(raw)
        if (not isinstance(d,dict) or set(d) not in ({"schema","updated_at","services"},{"schema","updated_at","services","result"})
                or d["schema"]!=SCHEMA or not isinstance(d["services"],list)
                or not 1<=len(d["services"])<=len(SCRIPTS)):return None
        if "result" in d:
            result=d["result"]
            if (not isinstance(result,dict) or set(result)!={"reason","exit_code"}
                    or not isinstance(result["reason"],str) or result["reason"] not in OUTCOMES
                    or type(result["exit_code"]) is not int or result["exit_code"]!=OUTCOMES[result["reason"]]):return None
        roles=set()
        for s in d["services"]:
            if (not isinstance(s,dict) or set(s)!={"role","state","restarts","consecutive_failures","exit_code","uptime_seconds","retry_in_seconds"}
                    or s["role"] not in SCRIPTS or s["role"] in roles or s["state"] not in STATES
                    or any(type(s[k]) is not int or not 0<=s[k]<=10**12 for k in ("restarts","consecutive_failures"))
                    or (s["exit_code"] is not None and (type(s["exit_code"]) is not int or abs(s["exit_code"])>2**32))
                    or any(type(s[k]) not in (int,float) or not 0<=s[k]<=10**12 for k in ("uptime_seconds","retry_in_seconds"))):return None
            roles.add(s["role"])
        stamp=datetime.fromisoformat(d["updated_at"])
        if stamp.tzinfo is None:return None
        age=((now or datetime.now(timezone.utc))-stamp).total_seconds()
        if age < -5:return None
        d["age_seconds"]=round(max(0,age),1)
        d["stale"]=age>10
        return d
    except (OSError,ValueError,TypeError,OverflowError):return None


def publish(path,children,now,*,reason=None):
    data={"schema":SCHEMA,"updated_at":datetime.now(timezone.utc).isoformat(),
          "services":[c.report(now) for c in children]}
    if reason is not None:data["result"]={"reason":reason,"exit_code":OUTCOMES[reason]}
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            json.dump(data,f,allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp:tmp.unlink(missing_ok=True)


def stop_children(children):
    active=[c for c in children if c.process is not None]
    for c in active:
        if c.process.poll() is None:
            try:c.process.terminate()
            except OSError:pass
    deadline=monotonic()+5
    for c in active:
        try:c.process.wait(timeout=max(0,deadline-monotonic()))
        except subprocess.TimeoutExpired:
            c.process.kill()
            c.process.wait(timeout=3)
        c.process=None
        c.state="stopped"
    for c in children:
        if c.state in ("starting","backoff"):c.state="stopped"


def rehearsal_result(children):
    """Return terminal status when playout ends; never confuse a failed sink with success."""
    player=next((c for c in children if c.spec.role=="playout"),None)
    if player is None:raise ValueError("Rehearsal requires playout role")
    if player.state in ("failed","exhausted"):return 1
    if player.state=="stopped":
        # A restarted player may complete a fresh full duration, but that
        # cannot establish continuity of the original rehearsal. Producer
        # restarts are expected; all other roles must be running at completion.
        return int(player.restarts>0 or any(c is not player and c.state!="running" for c in children))
    return None


def disk_safe(paths,minimum_gib):
    """Fail closed if monitored volume free space cannot be verified."""
    try:
        return all(shutil.disk_usage(path).free>=minimum_gib*1024**3 for path in paths)
    except OSError:return False


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config",type=Path,required=True)
    p.add_argument("--health",type=Path,required=True)
    p.add_argument("--stop-with-playout",action="store_true",help="Stop all rehearsal services when finite playout ends")
    p.add_argument("--disk-path",type=Path,action="append",default=[])
    p.add_argument("--minimum-free-gib",type=int,default=10)
    a=p.parse_args(argv)
    if not 2<=a.minimum_free_gib<=1000 or any(not q.is_absolute() or not q.is_dir() for q in a.disk_path):
        p.error("Invalid runtime disk guard configuration")
    specs=load_config(a.config)
    if a.stop_with_playout and not any(s.role=="playout" for s in specs):
        p.error("Rehearsal requires playout role")
    path=a.health.resolve()
    if path.exists() and read(path) is None:
        p.error("Dedicated supervisor health path required")
    path.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive local lease. A crash leaves it behind: verify no children remain
    # before an operator removes the lease. Never silently duplicate generators.
    lease=path.with_name(path.name+".lock")
    try:
        with lease.open("x",encoding="ascii") as f:f.write(str(os.getpid())+"\n")
    except FileExistsError:
        p.error("Supervisor lease exists; verify previous process and children")
    children=[Child(s) for s in specs]
    def terminate(*_):raise KeyboardInterrupt
    previous=signal.signal(signal.SIGTERM,terminate)
    reason="supervisor_error"
    try:
        while True:
            now=monotonic()
            if a.disk_path and not disk_safe(a.disk_path,a.minimum_free_gib):
                print("Station stopped: runtime disk guard",file=sys.stderr,flush=True)
                reason="disk_guard"
                return 1
            for c in children:c.tick(now,launch)
            publish(path,children,now)
            if a.stop_with_playout:
                result=rehearsal_result(children)
                if result is not None:
                    reason="completed" if result==0 else "degraded"
                    return result
            if all(c.state in ("stopped","failed","exhausted") for c in children):
                reason="degraded" if any(c.state!="stopped" for c in children) else "completed"
                return OUTCOMES[reason]
            sleep(1)
    except KeyboardInterrupt:
        reason="interrupted"
        return 130
    finally:
        try:
            stop_children(children)
            publish(path,children,monotonic(),reason=reason)
        finally:
            signal.signal(signal.SIGTERM,previous)
        # If child termination raises, preserve the lease for manual inspection.
        lease.unlink(missing_ok=True)


if __name__=="__main__":
    raise SystemExit(main())
