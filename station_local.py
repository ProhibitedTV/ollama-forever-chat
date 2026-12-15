"""One local Night Signal configuration for a bounded off-air rehearsal.

Default is read-only planning; --run --confirm-off-air is explicit.
Never starts OBS, modifies streaming settings, or creates a new conversation.
"""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import shutil
import sqlite3
import sys

from audio_mastering import PROFILE
from audio_spool import AudioProfile
from qwen_voice import QwenVoice
from station_scheduler import load_catalog
from playout_journal import PlayoutJournal
from programming import Program
from speaker_guard import assert_committed,SpeakerViolation,DialogueLengthViolation
import station_supervisor

SCHEMA="night-signal-local-v1"
REQUIRED={"schema","workspace","database","session","tts_model","music_catalog",
          "audio_device","audio_device_name","ffmpeg"}
OPTIONAL={"seconds","tts_device","language","voice_a","voice_b","minimum_free_gib","mailbox","keep_event_audio","max_ahead_turns","research"}
GIB=1024**3


def string(value,name):
    if not isinstance(value,str) or not value.strip() or len(value)>4096 or "\0" in value or value.startswith("--"):
        raise ValueError("Invalid "+name)
    return value


def absolute(value,name):
    p=Path(string(value,name))
    if not p.is_absolute():raise ValueError(name+" must be an absolute path")
    return p.resolve()


def integer(value,name,lo,hi):
    if type(value) is not int or not lo<=value<=hi:raise ValueError("Invalid "+name)
    return value


def existing_session(db,session):
    if not db.is_file():raise ValueError("Existing session database required")
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=2)) as c:
        row=c.execute("SELECT next_turn FROM sessions WHERE id=?",(session,)).fetchone()
        if row is None:raise ValueError("Session does not exist")
        return row[0]


def read_config(path):
    with Path(path).open("rb") as f:raw=f.read(65537)
    if len(raw)>65536:raise ValueError("Oversized station configuration")
    d=json.loads(raw)
    if not isinstance(d,dict) or not REQUIRED<=set(d) or set(d)-REQUIRED-OPTIONAL or d["schema"]!=SCHEMA:
        raise ValueError("Invalid station configuration")
    return d


