"""Opt-in retention of acknowledged persistent-player PCM only.

Call under the existing exclusive journal sink lock. Keep the event metadata
and completed journal rows; never modify the source queue or cue catalog.
"""
import json
from pathlib import Path
import re
import stat

from playout_record import digest,inspect


def retire(journal,output,sequence):
    if type(sequence) is not int or sequence<0:return False
    root=Path(output).resolve()
    folder=root/f"{sequence:012d}"
    if not folder.is_dir() or folder.is_symlink() or folder.resolve()!=folder:return False
    meta=folder/"event.json"
    wav=folder/"audio.wav"
    # No recursive deletion, no following links, no touching foreign files.
    if not wav.exists():return False
    if any(p.is_symlink() or not stat.S_ISREG(p.lstat().st_mode) for p in (meta,wav)):
        raise ValueError("Invalid retained event files")
    if set(p.name for p in folder.iterdir())!={"event.json","audio.wav"}:
        raise ValueError("Unexpected files in event bundle")
    with journal.transaction() as db:
        row=db.execute("SELECT event FROM completed WHERE sequence=?",(sequence,)).fetchone()
        bound=db.execute("SELECT output FROM recording_sink WHERE id=1").fetchone()
        if not row or not bound or bound[0]!=str(root):return False
        completed=json.loads(row[0])
    with meta.open("rb") as f:raw=f.read(131073)
    if len(raw)>131072:raise ValueError("Oversized event metadata")
    info=json.loads(raw)
    if (info.get("schema")!=1 or info.get("journal")!=str(journal.database)
            or info.get("session")!=journal.session or info.get("event")!=completed
            or completed.get("sequence")!=sequence
            or info.get("frames")!=inspect(wav) or info.get("audio_sha256")!=digest(wav)):
        raise ValueError("Cannot verify completed event audio")
    wav.unlink()
    return True


def catch_up(journal,output,keep):
    """Reclaim verified old bundles after restart; never touch pending output."""
    if type(keep) is not int or not 1<=keep<=10000:raise ValueError("Invalid retention window")
    cutoff=journal.status()["sequence"]-1-keep
    count=0
    for folder in Path(output).iterdir():
        if re.fullmatch(r"[0-9]{12}",folder.name) and int(folder.name)<=cutoff:
            count+=retire(journal,output,int(folder.name))
    return count
