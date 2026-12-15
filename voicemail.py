"""Invitation-only asynchronous listener mailbox; no raw audio enters playout."""
import argparse
from collections import deque
from dataclasses import dataclass
import hmac
import hashlib
import os
from pathlib import Path
from secrets import token_urlsafe
from threading import Event, RLock, Thread
from time import monotonic

from autonomous_calls import OllamaModerator,checked
from caller_audio_review import canonical_wav
from call_console import Handler as BaseHandler,Server as BaseServer,ASSETS

ROOT=Path(__file__).resolve().parent/"voicemail"


@dataclass(frozen=True)
class Message:
    id:str
    audio:bytes
    expires:float


class Mailbox:
    def __init__(self,moderate,transcribe,invite,host_key,*,clock=monotonic,capacity=12):
        if (not all(isinstance(k,str) and 32<=len(k)<=200 and k.isascii()
                    and all(c.isalnum() or c in "_-" for c in k) for k in (invite,host_key))
                or invite==host_key or type(capacity) is not int or not 1<=capacity<=32):
            raise ValueError("Distinct private credentials and bounded capacity required")
        self.moderate,self.transcribe=moderate,transcribe
        self.invite,self.host_key=invite,host_key
        self.clock,self.capacity=clock,capacity
        self.lock=RLock()
        self.tokens={}
        self.receipts={}
        self.last_tick=self.clock()
        self.fault=None
        self.pending=deque()
        self.approved=deque()
        self.inflight=None
        self.stop=Event()
        self.thread=None
        self.stats={"received":0,"approved":0,"rejected":0,"handed_off":0,"expired":0,"errors":0}
        # BaseServer's caller-worker hook is not used; independent mailbox worker.
        self.worker=None

    def prune(self):
        now=self.clock()
        self.tokens={k:v for k,v in self.tokens.items() if v>now}
        self.receipts={k:v for k,v in self.receipts.items() if v[1]>now}
        for queue in (self.pending,self.approved):
            while queue and queue[0].expires<=now:
                queue.popleft()
                self.stats["expired"]+=1

    @staticmethod
    def matches(a,b):
        return isinstance(a,str) and hmac.compare_digest(a.encode(),b.encode())

    def dispatch(self,path,key,data):
        with self.lock:
            self.prune()
            if path=="/api/mode":
                return {"autonomous":True,"voicemail":True}
            if path in ("/api/host/next","/api/host/committed","/api/host/rejected"):
                if not self.matches(key,self.host_key):raise PermissionError()
                if path=="/api/host/next":
                    if self.stop.is_set() or not self.approved:return {"turn":None}
                    item=self.approved.popleft()
                    self.stats["handed_off"]+=1
                    return {"turn":{"id":item.id,"topic":item.topic,"summary":item.summary}}
                # Handoff is at most once; no raw message or private return receipt.
                return {"ok":True} if path.endswith("committed") else {"released":False}
            if self.stop.is_set():raise RuntimeError("Mailbox closed")
            if path=="/api/join":
                if not self.matches(key,self.invite):raise PermissionError()
                if not all(data.get(k) is True for k in ("adult_confirmed","ai_notice","recording_consent","broadcast_consent")):
                    raise ValueError("Explicit confirmations required")
                if len(self.tokens)>=self.capacity or len(self.receipts)>=128:raise RuntimeError("Mailbox busy")
                token=token_urlsafe(32)
                self.tokens[token]=self.clock()+300
                return {"token":token,"state":"ready"}
            if path=="/api/caller/audio":
                if key not in self.tokens and key not in self.receipts:raise PermissionError()
                audio,_=canonical_wav(data)
                digest=hashlib.sha256(audio).hexdigest()
                if key in self.receipts:
                    if not hmac.compare_digest(digest,self.receipts[key][0]):raise ValueError("Different message already accepted")
                    return {"accepted":True}
                if len(self.pending)+len(self.approved)+int(self.inflight is not None)>=self.capacity or len(self.receipts)>=128:
                    raise RuntimeError("Mailbox full")
                self.pending.append(Message(token_urlsafe(18),audio,self.clock()+600))
                del self.tokens[key]
                self.receipts[key]=(digest,self.clock()+300)
                self.stats["received"]+=1
                return {"accepted":True}
            raise LookupError()

    def tick(self):
        with self.lock:
            self.prune()
            if self.stop.is_set() or self.inflight is not None or not self.pending:return
            item=self.pending.popleft()
            self.inflight=item.id
        try:
            result=checked(self.moderate,self.transcribe(item.audio),3000)
        except Exception:
            result=None
            with self.lock:self.stats["errors"]+=1
        with self.lock:
            self.inflight=None
            if self.stop.is_set():return
            if self.clock()>=item.expires:
                self.stats["expired"]+=1
            elif result is None:
                self.stats["rejected"]+=1
            else:
                self.approved.append(Screened(item.id,*result,self.clock()+1800))
                self.stats["approved"]+=1
        # Original recording is discarded on return, including after rejection.

    def start(self):
        if self.thread is not None:raise RuntimeError("Already started")
        def work():
            try:
                while not self.stop.is_set():
                    with self.lock:self.last_tick=self.clock()
                    self.tick()
                    with self.lock:self.last_tick=self.clock()
                    self.stop.wait(.25)
            except Exception:
                with self.lock:self.fault="worker_error"
                self.stop.set()
        self.last_tick=self.clock()
        self.thread=Thread(target=work,daemon=True)
        self.thread.start()

    def check(self):
        with self.lock:
            if self.thread is not None and not self.stop.is_set() and self.clock()-self.last_tick>90:
                self.fault="worker_timeout"
                self.stop.set()
            return self.fault

    def close(self):
        self.stop.set()
        with self.lock:
            self.tokens.clear();self.receipts.clear();self.pending.clear();self.approved.clear()
        if self.thread:self.thread.join(timeout=1)


