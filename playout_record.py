"""Private, restartable event recording sink; never opens a playback device."""
import argparse
from contextlib import contextmanager, closing
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import wave

from audio_mastering import SAMPLE_RATE, GAP_FRAMES
from record_show import read_clip, copy_pcm
from playout_journal import PlayoutJournal
from station_scheduler import load_catalog

RATE = 48000
MAX_FRAMES = RATE * 601


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class Discard:
    def writeframesraw(self, data):
        pass


def inspect(path):
    with wave.open(str(path), "rb") as f:
        frames = f.getnframes()
        if (f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getcomptype()) != (RATE, 2, 2, "NONE") or not 0 < frames <= MAX_FRAMES:
            raise ValueError("Invalid output PCM")
        left = frames
        while left:
            count = min(left, 8192)
            if len(f.readframes(count)) != count * 4:
                raise ValueError("Truncated output PCM")
            left -= count
    return frames


@contextmanager
def exclusive(journal):
    """OS-released SQLite lock, separate from the checkpoint transaction."""
    lock = journal.database.with_name(journal.database.name + ".sink-lock")
    with closing(sqlite3.connect(lock, timeout=0, isolation_level=None)) as db:
        try:
            db.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            raise RuntimeError("Another recording sink holds the journal lock") from exc
        try:
            yield
        finally:
            db.rollback()


def pin_output(journal, output):
    with journal.transaction() as db:
        db.execute("CREATE TABLE IF NOT EXISTS recording_sink ("
                   "id INTEGER PRIMARY KEY CHECK(id=1), output TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO recording_sink VALUES (1, ?)", (str(output),))
        if db.execute("SELECT output FROM recording_sink WHERE id=1").fetchone()[0] != str(output):
            raise ValueError("Journal already bound to another recording directory")


def source_for(journal, event):
    if event.kind == "speech":
        clip = read_clip(journal.queue, journal.session, event.turn)
        if clip is None or clip.frames != event.speech_frames:
            raise ValueError("Pending speech missing or changed")
        copy_pcm(clip, Discard())
        return clip.path, clip.frames * RATE // SAMPLE_RATE, {
            "caption": clip.caption, "speaker": getattr(clip, "speaker", None) or "Agent " + clip.agent,
            "caption_end_frame": (clip.frames - GAP_FRAMES) * RATE // SAMPLE_RATE}
    event.cue.verify()
    return event.cue.path, round(event.cue.duration_seconds * RATE), {}


def encode(source, target, ffmpeg, *, timeout=900):
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-n",
                    "-protocol_whitelist", "file", "-f", source.suffix.lower()[1:],
                    "-i", str(source), "-map", "0:a:0", "-vn", "-sn", "-dn",
                    "-af", "aresample=48000,aformat=channel_layouts=stereo,"
                           "alimiter=limit=0.89125:level=0:latency=1",
                    "-t", "601", "-ar", str(RATE), "-ac", "2",
                    "-c:a", "pcm_s16le", "-f", "wav", str(target)],
                   check=True, stdin=subprocess.DEVNULL, timeout=timeout)


def record_event(journal, event, output, *, ffmpeg="ffmpeg", encoder=None):
    """Publish one immutable event bundle before acknowledging the journal."""
    source, expected, extra = source_for(journal, event)
    source_hash = digest(source)
    if event.cue and source_hash != event.cue.sha256:
        raise ValueError("Music changed before decoding")
    identity = {"schema": 1, "session": journal.session, "journal": str(journal.database),
                "event": journal.event_data(event), "source_sha256": source_hash,
                "sample_rate": RATE, "channels": 2, **extra}
    destination = output / f"{event.sequence:012d}"

    def validate(folder):
        info = json.loads((folder / "event.json").read_text(encoding="utf-8"))
        if any(info.get(k) != v for k, v in identity.items()):
            raise ValueError("Existing event identity mismatch")
        audio = folder / "audio.wav"
        frames = inspect(audio)
        tolerance = 0 if event.kind == "speech" else RATE // 4
        if (abs(frames - expected) > tolerance or info.get("frames") != frames
                or info.get("audio_sha256") != digest(audio)):
            raise ValueError("Existing event audio mismatch")
        return info

    if destination.exists():
        return validate(destination)
    with tempfile.TemporaryDirectory(prefix=".event-", dir=output) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir()
        audio = stage / "audio.wav"
        (encoder or encode)(source, audio, ffmpeg)
        frames = inspect(audio)
        if digest(source) != source_hash:
            raise ValueError("Source changed during decoding")
        info = {**identity, "frames": frames, "duration_seconds": frames / RATE,
                "audio_sha256": digest(audio)}
        (stage / "event.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        validate(stage)
        if destination.exists():
            raise FileExistsError(destination)
        os.rename(stage, destination)
    return info


def rehearse(journal, output, *, events=4, ffmpeg="ffmpeg", encoder=None, presentation=None):
    if type(events) is not int or not 1 <= events <= 1000:
        raise ValueError("Invalid event count")
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    results = []
    with exclusive(journal):
        pin_output(journal, output)
        try:
            for _ in range(events):
                event = journal.next_event()
                if presentation:
                    presentation.write("preparing",event.sequence)
                info = record_event(journal, event, output, ffmpeg=ffmpeg, encoder=encoder)
                if presentation:
                    presentation.pace(event,info["duration_seconds"])
                journal.acknowledge(event)
                results.append(info)
        except BaseException:
            if presentation:
                presentation.write("failed")
            raise
        else:
            if presentation:
                presentation.write("stopped")
    return results


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--journal", type=Path, required=True)
    p.add_argument("--queue", type=Path, required=True)
    p.add_argument("--session", required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--events", type=int, default=4)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--turns-per-segment", type=int, default=4)
    p.add_argument("--buffer-seconds", type=float, default=15)
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--presentation-health",type=Path,help="Enable real-time paced off-air presentation; no device playback")
    args = p.parse_args(argv)
    try:
        journal = PlayoutJournal(args.journal, args.queue, args.session, load_catalog(args.manifest),
                                 start=args.start, turns_per_segment=args.turns_per_segment,
                                 buffer_seconds=args.buffer_seconds)
        presentation=None
        if args.presentation_health:
            from presentation import Presentation
            presentation=Presentation(args.presentation_health)
        for event in rehearse(journal, args.output, events=args.events, ffmpeg=args.ffmpeg,presentation=presentation):
            print(json.dumps(event), flush=True)
        return 0
    except (OSError, ValueError, EOFError, wave.Error, sqlite3.Error,
            RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Rehearsal failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
