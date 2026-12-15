"""Content-free persistent audio submission health, not proof of OBS delivery."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
from threading import Event,Thread
import tempfile
from time import monotonic

SCHEMA="night-signal-playout-health-v1"
PHASES=("starting","speech","break","bumper","reserve","stopped","failed")
PRODUCER=("starting","preparing","retrying","awaiting_output","acknowledging","stopped","failed")
COUNTERS=("frames","reserve_frames","events","underflows","retries")


def read(path,*,now=None):
    try:
        with Path(path).open("rb") as f:raw=f.read(8193)
        if len(raw)>8192:return None
        d=json.loads(raw)
        if (not isinstance(d,dict) or set(d) not in ({"schema","updated_at","phase","producer",*COUNTERS},{"schema","updated_at","phase","producer","pid",*COUNTERS})
                or d["schema"]!=SCHEMA or d["phase"] not in PHASES or d["producer"] not in PRODUCER
                or any(type(d[k]) is not int or not 0<=d[k]<=10**15 for k in COUNTERS)
                or d["reserve_frames"]>d["frames"]
                or ("pid" in d and (type(d["pid"]) is not int or not 0<d["pid"]<2**32))):return None
        stamp=datetime.fromisoformat(d["updated_at"])
        if stamp.tzinfo is None:return None
        age=((now or datetime.now(timezone.utc))-stamp).total_seconds()
        if age < -5:return None
        d["age_seconds"]=round(max(0,age),1)
        d["stale"]=age>5
        return d
    except (OSError,ValueError,TypeError,OverflowError):return None


class Publisher:
    def __init__(self,path,pump,producer,*,clock=monotonic):
        self.path=Path(path).resolve()
        if self.path.exists() and read(self.path) is None:
            raise ValueError("Dedicated playout health path required")
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.pump,self.producer,self.clock=pump,producer,clock
        self.stop=Event()
        self.failed=Event()
        self.last=None
        self.thread=Thread(target=self.run,daemon=True)

    def write(self,phase,snapshot):
        frames,_,_,reserve,events,underflows=snapshot or (0,0,"starting",0,0,0)
        data=dict(schema=SCHEMA,updated_at=datetime.now(timezone.utc).isoformat(),
            phase=phase,producer=self.producer.state,pid=os.getpid(),frames=frames,reserve_frames=reserve,
            events=events,underflows=underflows,retries=self.producer.retries)
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=self.path.parent,delete=False) as f:
                tmp=Path(f.name);json.dump(data,f,allow_nan=False);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path)
        finally:
            if tmp:tmp.unlink(missing_ok=True)

    def publish_once(self):
        snapshot=self.pump.health_snapshot
        if snapshot is None or snapshot==self.last or self.clock()-snapshot[1]>2:return False
        self.write(snapshot[2],snapshot)
        self.last=snapshot
        return True

    def run(self):
        try:
            while not self.stop.is_set():
                self.publish_once()
                self.stop.wait(.5)
        except Exception:self.failed.set()

    def start(self):
        self.write("starting",None)
        self.thread.start()

    def close(self,success):
        self.stop.set()
        self.thread.join(timeout=3)
        if self.thread.is_alive():self.failed.set();return
        try:
            self.write("stopped" if success and not self.failed.is_set() else "failed",self.pump.health_snapshot)
        except Exception:self.failed.set()
