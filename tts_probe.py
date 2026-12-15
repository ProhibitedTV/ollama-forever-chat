"""Private, finite two-turn Qwen benchmark with independent GPU sampling.

No audio device, OBS connection, network streaming, or host generation.
Use an isolated programmed session containing exactly two fresh real turns.
"""
import argparse
from contextlib import closing
from datetime import datetime,timezone
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import sys
from time import monotonic,sleep

from programming import Program
from speaker_guard import assert_committed,word_count
from station_health import sample_gpu


def validate_session(database,session):
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
        db.execute("BEGIN")
        row=db.execute("SELECT s.next_turn,p.config FROM sessions s JOIN programs p ON p.session_id=s.id WHERE s.id=?",(session,)).fetchone()
        if row is None or row[0]!=2:raise ValueError("Use a private programmed session with exactly two committed turns")
        hosts=tuple(h.name for h in Program.from_json(row[1]).hosts)
        rows=db.execute("SELECT number,slot,text FROM turns WHERE session_id=? ORDER BY number",(session,)).fetchall()
        if [(n,s) for n,s,_ in rows]!=[(0,0),(1,1)]:raise ValueError("Expected alternating committed turns")
        for n,s,line in rows:assert_committed(line,hosts,s)
        return [word_count(line) for _,_,line in rows]


def summarize(samples,lines,words,exit_code,timed_out,elapsed):
    """A sampled total-device peak is not a process allocation high-water mark."""
    peaks={}
    baseline={}
    successful=0
    for sample in samples:
        if not sample["gpu"]:continue
        if sample["phase"]=="render":successful+=1
        for g in sample["gpu"]:
            key=str(g["index"])
            peaks[key]=max(peaks.get(key,0),g["memory_used_mib"])
            if sample["phase"]=="baseline":baseline[key]=g["memory_used_mib"]
    turns=[]
    for line in lines:
        try:event=json.loads(line)
        except ValueError:continue
        if not isinstance(event,dict) or "render_elapsed_seconds" not in event:continue
        fields=("turn","agent","words","created","render_elapsed_seconds","caption_end_seconds","render_to_speech_ratio")
        if not all(k in event for k in fields):continue
        turns.append({k:event[k] for k in fields})
    valid=(len(turns)==2 and [t["turn"] for t in turns]==[0,1]
           and [t["agent"] for t in turns]==["A","B"]
           and [t["words"] for t in turns]==words
           and all(t["created"] is True and all(type(t[k]) in (float,int) and math.isfinite(t[k]) and t[k]>=0
                   for k in ("render_elapsed_seconds","caption_end_seconds","render_to_speech_ratio"))
                   and t["caption_end_seconds"]>0 for t in turns))
    return {"schema":"night-signal-tts-probe-v1","exit_code":exit_code,"timed_out":timed_out,
            "elapsed_seconds":round(elapsed,3),"expected_words":words,"turns":turns,
            "gpu_baseline_mib":baseline,"gpu_sampled_peak_total_device_mib":peaks,
            "successful_render_samples":successful,"sample_errors":sum(not s["gpu"] for s in samples),
            "complete":bool(exit_code==0 and not timed_out and valid),
            "gpu_evidence_available":bool(baseline and successful)}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("db","output","model","nvidia-smi"):
        p.add_argument("--"+name,type=Path,required=True)
    for name in ("session","voice-a","voice-b"):
        p.add_argument("--"+name,required=True)
    p.add_argument("--device",default="cuda:0")
    p.add_argument("--language",default="English")
    p.add_argument("--deadline",type=int,default=440,help="Total two-turn deadline in seconds")
    p.add_argument("--confirm-off-air",action="store_true",required=True)
    a=p.parse_args(argv)
    if not 30<=a.deadline<=900:p.error("Deadline must be 30–900 seconds")
    executable=a.nvidia_smi.resolve(strict=True)
    model=a.model.resolve(strict=True)
    if not executable.is_file() or not model.is_dir():p.error("Trusted NVIDIA executable and local model directory required")
    if a.output.resolve().is_relative_to(model):p.error("Output must not be inside model directory")
    words=validate_session(a.db,a.session)
    # Exclusive new directory ensures no cached audio or overwritten evidence.
    output=a.output.resolve()
    output.mkdir()
    worker=Path(__file__).resolve().with_name("audio_worker.py")
    command=[sys.executable,"-u",str(worker),"--db",str(a.db.resolve()),"--session",a.session,
             "--output",str(output/"audio"),"--model",str(model),"--device",a.device,
             "--language",a.language,"--voice-a",a.voice_a,"--voice-b",a.voice_b,"--turns","2"]
    samples=[]
    started=monotonic()
    timed_out=False
    interrupted=False
    with (output/"gpu.jsonl").open("x",encoding="utf-8") as gpu:
        def sample(phase):
            try:value=sample_gpu(executable)
            except Exception:value=None
            data={"phase":phase,"elapsed_seconds":round(monotonic()-started,3),
                  "utc":datetime.now(timezone.utc).isoformat(),"gpu":value}
            samples.append(data)
            gpu.write(json.dumps(data)+"\n");gpu.flush()
        sample("baseline")
        started=monotonic()
        with (output/"worker.jsonl").open("x",encoding="utf-8") as stdout,(output/"worker.stderr.log").open("x",encoding="utf-8") as stderr:
            child=subprocess.Popen(command,stdout=stdout,stderr=stderr)
            try:
                while child.poll() is None:
                    if monotonic()-started>=a.deadline:
                        timed_out=True
                        break
                    sample("render")
                    if child.poll() is None:sleep(1)
            except KeyboardInterrupt:
                interrupted=True
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill();child.wait(timeout=5)
        elapsed=monotonic()-started
    summary=summarize(samples,(output/"worker.jsonl").read_text(encoding="utf-8",errors="replace").splitlines(),
                      words,child.returncode,timed_out,elapsed)
    summary["interrupted"]=interrupted
    if interrupted:summary["complete"]=False
    (output/"report.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2))
    return 0 if summary["complete"] and summary["gpu_evidence_available"] else 1


if __name__=="__main__":raise SystemExit(main())
