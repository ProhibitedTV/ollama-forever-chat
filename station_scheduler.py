"""Deterministic station scheduling policy; no playback or network I/O."""
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path

from audio_mastering import SAMPLE_RATE, GAP_FRAMES, MAX_SPEECH_FRAMES
from record_show import read_clip

MAX_WINDOW = 20
MAX_TURN = 10**12 - 1


@dataclass(frozen=True)
class Cue:
    id: str
    role: str
    path: Path
    sha256: str
    duration_seconds: float

    def verify(self):
        digest = hashlib.sha256()
        with self.path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        if digest.hexdigest() != self.sha256:
            raise ValueError(f"Cue checksum mismatch: {self.id}")


def load_catalog(manifest):
    """Load only listening-approved local breaks and bumpers; no audio decoding."""
    manifest = Path(manifest).resolve(strict=True)
    root = manifest.parent
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("cues"), list):
        raise ValueError("Invalid music catalog")
    cues, seen = [], set()
    for row in data["cues"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid cue record")
        if row.get("role") not in ("break", "bumper") or row.get("review_status") != "approved":
            continue
        cid, rel, digest = row.get("id"), row.get("path"), row.get("sha256")
        seconds = row.get("duration_seconds")
        provenance = row.get("provenance")
        if (not isinstance(cid, str) or not cid.strip() or cid in seen
                or not isinstance(rel, str) or not rel or Path(rel).is_absolute()
                or not isinstance(digest, str) or len(digest) != 64
                or any(c not in "0123456789abcdef" for c in digest)
                or type(seconds) not in (int, float) or not math.isfinite(seconds)
                or not 0 < seconds <= 600
                or not isinstance(provenance, str) or not provenance.strip()):
            raise ValueError("Invalid approved cue metadata")
        path = (root / rel).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file() or path.suffix.lower() not in (".wav", ".flac"):
            raise ValueError("Cue must be a local WAV or FLAC inside the catalog")
        cue = Cue(cid, row["role"], path, digest, seconds)
        cue.verify()
        cues.append(cue)
        seen.add(cid)
    if not any(c.role == "break" for c in cues):
        raise ValueError("At least one approved fallback break is required")
    return tuple(cues)


def ready_window(queue, session, cursor, limit=MAX_WINDOW):
    """Read only consecutive published manifests. A corrupt clip is not a gap."""
    if type(cursor) is not int or not 0 <= cursor <= MAX_TURN or type(limit) is not int or not 1 <= limit <= MAX_WINDOW:
        raise ValueError("Invalid ready window")
    clips = []
    for turn in range(cursor, min(cursor + limit, MAX_TURN + 1)):
        clip = read_clip(Path(queue), session, turn)
        if clip is None:
            break
        clips.append(clip)
    return tuple(clips)


@dataclass(frozen=True)
class Event:
    sequence: int
    kind: str
    reason: str
    turn: int | None = None
    cue: Cue | None = None
    speech_frames: int | None = None


class Scheduler:
    """One in-flight event. Advance the speech cursor only on completed speech.

    Caller supplies a fresh manifest window at each event boundary, validates
    decoded PCM before playing and acknowledges only actual completed playback.
    """
    def __init__(self, cues, *, start=0, turns_per_segment=4, buffer_seconds=15, complete_segments=False):
        if (type(start) is not int or not 0 <= start <= MAX_TURN
                or type(turns_per_segment) is not int or not 2 <= turns_per_segment <= 1000
                or type(buffer_seconds) not in (int, float)
                or not math.isfinite(buffer_seconds) or not 0 <= buffer_seconds <= 180):
            raise ValueError("Invalid scheduling configuration")
        cues = tuple(cues)
        self.breaks = tuple(c for c in cues if c.role == "break")
        self.bumpers = tuple(c for c in cues if c.role == "bumper")
        if not self.breaks or len({c.id for c in cues}) != len(cues):
            raise ValueError("A unique approved fallback catalog is required")
        if type(complete_segments) is not bool or (complete_segments and turns_per_segment > MAX_WINDOW):
            raise ValueError("Complete segment must fit ready window")
        self.complete_segments = complete_segments
        self.cursor = start
        self.turns_per_segment = turns_per_segment
        self.target_frames = math.ceil(buffer_seconds * SAMPLE_RATE)
        self.sequence = 0
        self.pending = None
        self.break_index = 0
        self.bumper_index = 0
        self.bumper_turn = None
        self.buffering = True

    def choose(self, clips):
        if self.pending is not None:
            return self.pending
        if self.cursor > MAX_TURN:
            raise OverflowError("Speech cursor exhausted")
        clips = tuple(clips)
        if len(clips) > MAX_WINDOW:
            raise ValueError("Ready window too large")
        for i, clip in enumerate(clips):
            if (clip.turn != self.cursor + i or type(clip.frames) is not int
                    or not GAP_FRAMES < clip.frames <= MAX_SPEECH_FRAMES + GAP_FRAMES):
                raise ValueError("Invalid or noncontiguous ready window")
        remaining = self.turns_per_segment - self.cursor % self.turns_per_segment
        segment = clips[:remaining]
        ready = bool(segment) and (not self.buffering
                 or sum(c.frames for c in segment) >= self.target_frames
                 or len(segment) == remaining or len(segment) == MAX_WINDOW)
        if self.complete_segments:
            ready = len(segment) == remaining
        if not ready:
            cue = self.breaks[self.break_index % len(self.breaks)]
            cue.verify()
            event = Event(self.sequence, "break", "speech_not_ready", cue=cue)
        elif self.cursor % self.turns_per_segment == 0 and self.bumpers and self.bumper_turn != self.cursor:
            cue = self.bumpers[self.bumper_index % len(self.bumpers)]
            cue.verify()
            event = Event(self.sequence, "bumper", "segment_open", cue=cue)
        else:
            event = Event(self.sequence, "speech", "ready", turn=self.cursor,
                          speech_frames=clips[0].frames)
        self.pending = event
        return event

    def complete(self, event):
        """Acknowledge only the exact current event after successful playback."""
        if self.pending is None or event is not self.pending:
            raise ValueError("Stale or unexpected playback acknowledgement")
        if event.kind == "speech":
            self.cursor += 1
            self.buffering = self.cursor % self.turns_per_segment == 0
        elif event.kind == "break":
            self.break_index += 1
            self.buffering = True
        elif event.kind == "bumper":
            self.bumper_turn = self.cursor
            self.bumper_index += 1
        self.sequence += 1
        self.pending = None

    def retry(self, event):
        """Do not advance anything on failure; caller may retry or stop."""
        if self.pending is None or event is not self.pending:
            raise ValueError("Stale or unexpected playback failure")
        return self.pending
