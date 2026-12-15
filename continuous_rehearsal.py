"""Build one continuous off-air OBS audio source and measure captured dropouts."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import wave
from array import array
import sys

RATE=48000
MAX_FRAMES=RATE*3600
BLOCK=8192
KINDS=("speech","break","bumper")


def hashfile(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()


def pcm(path):
    f=wave.open(str(path),"rb")
    if (f.getframerate(),f.getnchannels(),f.getsampwidth(),f.getcomptype())!=(RATE,2,2,"NONE") or not 0<f.getnframes()<=MAX_FRAMES:
        f.close()
        raise ValueError("Expected bounded 48 kHz stereo signed 16-bit WAV")
    return f


def event_info(root,sequence):
    folder=(root/f"{sequence:012d}").resolve(strict=True)
    if not folder.is_relative_to(root):raise ValueError("Event escapes source directory")
    info_path=folder/"event.json"
    with info_path.open("rb") as f: raw=f.read(65537)
    if len(raw)>65536:raise ValueError("Oversized event")
    d=json.loads(raw)
    e=d["event"]
    if (d["schema"]!=1 or e["sequence"]!=sequence or e["kind"] not in KINDS
            or d["sample_rate"]!=RATE or d["channels"]!=2 or type(d["frames"]) is not int
            or not 0<d["frames"]<=RATE*601 or not isinstance(d["session"],str)
            or not isinstance(d["journal"],str)):
        raise ValueError("Invalid recorded event")
    path=(folder/"audio.wav").resolve(strict=True)
    if not path.is_relative_to(folder) or hashfile(path)!=d["audio_sha256"]:
        raise ValueError("Recorded audio checksum mismatch")
    return d,path


def assemble(root,output,*,start=0,count):
    """Copy PCM frame-for-frame; no resampling, fades, or scene-dependent audio."""
    root=Path(root).resolve(strict=True)
    output=Path(output).resolve()
    if type(start) is not int or not 0<=start<10**12 or type(count) is not int or not 1<=count<=1000 or start+count>10**12:
        raise ValueError("Invalid event range")
    if output.exists() or output.is_relative_to(root):
        raise ValueError("Choose a new output directory outside event source")
    output.parent.mkdir(parents=True,exist_ok=True)
    timeline=[]
    cursor=0
    identity=None
    with tempfile.TemporaryDirectory(prefix=".continuous-",dir=output.parent) as tmp:
        stage=Path(tmp)/"bundle"
        stage.mkdir()
        audio=stage/"continuous.wav"
        with wave.open(str(audio),"wb") as dest:
            dest.setnchannels(2);dest.setsampwidth(2);dest.setframerate(RATE)
            for sequence in range(start,start+count):
                d,path=event_info(root,sequence)
                current=(d["session"],d["journal"])
                if identity is None:identity=current
                if current!=identity or cursor+d["frames"]>MAX_FRAMES:
                    raise ValueError("Mixed journals or duration over one hour")
                with pcm(path) as source:
                    if source.getnframes()!=d["frames"]:raise ValueError("Frame mismatch")
                    left=d["frames"]
                    while left:
                        n=min(left,BLOCK); raw=source.readframes(n)
                        if len(raw)!=n*4:raise ValueError("Truncated event PCM")
                        dest.writeframesraw(raw);left-=n
                if hashfile(path)!=d["audio_sha256"]:raise ValueError("Source changed during assembly")
                timeline.append({"sequence":sequence,"phase":d["event"]["kind"],
                                 "start_frame":cursor,"end_frame":cursor+d["frames"]})
                cursor+=d["frames"]
        report={"schema":1,"sample_rate":RATE,"channels":2,"frames":cursor,
                "audio_sha256":hashfile(audio),"events":timeline}
        (stage/"timeline.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        if output.exists():raise FileExistsError(output)
        os.rename(stage,output)
    return report


def rms_db(raw):
    a=array("h");a.frombytes(raw)
    if sys.byteorder=="big":a.byteswap()
    if not a:return -120
    rms=math.sqrt(sum(x*x for x in a)/len(a))/32768
    return max(-120,20*math.log10(rms)) if rms else -120


def compare(reference,capture,*,offset_frames=0,window_ms=250,active_db=-40,silent_db=-60,min_gap_seconds=1):
    """Find reference-active windows missing from aligned capture.

    This detects dropouts, not every timing or mix defect. Offset is supplied
    from a measured sync marker; no automatic alignment or amplitude fitting.
    """
    if (type(offset_frames) is not int or not 0<=offset_frames<=RATE*60
            or type(window_ms) is not int or not 100<=window_ms<=1000
            or not -100<=silent_db<active_db<=0 or not .25<=min_gap_seconds<=30):
        raise ValueError("Invalid comparison settings")
    win=RATE*window_ms//1000
    intervals=[];start=None;active=missing=checked=0
    with pcm(reference) as ref,pcm(capture) as cap:
        if cap.getnframes()<offset_frames+ref.getnframes():
            raise ValueError("Capture does not cover complete aligned reference")
        cap.setpos(offset_frames)
        remaining=ref.getnframes()
        while remaining:
            n=min(win,remaining)
            a,b=ref.readframes(n),cap.readframes(n)
            if len(a)!=n*4 or len(b)!=n*4:raise ValueError("Truncated comparison PCM")
            expected=rms_db(a)>=active_db
            lost=expected and rms_db(b)<=silent_db
            if expected:active+=n
            if lost:
                missing+=n
                if start is None:start=checked
            elif start is not None:
                if checked-start>=RATE*min_gap_seconds:
                    intervals.append({"start_seconds":start/RATE,"end_seconds":checked/RATE})
                start=None
            checked+=n;remaining-=n
        if start is not None and checked-start>=RATE*min_gap_seconds:
            intervals.append({"start_seconds":start/RATE,"end_seconds":checked/RATE})
    return {"checked_seconds":checked/RATE,"reference_active_seconds":active/RATE,
            "missing_active_seconds":missing/RATE,"gaps":intervals,
            "passed":active>0 and not intervals,"offset_frames":offset_frames,
            "window_ms":window_ms,"active_dbfs":active_db,"silent_dbfs":silent_db,
            "min_gap_seconds":min_gap_seconds}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("assemble")
    a.add_argument("--events-dir",required=True,type=Path)
    a.add_argument("--output",required=True,type=Path)
    a.add_argument("--start",type=int,default=0)
    a.add_argument("--count",type=int,required=True)
    c=sub.add_parser("compare")
    c.add_argument("--reference",required=True,type=Path)
    c.add_argument("--capture",required=True,type=Path)
    c.add_argument("--offset-frames",required=True,type=int)
    c.add_argument("--min-gap-seconds",type=float,default=1)
    args=p.parse_args(argv)
    if args.command=="assemble":
        result=assemble(args.events_dir,args.output,start=args.start,count=args.count)
    else:
        result=compare(args.reference,args.capture,offset_frames=args.offset_frames,
                       min_gap_seconds=args.min_gap_seconds)
    print(json.dumps(result,indent=2))
    return 0 if args.command=="assemble" or result["passed"] else 1


if __name__=="__main__":
    raise SystemExit(main())
