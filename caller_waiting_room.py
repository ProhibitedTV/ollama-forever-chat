"""Private, ephemeral call-in admission policy. No network or audio routing."""
from dataclasses import dataclass, replace
import math
from secrets import token_urlsafe
from threading import RLock
from time import monotonic


@dataclass(frozen=True)
class Call:
    id: str
    alias: str
    pitch: str
    state: str
    expires_at: float


def bounded_text(value, limit):
    if not isinstance(value, str):
        raise ValueError("Expected text")
    value = " ".join(value.split())
    if not value or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid caller text")
    return value


class WaitingRoom:
    """Trusted producer-side object; never expose it directly over HTTP.

    A screened call is not consent to air arbitrary future audio. A separate
    producer-controlled delay and per-utterance release gate remain required.
    """
    def __init__(self, *, capacity=12, wait_seconds=600, call_seconds=300, clock=monotonic):
        if (type(capacity) is not int or not 1 <= capacity <= 100
                or any(type(v) not in (int, float) or not math.isfinite(v) or not 1 <= v <= 3600
                       for v in (wait_seconds, call_seconds))):
            raise ValueError("Invalid waiting room limits")
        self.capacity = capacity
        self.wait_seconds = wait_seconds
        self.call_seconds = call_seconds
        self.clock = clock
        self.lock = RLock()
        self.calls = {}
        self.enabled = False

    def set_enabled(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Expected boolean")
        with self.lock:
            self.enabled = enabled
            if not enabled:
                self.calls.clear()

    def prune(self):
        now = self.clock()
        for cid, call in tuple(self.calls.items()):
            if call.expires_at <= now:
                del self.calls[cid]

    def submit(self, alias, pitch, *, adult_confirmed, ai_notice, recording_consent, broadcast_consent):
        if not all(v is True for v in (adult_confirmed, ai_notice, recording_consent, broadcast_consent)):
            raise ValueError("Explicit admission confirmations required")
        alias, pitch = bounded_text(alias, 40), bounded_text(pitch, 500)
        with self.lock:
            self.prune()
            if not self.enabled:
                raise RuntimeError("Call-ins closed")
            if len(self.calls) >= self.capacity:
                raise RuntimeError("Waiting room full")
            cid = token_urlsafe(24)
            self.calls[cid] = Call(cid, alias, pitch, "waiting", self.clock() + self.wait_seconds)
            return cid

    def screen(self, cid, *, approved):
        if type(approved) is not bool:
            raise ValueError("Expected boolean")
        with self.lock:
            self.prune()
            call = self.calls.get(cid)
            if not self.enabled or call is None or call.state != "waiting":
                raise ValueError("Call is not awaiting screening")
            if approved:
                self.calls[cid] = replace(call, state="screened")
            else:
                del self.calls[cid]

    def accept(self):
        """Accept the oldest screened caller; never skip the one-active limit."""
        with self.lock:
            self.prune()
            if not self.enabled or any(c.state == "active" for c in self.calls.values()):
                return None
            for cid, call in self.calls.items():
                if call.state == "screened":
                    active = replace(call, state="active", expires_at=self.clock() + self.call_seconds)
                    self.calls[cid] = active
                    return active
            return None

    def disconnect(self, cid):
        """Withdrawal, hangup or producer dump: remove immediately."""
        with self.lock:
            return self.calls.pop(cid, None) is not None

    def is_active(self, cid):
        with self.lock:
            self.prune()
            call = self.calls.get(cid)
            return self.enabled and call is not None and call.state == "active"

    def snapshot(self):
        """Private producer view only; contains untrusted caller text."""
        with self.lock:
            self.prune()
            return tuple(self.calls.values())
