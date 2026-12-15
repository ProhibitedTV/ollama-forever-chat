"""Private, in-memory caller utterance review. No public network or live audio sink."""
from dataclasses import dataclass, replace
import hashlib
import io
import math
from secrets import token_urlsafe
from time import monotonic
import wave

RATE = 24000
MAX_SECONDS = 20
MAX_PCM = RATE * MAX_SECONDS * 2
MAX_WAV = MAX_PCM + 4096


def canonical_wav(data):
    """Accept bounded 24 kHz mono s16 PCM WAV; remove all extra RIFF metadata."""
    if type(data) is not bytes or not 44 <= len(data) <= MAX_WAV:
        raise ValueError("Invalid caller audio size")
    try:
        with wave.open(io.BytesIO(data), "rb") as reader:
            frames = reader.getnframes()
            if ((reader.getframerate(), reader.getnchannels(), reader.getsampwidth(),
                 reader.getcomptype()) != (RATE, 1, 2, "NONE")
                    or not 1 <= frames <= RATE * MAX_SECONDS):
                raise ValueError("Expected bounded 24 kHz mono PCM WAV")
            pcm = reader.readframes(frames)
            if len(pcm) != frames * 2:
                raise ValueError("Truncated caller audio")
    except (wave.Error, EOFError, OSError) as exc:
        raise ValueError("Invalid caller WAV") from exc
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(RATE)
        writer.writeframes(pcm)
    return out.getvalue(), frames


@dataclass(frozen=True)
class Utterance:
    id: str
    caller_id: str
    audio: bytes
    frames: int
    sha256: str
    received_at: float
    expires_at: float
    approved: bool = False


class AudioReview:
    """Trusted producer boundary; never expose this object directly to callers.

    One pending clip, bound to a currently active admission. Review requires
    the exact immutable preview digest. Taking a clip is a one-time transfer to
    a private sink, not a broadcast authorization or live mixer.
    """
    def __init__(self, room, *, delay_seconds=8, review_seconds=60, clock=None):
        if (any(type(v) not in (int,float) or not math.isfinite(v)
                for v in (delay_seconds,review_seconds))
                or not 1 <= delay_seconds < review_seconds <= 120):
            raise ValueError("Invalid review limits")
        self.room = room
        # Share the admission lock so disconnect/disable cannot race release.
        self.lock = room.lock
        self.clock = clock if clock is not None else room.clock
        self.delay = delay_seconds
        self.lifetime = review_seconds
        self._pending = None

    def _prune(self):
        if self._pending is not None and (
                self.clock() >= self._pending.expires_at
                or not self.room.is_active(self._pending.caller_id)):
            self._pending = None

    def submit(self, caller_id, wav_bytes):
        """Receive one complete push-to-talk utterance, never an open mic."""
        with self.lock:
            self._prune()
            if not self.room.is_active(caller_id):
                raise ValueError("Caller is not active")
            if self._pending is not None:
                raise RuntimeError("Producer review slot occupied")
            audio, frames = canonical_wav(wav_bytes)
            now = self.clock()
            clip = Utterance(token_urlsafe(18),caller_id,audio,frames,
                             hashlib.sha256(audio).hexdigest(),now,now+self.lifetime)
            self._pending = clip
            return clip.id

    def preview(self):
        """Private immutable audio for listening; no playback side effects."""
        with self.lock:
            self._prune()
            return self._pending

    def decide(self, utterance_id, sha256, *, approved):
        if type(approved) is not bool:
            raise ValueError("Explicit producer decision required")
        with self.lock:
            self._prune()
            clip = self._pending
            if clip is None or clip.id != utterance_id or clip.sha256 != sha256:
                raise ValueError("Stale or mismatched review")
            self._pending = replace(clip, approved=True) if approved else None

    def take(self):
        """Transfer a reviewed clip once, after minimum hold; otherwise None."""
        with self.lock:
            self._prune()
            clip = self._pending
            if clip is None or not clip.approved or self.clock() < clip.received_at+self.delay:
                return None
            self._pending = None
            return clip

    def dump(self):
        """Discard pending speech immediately, even if approved."""
        with self.lock:
            self._pending = None

    def disconnect(self, caller_id):
        """Producer hangup path: revoke admission and discard pending media."""
        with self.lock:
            removed = self.room.disconnect(caller_id)
            self._prune()
            return removed

    def set_enabled(self, enabled):
        """Producer control; closing the room discards all retained audio."""
        with self.lock:
            self.room.set_enabled(enabled)
            self._prune()
