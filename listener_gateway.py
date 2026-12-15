"""Invitation-only listener gateway candidate; local origin behind a trusted HTTPS proxy."""
import argparse
import hashlib
import hmac
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
from threading import BoundedSemaphore, Lock
from secrets import token_urlsafe
from time import monotonic

from caller_audio_review import MAX_WAV

ROOT=Path(__file__).resolve().parent
ROUTES={"/api/join","/api/mode","/api/caller/status","/api/caller/audio",
        "/api/caller/return","/api/caller/hangup"}
ASSETS={"/":(ROOT/"listener_gateway/index.html","text/html; charset=utf-8"),
        "/app.js":(ROOT/"listener_gateway/app.js","application/javascript; charset=utf-8"),
        **{"/"+name:(ROOT/"call_console"/name,"application/javascript; charset=utf-8")
           for name in ("pcm.js","mic.js","capture-worklet.js")},
        "/style.css":(ROOT/"call_console/style.css","text/css; charset=utf-8")}
MAX_REPLY=60*24000*2+4096
TOKEN=re.compile(r"[A-Za-z0-9_-]{32,200}")


class RateLimits:
    """Bounded per-token and aggregate fixed-window limits; never trust forwarded IP."""
    def __init__(self,clock=monotonic):
        self.clock=clock
        self.lock=Lock()
        self.buckets={}
        self.window=None

    def allow(self,path,key):
        with self.lock:
            window=int(self.clock()//60)
            if window!=self.window:
                self.window=window
                self.buckets.clear()
            group="join" if path=="/api/join" else "audio" if path=="/api/caller/audio" else "other"
            global_key=("global",group)
            limit={"join":24,"audio":36,"other":1800}[group]
            if self.buckets.get(global_key,0)>=limit:
                return False
            token_key=(hashlib.sha256(key.encode()).digest(),group)
            cap={"join":24,"audio":6,"other":120}[group]
            if self.buckets.get(token_key,0)>=cap or (token_key not in self.buckets and len(self.buckets)>=512):
                return False
            self.buckets[global_key]=self.buckets.get(global_key,0)+1
            self.buckets[token_key]=self.buckets.get(token_key,0)+1
            return True


class PilotSessions:
    """Bounded ephemeral public-to-private token mapping, never exposes studio keys."""
    def __init__(self,clock=monotonic):
        self.clock=clock
        self.lock=Lock()
        self.sessions={}

    def prune(self):
        now=self.clock()
        self.sessions={k:v for k,v in self.sessions.items() if v[1]>now}

    def issue(self,upstream):
        if not isinstance(upstream,str) or not TOKEN.fullmatch(upstream):
            raise ValueError("Invalid upstream session")
        with self.lock:
            self.prune()
            if len(self.sessions)>=32:
                raise ValueError("Pilot session capacity exhausted")
            key=token_urlsafe(32)
            self.sessions[key]=(upstream,self.clock()+900)
            return key

    def resolve(self,key):
        with self.lock:
            self.prune()
            entry=self.sessions.get(key)
            return entry[0] if entry else None

    def revoke(self,key):
        with self.lock:
            self.sessions.pop(key,None)


class Gateway:
    def __init__(self,hostname,upstream_port,pilot_key,upstream_key,*,voicemail=False):
        if not isinstance(hostname,str) or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?",hostname) or "." not in hostname:
            raise ValueError("Explicit HTTPS hostname required")
        if type(upstream_port) is not int or not 1<=upstream_port<=65535:
            raise ValueError("Invalid local studio port")
        if any(not isinstance(k,str) or not TOKEN.fullmatch(k) for k in (pilot_key,upstream_key)) or pilot_key==upstream_key:
            raise ValueError("Separate random pilot and upstream invitation keys required")
        self.voicemail=voicemail
        self.routes=({"/api/join","/api/mode","/api/caller/audio"} if voicemail else ROUTES)
        self.hostname=hostname
        self.origin="https://"+hostname
        self.upstream_port=upstream_port
        self.pilot_key=pilot_key
        self.upstream_key=upstream_key
        self.rates=RateLimits()
        self.sessions=PilotSessions()

    def authorized(self,path,key):
        if path=="/api/mode":
            return True
        if path=="/api/join":
            return TOKEN.fullmatch(key) is not None and hmac.compare_digest(key,self.pilot_key)
        return TOKEN.fullmatch(key) is not None and self.sessions.resolve(key) is not None

    def forward(self,path,key,body,mime):
        if path not in self.routes:
            return 404,b'{"error":"Not found"}',"application/json"
        if path=="/api/mode":
            return 200,(b'{"autonomous":true,"voicemail":true}' if self.voicemail else b'{"autonomous":true}'),"application/json"
        public_key=key
        if path=="/api/join":
            if not self.authorized(path,key):
                return 403,b'{"error":"Invitation required"}',"application/json"
            key=self.upstream_key
        else:
            key=self.sessions.resolve(public_key)
            if key is None:
                return 403,b'{"error":"Caller authorization required"}',"application/json"
        origin=f"http://127.0.0.1:{self.upstream_port}"
        conn=http.client.HTTPConnection("127.0.0.1",self.upstream_port,timeout=6)
        try:
            # Fail closed if the configured studio is running its manual mode.
            headers={"Origin":origin,"Content-Type":"application/json"}
            conn.request("POST","/api/mode",b"{}",headers)
            mode=conn.getresponse()
            mode_body=mode.read(8193)
            expected={"autonomous":True,"voicemail":True} if self.voicemail else {"autonomous":True}
            if mode.status!=200 or len(mode_body)>8192 or json.loads(mode_body)!=expected:
                raise ValueError("Autonomous upstream unavailable")
            conn.close()
            conn.request("POST",path,body,{"Origin":origin,"Authorization":"Bearer "+key,
                                           "Content-Type":mime})
            response=conn.getresponse()
            content_type=response.getheader("Content-Type")
            if response.status!=200:
                status=response.status if response.status in (400,403,404,429,503) else 503
                if status==403 and path!="/api/join":
                    self.sessions.revoke(public_key)
                return status,b'{"error":"Caller request refused or unavailable"}',"application/json"
            if content_type=="audio/wav" and path=="/api/caller/return":
                limit=MAX_REPLY
            elif content_type=="application/json":
                limit=8192
            else:
                raise ValueError("Unexpected upstream response")
            result=response.read(limit+1)
            if not result or len(result)>limit:
                raise ValueError("Invalid upstream response size")
            if content_type=="application/json":
                value=json.loads(result)
                if not isinstance(value,dict):
                    raise ValueError("Invalid upstream JSON")
                if path=="/api/join":
                    state="ready" if self.voicemail else "waiting"
                    if set(value)!={"token","state"} or value["state"]!=state:
                        raise ValueError("Invalid join response")
                    value={"token":self.sessions.issue(value["token"]),"state":state}
                elif path=="/api/caller/status":
                    fields={"state","review_pending","host_pending","return_pending"}
                    if set(value)!=fields or value["state"] not in ("waiting","screened","active") or any(type(value[k]) is not bool for k in fields-{"state"}):
                        raise ValueError("Invalid caller status")
                elif path=="/api/caller/audio":
                    if self.voicemail:
                        if set(value)!={"accepted"} or value["accepted"] is not True:
                            raise ValueError("Invalid mailbox receipt")
                    elif set(value)!={"utterance"} or not isinstance(value["utterance"],str) or not 1<=len(value["utterance"])<=100:
                        raise ValueError("Invalid utterance response")
                    value={"accepted":True}
                elif path=="/api/caller/hangup":
                    if value!={"closed":True}:
                        raise ValueError("Invalid hangup response")
                    self.sessions.revoke(public_key)
                elif path=="/api/caller/return" and value!={"ready":False}:
                    raise ValueError("Invalid return status")
                result=json.dumps(value,separators=(",",":")).encode()
            return 200,result,content_type
        except (OSError,ValueError,http.client.HTTPException):
            return 503,b'{"error":"Call service unavailable"}',"application/json"
        finally:
            conn.close()


class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,gateway,port=8767):
        self.gateway=gateway
        self.slots=BoundedSemaphore(8)
        super().__init__(("127.0.0.1",port),Handler)

    def get_request(self):
        sock,addr=super().get_request()
        sock.settimeout(5)
        return sock,addr

    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self,request,address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def permitted(self,post=False):
        origin=self.headers.get("Origin")
        return (self.headers.get_all("Host",[])==[self.server.gateway.hostname]
                and self.headers.get("Sec-Fetch-Site")!="cross-site"
                and (origin==self.server.gateway.origin if post or origin is not None else True))

    def reply(self,status,body,mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Permissions-Policy","microphone=(self), camera=(), geolocation=()")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'self'; connect-src 'self'; media-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.permitted():
            return self.reply(403,b'{"error":"Origin refused"}')
        asset=ASSETS.get(self.path)
        if self.server.gateway.voicemail and self.path in ("/","/app.js"):
            name="index.html" if self.path=="/" else "app.js"
            asset=(ROOT/"voicemail"/name,asset[1])
        if not asset:
            return self.reply(404,b'{"error":"Not found"}')
        self.reply(200,asset[0].read_bytes(),asset[1])

    def do_POST(self):
        if not self.permitted(True):
            return self.reply(403,b'{"error":"Origin refused"}')
        if self.path not in self.server.gateway.routes:
            return self.reply(404,b'{"error":"Not found"}')
        try:
            auth=self.headers.get_all("Authorization",[])
            key=auth[0][7:] if len(auth)==1 and auth[0].startswith("Bearer ") else ""
            if not self.server.gateway.authorized(self.path,key):
                return self.reply(403,b'{"error":"Authorization required"}')
            if not self.server.gateway.rates.allow(self.path,key):
                return self.reply(429,b'{"error":"Too many requests"}')
            lengths=self.headers.get_all("Content-Length",[])
            if self.headers.get("Transfer-Encoding") is not None or len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,8}",lengths[0]):
                raise ValueError()
            size=int(lengths[0])
            raw=self.path=="/api/caller/audio"
            mime="audio/wav" if raw else "application/json"
            if not 0<size<=(MAX_WAV if raw else 8192) or self.headers.get_content_type()!=mime:
                raise ValueError()
            body=self.rfile.read(size)
            if len(body)!=size:
                raise ValueError()
            if not raw and not isinstance(json.loads(body),dict):
                raise ValueError()
            self.reply(*self.server.gateway.forward(self.path,key,body,mime))
        except (ValueError,TypeError):
            self.reply(400,b'{"error":"Invalid request"}')
        except OSError:
            self.close_connection=True


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hostname",required=True)
    parser.add_argument("--upstream-port",type=int,default=8766)
    parser.add_argument("--port",type=int,default=8767)
    parser.add_argument("--voicemail",action="store_true",help="Only asynchronous message intake; requires matching upstream")
    args=parser.parse_args()
    if args.port==args.upstream_port:
        parser.error("Gateway and studio ports must differ")
    gateway=Gateway(args.hostname,args.upstream_port,os.environ.get("NIGHT_SIGNAL_PILOT_KEY"),
                    os.environ.get("NIGHT_SIGNAL_CALLER_INVITE"),voicemail=args.voicemail)
    with Server(gateway,args.port) as server:
        print(f"Listener pilot origin: 127.0.0.1:{server.server_port}; expected HTTPS host {gateway.hostname}",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    main()
