"""Optional local read-only station hardware and OBS telemetry."""
import argparse
import csv
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
from time import sleep

SCHEMA="night-signal-station-health-v1"
GPU_FIELDS=("index","temperature_c","utilization_pct","memory_used_mib","memory_total_mib")
OBS_FIELDS=("streaming","reconnecting","recording","fps","render_skipped","output_skipped",
            "stream_duration_ms","stream_bytes","stream_skipped","stream_frames")


def number(v,limit=10**15):
    return type(v) in (int,float) and math.isfinite(v) and 0<=v<=limit


def valid_gpu(g):
    return (isinstance(g,dict) and set(g)==set(GPU_FIELDS)
            and all(type(g[k]) is int and 0<=g[k]<=10**8 for k in GPU_FIELDS if k!="temperature_c")
            and g["index"]<64 and number(g["temperature_c"],150) and g["utilization_pct"]<=100
            and 0<g["memory_total_mib"] and g["memory_used_mib"]<=g["memory_total_mib"])


def parse_gpu(text):
    rows=[]
    for row in csv.reader(text.splitlines()):
        if len(row)!=5 or len(rows)>=16:
            raise ValueError("Invalid GPU sample")
        g=dict(zip(GPU_FIELDS,(float(x.strip()) if k=="temperature_c" else int(x.strip()) for k,x in zip(GPU_FIELDS,row))))
        if not valid_gpu(g) or any(r["index"]==g["index"] for r in rows):
            raise ValueError("Invalid GPU metrics")
        rows.append(g)
    if not rows:
        raise ValueError("No GPU metrics")
    return rows


def sample_gpu(executable):
    result=subprocess.run([str(executable),
        "--query-gpu=index,temperature.gpu,utilization.gpu,memory.used,memory.total",
        "--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=4,check=True)
    if len(result.stdout)>8192:
        raise ValueError("Oversized GPU sample")
    return parse_gpu(result.stdout)


def valid_obs(o):
    return (isinstance(o,dict) and set(o)==set(OBS_FIELDS)
            and all(type(o[k]) is bool for k in ("streaming","reconnecting","recording"))
            and number(o["fps"],1000)
            and all(type(o[k]) is int and number(o[k]) for k in OBS_FIELDS[4:])
            and o["stream_skipped"]<=o["stream_frames"])


def sample_obs(port,password):
    # Only these three read-only OBS WebSocket v5 requests are used.
    import obsws_python
    client=obsws_python.ReqClient(host="127.0.0.1",port=port,password=password,timeout=3)
    try:
        stream=client.send("GetStreamStatus",raw=True)
        record=client.send("GetRecordStatus",raw=True)
        stats=client.send("GetStats",raw=True)
        out={"streaming":stream["outputActive"],"reconnecting":stream["outputReconnecting"],
             "recording":record["outputActive"],"fps":stats["activeFps"],
             "render_skipped":stats["renderSkippedFrames"],"output_skipped":stats["outputSkippedFrames"],
             "stream_duration_ms":stream["outputDuration"],"stream_bytes":stream["outputBytes"],
             "stream_skipped":stream["outputSkippedFrames"],"stream_frames":stream["outputTotalFrames"]}
        if not valid_obs(out):
            raise ValueError("Invalid OBS metrics")
        return out
    finally:
        client.disconnect()


def collect(gpu=None,obs=None):
    data={"schema":SCHEMA,"updated_at":None}
    for key,sample in (("gpu",gpu),("obs",obs)):
        if sample is None:
            data[key]={"state":"not_configured","value":None}
            continue
        try:
            value=sample()
            if key=="gpu":
                if not isinstance(value,list) or not 1<=len(value)<=16 or not all(valid_gpu(g) for g in value):
                    raise ValueError("Invalid GPU data")
            elif not valid_obs(value):
                raise ValueError("Invalid OBS data")
            data[key]={"state":"ok","value":value}
        except Exception:
            # Never publish exceptions, connection credentials or source names.
            data[key]={"state":"unavailable","value":None}
    data["updated_at"]=datetime.now(timezone.utc).isoformat()
    return data


def read(path,*,now=None):
    try:
        with Path(path).open("rb") as f:
            raw=f.read(16385)
        if len(raw)>16384:
            return None
        d=json.loads(raw)
        if not isinstance(d,dict) or set(d)!={"schema","updated_at","gpu","obs"} or d["schema"]!=SCHEMA:
            return None
        for key in ("gpu","obs"):
            part=d[key]
            if not isinstance(part,dict) or set(part)!={"state","value"} or part["state"] not in ("ok","not_configured","unavailable"):
                return None
            value=part["value"]
            if part["state"]!="ok":
                if value is not None:return None
            elif key=="gpu":
                if (not isinstance(value,list) or not 1<=len(value)<=16 or not all(valid_gpu(g) for g in value)
                        or len({g["index"] for g in value})!=len(value)):return None
            elif not valid_obs(value):return None
        stamp=datetime.fromisoformat(d["updated_at"])
        if stamp.tzinfo is None:return None
        age=((now or datetime.now(timezone.utc))-stamp).total_seconds()
        if age < -5:return None
        d["age_seconds"]=round(max(age,0),1)
        d["stale"]=age>30
        return d
    except (OSError,TypeError,ValueError,OverflowError):
        return None


def publish(path,data):
    path=Path(path)
    if path.exists() and read(path) is None:
        raise ValueError("Refusing to overwrite unrelated or invalid health file")
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
            temporary=Path(f.name)
            json.dump(data,f,allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary,path)
    finally:
        if temporary:temporary.unlink(missing_ok=True)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--nvidia-smi",type=Path,help="Explicit trusted nvidia-smi executable")
    p.add_argument("--obs-port",type=int,help="Local authenticated OBS WebSocket port")
    p.add_argument("--interval",type=float,default=5)
    p.add_argument("--once",action="store_true")
    a=p.parse_args(argv)
    if not math.isfinite(a.interval) or not 2<=a.interval<=10:
        p.error("Interval must be 2–10 seconds")
    if a.nvidia_smi is None and a.obs_port is None:
        p.error("Configure at least one telemetry source")
    gpu=obs=None
    if a.nvidia_smi:
        executable=a.nvidia_smi.resolve(strict=True)
        if not executable.is_file():p.error("Invalid NVIDIA executable")
        gpu=lambda:sample_gpu(executable)
    if a.obs_port is not None:
        password=os.environ.get("NIGHT_SIGNAL_OBS_PASSWORD")
        if not 1<=a.obs_port<=65535 or not password:p.error("Local OBS port and password required")
        obs=lambda:sample_obs(a.obs_port,password)
    try:
        while True:
            publish(a.output,collect(gpu,obs))
            if a.once:return 0
            sleep(a.interval)
    except KeyboardInterrupt:
        return 0


if __name__=="__main__":
    raise SystemExit(main())