@dataclass(frozen=True)
class Screened:
    id:str
    topic:str
    summary:str
    expires:float


class Handler(BaseHandler):
    def do_GET(self):
        if not self.permitted():return self.reply(403,{"error":"Local access only"})
        assets={"/":(ROOT/"index.html","text/html; charset=utf-8"),
                "/app.js":(ROOT/"app.js","application/javascript; charset=utf-8"),
                "/style.css":(ASSETS/"style.css","text/css; charset=utf-8"),
                **{"/"+n:(ASSETS/n,"application/javascript; charset=utf-8")
                   for n in ("pcm.js","mic.js","capture-worklet.js")}}
        if self.path not in assets:return self.reply(404,{"error":"Not found"})
        path,mime=assets[self.path]
        self.reply(200,path.read_bytes(),mime)


class Server(BaseServer):
    def __init__(self,mailbox,port=8769):
        # Bind only the local private rehearsal endpoint.
        from http.server import HTTPServer
        self.console=mailbox
        self.health=None
        HTTPServer.__init__(self,("127.0.0.1",port),Handler)

    def service_actions(self):
        if self.console.check():raise KeyboardInterrupt


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=8769)
    p.add_argument("--moderator-model",required=True)
    p.add_argument("--whisper-model-dir",required=True,type=Path)
    p.add_argument("--whisper-device",choices=("cpu","cuda"),default="cpu")
    a=p.parse_args()
    from caller_transcription import LocalWhisper
    box=Mailbox(OllamaModerator(a.moderator_model),LocalWhisper(a.whisper_model_dir,a.whisper_device),
                os.environ.get("NIGHT_SIGNAL_CALLER_INVITE"),os.environ.get("NIGHT_SIGNAL_HOST_KEY"))
    with Server(box,a.port) as server:
        box.start()
        print(f"Private message intake: http://127.0.0.1:{server.server_port}",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:box.close()
    return 75 if box.fault else 0


if __name__=="__main__":
    raise SystemExit(main())
