"""Content-free caller telemetry for the private read-only dashboard."""
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile
from time import monotonic

SCHEMA = "night-signal-caller-health-v1"
COUNTS = ("waiting", "screened", "active")
STATS = ("screened", "rejected", "turns", "errors")
FAULTS = (None, "worker_error", "worker_timeout", "operator_stop", "stopped")
MAX_BYTES = 8192
LATENCY_KEYS=("hold_and_queue","transcription","input_moderation","host_pickup",
              "host_reply_and_moderation","tts_queue_and_poll","total")


def snapshot(console):
    with console.room.lock:
        calls = console.room.snapshot()
        counts = {state: sum(c.state == state for c in calls) for state in COUNTS}
        clip = console.review.preview()
        active = next((c.id for c in calls if c.state == "active"), None)
        worker = console.worker.check() if console.worker else {"running": False, "fault": None}
        # check() may close the room: recompute after that transition.
        calls = console.room.snapshot()
        counts = {state: sum(c.state == state for c in calls) for state in COUNTS}
        active = next((c.id for c in calls if c.state == "active"), None)
        clip = console.review.preview()
        return {
            "schema": SCHEMA,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "autonomous": console.auto is not None,
            "enabled": console.room.enabled,
            "worker_running": worker["running"],
            "fault": worker["fault"],
            "queue": counts,
            "stats": {k: console.auto.stats[k] for k in STATS} if console.auto else None,
            "latency": None if console.returns is None else {
                "delivered":console.returns.delivered,
                "last":console.returns.last_latency},
            "phase": ("closed" if not console.room.enabled else
                      "idle" if active is None else
                      "screening_audio" if clip else
                      "host_pending" if console.auto and console.auto.pending(active) else
                      "return_pending" if console.returns and console.returns.pending(active) else
                      "caller_active"),
        }


class Publisher:
    def __init__(self, path, console, *, interval=2, clock=monotonic):
        self.path = Path(path).expanduser().resolve()
        self.console = console
        self.interval = interval
        self.clock = clock
        self.last = None
        # Refuse to overwrite unrelated files, including a session DB or host health.
        if self.path.exists() and read(self.path) is None:
            raise ValueError("Caller health path is not a valid caller snapshot")
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def publish(self, force=False):
        now = self.clock()
        if not force and self.last is not None and now-self.last < self.interval:
            return
        self.last = now
        temporary = None
        try:
            data = snapshot(self.console)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                    dir=self.path.parent, delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(data, handle, ensure_ascii=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        except OSError:
            # Monitoring failure cannot stop the show. The old report becomes stale.
            pass
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass


def valid_counts(value,keys,maximum):
    return (isinstance(value,dict) and set(value)==set(keys)
            and all(type(v) is int and 0<=v<=maximum for v in value.values()))


def read(path, *, now=None):
    """Strict allowlist; never forward private or unexpected file content."""
    try:
        with Path(path).open("rb") as f:
            raw=f.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            return None
        d=json.loads(raw)
        keys={"schema","updated_at","autonomous","enabled","worker_running","fault","queue","stats","phase"}
        # Older v1 snapshots did not include optional latency telemetry.
        if (not isinstance(d,dict) or set(d) not in (keys,keys|{"latency"}) or d["schema"]!=SCHEMA
                or any(type(d[k]) is not bool for k in ("autonomous","enabled","worker_running"))
                or d["fault"] not in FAULTS
                or d["phase"] not in ("closed","idle","screening_audio","host_pending","return_pending","caller_active")
                or not valid_counts(d["queue"],COUNTS,100)
                or d["queue"]["active"]>1
                or (d["stats"] is None if d["autonomous"] else d["stats"] is not None)
                or (d["stats"] is not None and not valid_counts(d["stats"],STATS,10**12))):
            return None
        latency=d.get("latency")
        if latency is not None:
            if (not isinstance(latency,dict) or set(latency)!={"delivered","last"}
                    or type(latency["delivered"]) is not int or not 0<=latency["delivered"]<=10**12):
                return None
            last=latency["last"]
            if last is not None:
                if (not isinstance(last,dict) or set(last)!=set(LATENCY_KEYS)
                        or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=3600 for v in last.values())
                        or abs(sum(last[k] for k in LATENCY_KEYS[:-1])-last["total"])>.01):
                    return None
        stamp=datetime.fromisoformat(d["updated_at"])
        if stamp.tzinfo is None:
            return None
        now=now if now is not None else datetime.now(timezone.utc)
        age=(now-stamp).total_seconds()
        if age < -5:
            return None
        d["age_seconds"]=round(max(0,age),1)
        d["stale"]=age>10
        return d
    except (OSError,ValueError,TypeError,OverflowError):
        return None
