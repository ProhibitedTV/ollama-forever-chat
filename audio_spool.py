"""Restartable, ordered WAV production from committed transcript turns."""
from dataclasses import dataclass, asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import wave


@dataclass(frozen=True)
class AudioProfile:
    backend: str
    voice_a: str
    voice_b: str

    def __post_init__(self):
        if not all(isinstance(v, str) and v.strip() for v in
                   (self.backend, self.voice_a, self.voice_b)):
            raise ValueError("Backend and both voices are required")
        if self.voice_a.casefold() == self.voice_b.casefold():
            raise ValueError("Choose distinct voices for the two hosts")

    @property
    def key(self):
        return sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:24]


def inspect_wav(path):
    """Validate nonempty, complete, uncompressed PCM WAV data."""
    with wave.open(str(path), "rb") as audio:
        frames = audio.getnframes()
        channels = audio.getnchannels()
        width = audio.getsampwidth()
        rate = audio.getframerate()
        if audio.getcomptype() != "NONE" or frames < 1 or channels not in (1, 2) or width not in (2, 3, 4) or not 8000 <= rate <= 192000:
            raise ValueError("Invalid PCM WAV format")
        remaining = frames
        while remaining:
            count = min(remaining, 8192)
            if len(audio.readframes(count)) != count * channels * width:
                raise ValueError("Truncated WAV payload")
            remaining -= count
    return {"frames": frames, "sample_rate": rate, "channels": channels,
            "duration_seconds": frames / rate}


class AudioSpool:
    def __init__(self, root, session_id, profile):
        # Never use an untrusted session identifier as a filesystem path.
        session_key = sha256(session_id.encode()).hexdigest()
        self.directory = Path(root).expanduser() / session_key / profile.key
        self.directory.mkdir(parents=True, exist_ok=True)
        self.profile = profile

    def produce(self, turn, synthesize):
        """Publish one complete WAV without overwriting an existing file.

        Backend receives text, voice and a private staging path. A failed
        synthesis never becomes a visible final WAV. A competing producer
        can do redundant work but cannot replace the published file.
        """
        if turn.number < 0 or turn.slot not in (0, 1):
            raise ValueError("Invalid turn")
        target = self.directory / f"{turn.number:012d}-{'AB'[turn.slot]}.wav"
        if target.exists():
            return target, inspect_wav(target), False
        voice = (self.profile.voice_a, self.profile.voice_b)[turn.slot]
        with tempfile.TemporaryDirectory(prefix=".pending-", dir=self.directory) as staging:
            temporary = Path(staging) / "speech.wav"
            synthesize(turn.text, voice, temporary)
            inspect_wav(temporary)
            with temporary.open("rb+") as handle:
                os.fsync(handle.fileno())
            try:
                # Same-filesystem hard link gives atomic, no-clobber publication.
                os.link(temporary, target)
                created = True
            except FileExistsError:
                created = False
        return target, inspect_wav(target), created


def produce_page(store, session_id, spool, synthesize, emit, start=0, limit=100):
    from speaker_guard import assert_committed
    session,_=store.snapshot(session_id)
    cursor = start
    for turn in store.turns_after(session_id, start, limit):
        if turn.number != cursor:
            raise ValueError("Unexpected gap in committed transcript")
        if session.program is not None:
            assert_committed(turn.text,tuple(h.name for h in session.program.hosts),turn.slot)
        path, metadata, created = spool.produce(turn, synthesize)
        emit({"session_id": session_id, "turn": turn.number, "agent": "AB"[turn.slot],
              "path": str(path.resolve()), "created": created, **metadata})
        cursor += 1
    return cursor