def plan(d,*,environ=None):
    env=os.environ if environ is None else environ
    root=absolute(d["workspace"],"workspace")
    if not root.is_dir():raise ValueError("Create dedicated workspace first")
    db=absolute(d["database"],"database")
    session=string(d["session"],"session")
    cursor=existing_session(db,session)
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=2)) as c:
        programmed=c.execute("SELECT s.model_a,p.config FROM sessions s LEFT JOIN programs p ON p.session_id=s.id WHERE s.id=?",(session,)).fetchone()
        if programmed[1] is not None:
            program=Program.from_json(programmed[1])
            hosts=tuple(h.name for h in program.hosts)
            for number,slot,line in c.execute("SELECT number,slot,text FROM turns WHERE session_id=? ORDER BY number",(session,)):
                try:assert_committed(line,hosts,slot)
                except DialogueLengthViolation as exc:
                    raise ValueError(f"Existing dialogue exceeds speech budget at turn {number}; use a fresh session/workspace for rehearsal") from exc
                except SpeakerViolation as exc:
                    raise ValueError(f"Existing dialogue fails speaker validation at turn {number}; use a fresh session/workspace for rehearsal") from exc
    model=string(d["tts_model"],"tts_model")
    model_path=absolute(model,"tts_model")
    if not model_path.is_dir():raise ValueError("Local TTS model directory required")
    # Preserve the literal model string: it is part of the worker's profile key.
    device=string(d.get("tts_device","cuda:0"),"tts_device")
    if not re.fullmatch(r"cpu|cuda:[0-9]+",device):raise ValueError("Explicit CPU or CUDA device required")
    language=string(d.get("language","English"),"language")
    a=string(d.get("voice_a","Ryan"),"voice_a")
    b=string(d.get("voice_b","Aiden"),"voice_b")
    profile=AudioProfile(QwenVoice(model,device,language).identity+":"+PROFILE,a,b)
    catalog=absolute(d["music_catalog"],"music_catalog")
    cues=load_catalog(catalog)
    ffmpeg=absolute(d["ffmpeg"],"ffmpeg")
    if not ffmpeg.is_file():raise ValueError("FFmpeg executable required")
    audio_device=integer(d["audio_device"],"audio_device",0,65535)
    audio_name=string(d["audio_device_name"],"audio_device_name")
    seconds=integer(d.get("seconds",3600),"seconds",10,3600)
    min_free=integer(d.get("minimum_free_gib",10),"minimum_free_gib",2,1000)
    free=shutil.disk_usage(root).free
    db_free=shutil.disk_usage(db.parent).free
    if min(free,db_free)<min_free*GIB:raise ValueError("Insufficient free workspace or database disk space")
    audio=root/"audio"
    queue=audio/sha256(session.encode()).hexdigest()/profile.key
    state=root/"state"
    output=root/"playout"
    journal=state/"playout.sqlite3"
    sup_health=state/"supervisor.json"
    def safe_path(path):
        if path.resolve()!=path or not path.resolve().is_relative_to(root):
            raise ValueError("Workspace path redirected")
        return path
    for p in (audio,queue,state,output,journal,sup_health):safe_path(p)
    host_health=state/"hosts.json"
    ph=state/"presentation.json"
    ah=state/"playout.json"
    for p in (host_health,ph,ah):safe_path(p)
    # Source files and model directories must never overlap station-owned trees.
    writable=(audio,state,output)
    def separate(source):
        if any(source.is_relative_to(target) or target.is_relative_to(source) for target in writable):
            raise ValueError("Source overlaps writable station tree")
    for source in (db,model_path,catalog,ffmpeg,*(c.path for c in cues)):
        separate(source)
    for target in writable+(queue,):
        if target.exists() and not target.is_dir():raise ValueError("Runtime directory is a file")
    topic_turns=program.turns_per_topic if programmed[1] is not None else None
    if topic_turns is not None and topic_turns>20:raise ValueError("Topic exceeds complete-segment ready window")
    resume=PlayoutJournal.inspect_existing(journal,queue,session,cues,output,conversation_cursor=cursor,**({"turns_per_segment":topic_turns,"complete_segments":True} if topic_turns is not None else {}))
    common=["--db",str(db),"--session",session]
    ahead=integer(d.get("max_ahead_turns",12),"max_ahead_turns",4,100)
    if topic_turns is not None and ahead<topic_turns:raise ValueError("Generation reserve must fit a complete topic")
    hosts=common+["--health",str(host_health),"--playout-journal",str(journal),"--playout-queue",str(queue),"--max-ahead-turns",str(ahead)]
    services=[]
    def add(role,args):
        services.append({"role":role,"args":args,"retries":5})
    research=d.get("research",{})
    if research is not False:
        if not isinstance(research,dict) or set(research)-{"moderator_model","interval","offline_only"} or type(research.get("offline_only",False)) is not bool:raise ValueError("Invalid research configuration")
        hosts.append("--research")
        if research.get("offline_only",False):
            if set(research)-{"offline_only"}:raise ValueError("Offline research cannot specify online settings")
        elif programmed[1] is not None:
            reviewer=string(research.get("moderator_model",programmed[0]),"research moderator model")
            interval=integer(research.get("interval",900),"research interval",300,86400)
            add("research",common+["--moderator-model",reviewer,"--interval",str(interval)])
        elif research:raise ValueError("Online research requires a programmed session")
    mailbox=d.get("mailbox")
    if mailbox is not None:
        if not isinstance(mailbox,dict) or set(mailbox)-{"moderator_model","whisper_model_dir","whisper_device"} or not {"moderator_model","whisper_model_dir"}<=set(mailbox):
            raise ValueError("Invalid mailbox configuration")
        moderate=string(mailbox["moderator_model"],"moderator_model")
        whisper=absolute(mailbox["whisper_model_dir"],"whisper_model_dir")
        if not whisper.is_dir() or not (whisper/"model.bin").is_file():raise ValueError("Local Whisper weights required")
        wd=mailbox.get("whisper_device","cpu")
        if wd not in ("cpu","cuda"):raise ValueError("Invalid Whisper device")
        separate(whisper)
        keys=[env.get(k,"") for k in ("NIGHT_SIGNAL_HOST_KEY","NIGHT_SIGNAL_CALLER_INVITE")]
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{32,200}",k) for k in keys) or keys[0]==keys[1]:
            raise ValueError("Set distinct mailbox credentials in environment")
        add("voicemail",["--port","8769","--moderator-model",moderate,"--whisper-model-dir",str(whisper),"--whisper-device",wd])
        hosts+=["--caller-port","8769","--caller-moderator-model",moderate,"--caller-voicemail"]
    add("hosts",hosts)
    add("tts",common+["--output",str(audio),"--model",model,"--device",device,"--language",language,"--voice-a",a,"--voice-b",b])
    add("presentation",["--health",str(ph),"--port","8768"])
    add("dashboard",common+["--queue",str(queue),"--health",str(host_health),"--supervisor-health",str(sup_health),"--playout-health",str(ah),"--port","8765"])
    add("playout",["--journal",str(journal),"--queue",str(queue),"--session",session,
                   "--manifest",str(catalog),"--output",str(output),"--device",str(audio_device),
                   "--device-name",audio_name,"--ffmpeg",str(ffmpeg),"--seconds",str(seconds),
                   "--confirm-off-air","--presentation-health",str(ph),"--playout-health",str(ah)])
    if topic_turns is not None:services[-1]["args"]+=["--complete-topic-turns",str(topic_turns)]
    if "keep_event_audio" in d:
        services[-1]["args"]+=["--keep-event-audio",str(integer(d["keep_event_audio"],"keep_event_audio",1,10000))]
    return {"disk_paths":[root,db.parent],"minimum_free_gib":min_free,"workspace":root,"queue":queue,"state":state,"output":output,"supervisor_health":sup_health,
            "manifest":{"services":services},"session_cursor":cursor,"resume_checkpoint":resume,"approved_cues":len(cues),
            "free_gib":round(free/GIB,2),"database_free_gib":round(db_free/GIB,2)}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config",type=Path,required=True)
    p.add_argument("--run",action="store_true")
    p.add_argument("--confirm-off-air",action="store_true")
    a=p.parse_args(argv)
    if a.run and not a.confirm_off_air:p.error("Confirm all public outputs disabled")
    result=plan(read_config(a.config))
    if not a.run:
        print(json.dumps(result,default=str,indent=2))
        return 0
    # Validate actual output device before starting any producer.
    import sounddevice as sd
    args=next(s["args"] for s in result["manifest"]["services"] if s["role"]=="playout")
    index=int(args[args.index("--device")+1])
    name=args[args.index("--device-name")+1]
    info=sd.query_devices(index,"output")
    if info["name"]!=name or info["max_output_channels"]<2:raise ValueError("Explicit device identity mismatch")
    sd.check_output_settings(device=index,channels=2,dtype="int16",samplerate=48000)
    for key in ("queue","state","output"):result[key].mkdir(parents=True,exist_ok=True)
    import tempfile
    with tempfile.TemporaryDirectory(prefix=".station-config-",dir=result["state"]) as tmp:
        path=Path(tmp)/"services.json"
        path.write_text(json.dumps(result["manifest"]),encoding="utf-8")
        disk_args=[arg for q in result["disk_paths"] for arg in ("--disk-path",str(q))]
        return station_supervisor.main(["--config",str(path),"--health",str(result["supervisor_health"]),"--stop-with-playout","--minimum-free-gib",str(result["minimum_free_gib"]),*disk_args])


if __name__=="__main__":
    raise SystemExit(main())
