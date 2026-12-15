"""Ephemeral caller-specific return receipts over the existing trusted TTS queue."""
from dataclasses import dataclass, replace
import math
import hashlib
import io
from pathlib import Path
import re
import wave

from audio_mastering import SAMPLE_RATE
from record_show import read_clip, copy_pcm


@dataclass(frozen=True)
class Receipt:
    caller_id: str
    utterance_id: str
    expires_at: float
    number: int | None = None
    digest: str | None = None
    timing: tuple | None = None
    claimed_at: float | None = None
    committed_at: float | None = None


class ReturnAudio:
    def __init__(self,room,queue,session):
        self.room=room
        self.queue=Path(queue).resolve(strict=True)
        if not self.queue.is_dir() or not isinstance(session,str) or not session:
            raise ValueError("Explicit private TTS queue and session required")
        self.session=session
        self.receipt=None
        self.last_latency=None
        self.delivered=0

    def prune(self):
        r=self.receipt
        if r and (not self.room.is_active(r.caller_id) or self.room.clock()>=r.expires_at):
            self.receipt=None

    def reserve(self,turn):
        self.prune()
        if self.receipt is not None:
            raise ValueError("Return slot occupied")
        if not self.room.is_active(turn.caller_id):
            raise ValueError("Caller expired")
        now=self.room.clock()
        self.receipt=Receipt(turn.caller_id,turn.utterance_id,now+90,
                             timing=getattr(turn,"timing",None),claimed_at=now)

    def commit(self,utterance,number,digest):
        self.prune()
        r=self.receipt
        if (r is None or r.utterance_id!=utterance or r.number is not None
                or type(number) is not int or not 0<=number<10**12
                or not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest)):
            raise ValueError("Stale return receipt")
        self.receipt=replace(r,number=number,digest=digest,committed_at=self.room.clock())

    def reject(self,utterance):
        """Release only the matching uncommitted host receipt."""
        self.prune()
        r=self.receipt
        if r is None or r.utterance_id!=utterance or r.number is not None:
            return False
        self.receipt=None
        return True

    def pending(self,cid):
        self.prune()
        return self.receipt is not None and self.receipt.caller_id==cid

    def audio(self,cid):
        self.prune()
        r=self.receipt
        if r is None or r.caller_id!=cid or r.number is None:
            return None
        try:
            clip=read_clip(self.queue,self.session,r.number)
        except (OSError,ValueError,EOFError,wave.Error) as exc:
            self.receipt=None
            raise ValueError("Invalid reply manifest") from exc
        if clip is None:
            return None
        if hashlib.sha256(clip.caption.encode("utf-8")).hexdigest()!=r.digest:
            self.receipt=None
            raise ValueError("Reply caption mismatch")
        if clip.frames>60*SAMPLE_RATE or not clip.path.resolve().is_relative_to(self.queue):
            self.receipt=None
            raise ValueError("Return audio outside bounds")
        out=io.BytesIO()
        try:
            with wave.open(out,"wb") as writer:
                writer.setnchannels(1)
                writer.setsampwidth(2)
                writer.setframerate(SAMPLE_RATE)
                copy_pcm(clip,writer)
        except (OSError,ValueError,EOFError,wave.Error) as exc:
            self.receipt=None
            raise ValueError("Invalid reply audio") from exc
        self.prune()
        if self.receipt!=r:
            return None
        self.receipt=None
        self.delivered+=1
        if r.timing is not None:
            stamps=(*r.timing,r.claimed_at,r.committed_at,self.room.clock())
            if (all(type(v) in (int,float) and math.isfinite(v) for v in stamps)
                    and all(a<=b for a,b in zip(stamps,stamps[1:]))):
                keys=("hold_and_queue","transcription","input_moderation","host_pickup",
                      "host_reply_and_moderation","tts_queue_and_poll")
                self.last_latency={k:round(b-a,3) for k,a,b in zip(keys,stamps,stamps[1:])}
                self.last_latency["total"]=round(stamps[-1]-stamps[0],3)
        return out.getvalue()

    def discard(self):
        self.receipt=None
