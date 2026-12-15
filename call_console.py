"""Loopback-only rehearsal console. Not a public gateway or broadcast sink."""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
from secrets import token_urlsafe

from caller_waiting_room import WaitingRoom
from caller_audio_review import AudioReview, MAX_WAV
from autonomous_calls import AutonomousCalls, OllamaModerator
from caller_worker import CallWorker
from caller_return import ReturnAudio
from caller_health import Publisher

ASSETS=Path(__file__).resolve().parent/"call_console"
MAX_JSON=8192


class Console:
    def __init__(self, room=None, *, moderator=None, transcribe=None, host_key=None,
                 return_queue=None, return_session=None):
        self.room=room if room is not None else WaitingRoom()
        self.review=AudioReview(self.room)
        self.producer_key=token_urlsafe(32)
        self.invite_key=os.environ.get("NIGHT_SIGNAL_CALLER_INVITE") or token_urlsafe(32)
        if not 32<=len(self.invite_key)<=200 or not self.invite_key.isascii() or not all(c.isalnum() or c in "_-" for c in self.invite_key):
            raise ValueError("Caller invitation must be 32–200 URL-safe ASCII characters")
        self.tokens={}
        self.auto=None
        self.worker=None
        self.host_key=None
        self.returns=None
        if (return_queue is None)!=(return_session is None):
            raise ValueError("Return queue and session must be paired")
        if return_queue is not None:
            self.returns=ReturnAudio(self.room,return_queue,return_session)
        if moderator is not None or transcribe is not None or host_key is not None:
            if not isinstance(host_key,str) or len(host_key)<32 or len(host_key)>200 or not host_key.isascii():
                raise ValueError("Set a distinct private host bearer key (32+ ASCII characters)")
            self.auto=AutonomousCalls(self.room,self.review,moderator,transcribe)
            self.worker=CallWorker(self.auto)
            self.host_key=host_key
        elif self.returns is not None:
            raise ValueError("Return audio requires autonomous mode")

    @staticmethod
    def matches(a,b):
        return isinstance(a,str) and hmac.compare_digest(a.encode(),b.encode())

    def prune(self):
        live={c.id for c in self.room.snapshot()}
        self.tokens={key:cid for key,cid in self.tokens.items() if cid in live}

    def caller(self,key):
        self.prune()
        cid=self.tokens.get(key)
        if cid is None:
            raise PermissionError("Caller session unavailable")
        return cid

    def dispatch(self,path,key,data):
        with self.room.lock:
            self.prune()
            if self.worker:
                self.worker.check()
            if path=="/api/mode":
                return {"autonomous":self.auto is not None}
            if self.returns:
                self.returns.prune()
            if path=="/api/host/rejected":
                if self.auto is None or not self.matches(key,self.host_key):
                    raise PermissionError("Host authorization required")
                return {"released":bool(self.returns and self.returns.reject(data.get("id")))}
            if path=="/api/host/committed":
                if self.auto is None or not self.matches(key,self.host_key):
                    raise PermissionError("Host authorization required")
                if self.returns:
                    self.returns.commit(data.get("id"),data.get("number"),data.get("sha256"))
                return {"ok":True}
            if path=="/api/host/next":
                if self.auto is None or not self.matches(key,self.host_key):
                    raise PermissionError("Host authorization required")
                if self.returns and self.returns.receipt is not None:
                    return {"turn":None}
                turn=self.auto.take_turn()
                if turn and self.returns:
                    self.returns.reserve(turn)
                return {"turn":None if not turn else {"id":turn.utterance_id,
                            "topic":turn.topic,"summary":turn.summary}}
            if path=="/api/join":
                if not self.matches(key,self.invite_key):
                    raise PermissionError("Invitation required")
                consent={k:data.get(k) for k in ("adult_confirmed","ai_notice",
                                                "recording_consent","broadcast_consent")}
                cid=self.room.submit(data.get("alias"),data.get("pitch"),**consent)
                token=token_urlsafe(32)
                self.tokens[token]=cid
                return {"token":token,"state":"waiting"}
            if path.startswith("/api/caller/"):
                cid=self.caller(key)
                if path=="/api/caller/status":
                    call=next(c for c in self.room.snapshot() if c.id==cid)
                    clip=self.review.preview()
                    return {"state":call.state,"review_pending":bool(clip and clip.caller_id==cid),
                            "host_pending":bool(self.auto and self.auto.pending(cid)),
                            "return_pending":bool(self.returns and self.returns.pending(cid))}
                if path=="/api/caller/return":
                    audio=self.returns.audio(cid) if self.returns else None
                    return audio if audio is not None else {"ready":False}
                if path=="/api/caller/audio":
                    if (self.auto and self.auto.pending(cid)) or (self.returns and self.returns.pending(cid)):
                        raise ValueError("Wait for host reply")
                    return {"utterance":self.review.submit(cid,data)}
                if path=="/api/caller/hangup":
                    self.review.disconnect(cid)
                    self.prune()
                    return {"closed":True}
                raise LookupError()
            if not path.startswith("/api/producer/"):
                raise LookupError()
            if not self.matches(key,self.producer_key):
                raise PermissionError("Producer authorization required")
            action=path.removeprefix("/api/producer/")
            if self.auto is not None:
                if action=="status":
                    return {"autonomous":True,"enabled":self.room.enabled,
                            "worker":self.worker.check(),"stats":dict(self.auto.stats),
                            "calls":[],"clip":None}
                if action=="enable" and data.get("enabled") is False:
                    self.worker.trip("operator_stop")
                    self.prune()
                    return {"ok":True}
                if action=="dump":
                    self.auto.discard()
                    if self.returns:
                        self.returns.discard()
                    return {"ok":True}
                raise PermissionError("Manual caller operations disabled in autonomous mode")
            if action=="status":
                clip=self.review.preview()
                return {"enabled":self.room.enabled,
                        "calls":[{"id":c.id,"alias":c.alias,"pitch":c.pitch,"state":c.state}
                                 for c in self.room.snapshot()],
                        "clip":None if not clip else {"id":clip.id,"sha256":clip.sha256,
                                "frames":clip.frames,"approved":clip.approved}}
            if action=="enable":
                self.review.set_enabled(data.get("enabled"))
            elif action=="screen":
                self.room.screen(data.get("id"),approved=data.get("approved"))
            elif action=="accept":
                call=self.room.accept()
                return {"accepted":bool(call)}
            elif action=="disconnect":
                self.review.disconnect(data.get("id"))
            elif action=="dump":
                self.review.dump()
            elif action=="preview":
                clip=self.review.preview()
                if clip is None or clip.id!=data.get("id") or clip.sha256!=data.get("sha256"):
                    raise ValueError("Stale audio preview")
                return clip.audio
            elif action=="decide":
                self.review.decide(data.get("id"),data.get("sha256"),approved=data.get("approved"))
            elif action=="take":
                clip=self.review.preview()
                if not clip or clip.id!=data.get("id") or clip.sha256!=data.get("sha256"):
                    raise ValueError("Stale audio selection")
                clip=self.review.take()
                if not clip:
                    raise ValueError("Audio not approved or minimum hold not elapsed")
                return clip.audio
            else:
                raise LookupError()
            self.prune()
            return {"ok":True}


class Server(HTTPServer):
    # Sequential, bounded local rehearsal service, not Internet facing.
    def __init__(self,console,port=8766,health=None):
        self.console=console
        self.health=Publisher(health,console) if health else None
        super().__init__(("127.0.0.1",port),Handler)

    def service_actions(self):
        if self.console.worker:
            self.console.worker.check()
        if self.health:
            self.health.publish()
        if self.console.worker and self.console.worker.fault in ("worker_error","worker_timeout"):
            raise KeyboardInterrupt

    def get_request(self):
        sock,addr=super().get_request()
        sock.settimeout(5)
        return sock,addr


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,status,body,mime="application/json"):
        if not isinstance(body,bytes):
            body=json.dumps(body,ensure_ascii=True).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Permissions-Policy","microphone=(self), camera=(), geolocation=()")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; media-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def permitted(self,post=False):
        hosts={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
        origin=self.headers.get("Origin")
        return (self.headers.get("Host") in hosts
                and self.headers.get("Sec-Fetch-Site")!="cross-site"
                and (origin in {"http://"+h for h in hosts} if post or origin is not None else True))

    def do_GET(self):
        if not self.permitted():
            self.reply(403,{"error":"Local access only"})
            return
        files={"/":("index.html","text/html; charset=utf-8"),
               "/app.js":("app.js","application/javascript; charset=utf-8"),
               "/pcm.js":("pcm.js","application/javascript; charset=utf-8"),
               "/mic.js":("mic.js","application/javascript; charset=utf-8"),
               "/capture-worklet.js":("capture-worklet.js","application/javascript; charset=utf-8"),
               "/style.css":("style.css","text/css; charset=utf-8")}
        if self.path not in files:
            self.reply(404,{"error":"Not found"})
            return
        name,mime=files[self.path]
        self.reply(200,(ASSETS/name).read_bytes(),mime)

    def discard_small_denied_body(self):
        """Avoid a TCP reset from closing with unread small request data.

        Never parse or authorize it. Do not drain uploads, ambiguous framing
        or Expect requests. The local denial path has a short total deadline.
        """
        from time import monotonic
        lengths=self.headers.get_all("Content-Length",[])
        if (self.headers.get("Transfer-Encoding") is not None
                or self.headers.get("Expect") is not None or len(lengths)!=1
                or not lengths[0].isascii() or not lengths[0].isdigit()
                or len(lengths[0])>4):
            return
        remaining=int(lengths[0])
        if not 0<remaining<=1024:return
        old=self.connection.gettimeout()
        deadline=monotonic()+.25
        try:
            while remaining:
                left=deadline-monotonic()
                if left<=0:break
                self.connection.settimeout(left)
                block=self.rfile.read1(remaining)
                if not block:break
                remaining-=len(block)
        except OSError:pass
        finally:self.connection.settimeout(old)

    def do_POST(self):
        if not self.permitted(post=True):
            self.close_connection=True
            self.discard_small_denied_body()
            self.reply(403,{"error":"Local same-origin access only"})
            return
        try:
            auth=self.headers.get("Authorization","")
            key=auth.removeprefix("Bearer ") if auth.startswith("Bearer ") else ""
            raw=self.path=="/api/caller/audio"
            if self.headers.get("Transfer-Encoding") is not None or len(self.headers.get_all("Content-Length",[]))!=1:
                raise ValueError()
            size=int(self.headers["Content-Length"])
            if not 0<size<=(MAX_WAV if raw else MAX_JSON):
                raise ValueError()
            mime="audio/wav" if raw else "application/json"
            if self.headers.get_content_type()!=mime:
                raise ValueError()
            body=self.rfile.read(size)
            if len(body)!=size:
                raise ValueError()
            data=body if raw else json.loads(body)
            if not raw and not isinstance(data,dict):
                raise ValueError()
            result=self.server.console.dispatch(self.path,key,data)
            self.reply(200,result,"audio/wav" if isinstance(result,bytes) else "application/json")
        except PermissionError:
            self.reply(403,{"error":"Authorization required or expired"})
        except LookupError:
            self.reply(404,{"error":"Not found"})
        except (ValueError,RuntimeError,TypeError):
            self.reply(400,{"error":"Request refused or stale"})
        except (OSError,TimeoutError):
            self.close_connection=True


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=8766)
    p.add_argument("--autonomous",action="store_true")
    p.add_argument("--moderator-model")
    p.add_argument("--whisper-model-dir",type=Path)
    p.add_argument("--whisper-device",choices=("cpu","cuda"),default="cpu")
    p.add_argument("--return-queue",type=Path)
    p.add_argument("--return-session")
    p.add_argument("--caller-health",type=Path,help="Dedicated aggregate telemetry JSON")
    a=p.parse_args()
    if (a.return_queue is None)!=(a.return_session is None) or (a.return_queue and not a.autonomous):
        p.error("Return queue/session require autonomous mode and both arguments")
    if a.autonomous:
        if not a.moderator_model or not a.whisper_model_dir:
            p.error("Autonomous mode needs explicit local moderator and Whisper model")
        from caller_transcription import LocalWhisper
        console=Console(moderator=OllamaModerator(a.moderator_model),
                        transcribe=LocalWhisper(a.whisper_model_dir,a.whisper_device),
                        host_key=os.environ.get("NIGHT_SIGNAL_HOST_KEY"),
                        return_queue=a.return_queue,return_session=a.return_session)
    else:
        console=Console()
    if a.caller_health and not a.autonomous:
        p.error("Caller health requires autonomous mode")
    with Server(console,a.port,a.caller_health) as server:
        print(f"Private rehearsal: http://127.0.0.1:{server.server_port}",flush=True)
        print("Producer key:",console.producer_key,flush=True)
        if "NIGHT_SIGNAL_CALLER_INVITE" not in os.environ:
            print("Caller invitation:",console.invite_key,flush=True)
        if console.worker:
            console.worker.start()
        if server.health:
            server.health.publish(force=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            fault=console.worker.fault if console.worker else None
            if console.worker:
                console.worker.close()
            if server.health:
                server.health.publish(force=True)
    return 75 if fault in ("worker_error","worker_timeout") else 0


if __name__=="__main__":
    raise SystemExit(main())
