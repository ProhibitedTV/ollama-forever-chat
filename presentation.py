"""Local read-only OBS overlay for paced off-air recording rehearsals."""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
from pathlib import Path
import tempfile
from time import monotonic,sleep

SCHEMA="night-signal-presentation-v1"
ASSETS=Path(__file__).resolve().parent/"presentation"
PHASES=("preparing","speech","break","bumper","reserve","stopped","failed")


def read(path, *, now=None):
    try:
        with Path(path).open("rb") as f:raw=f.read(8193)
        if len(raw)>8192:return None
        d=json.loads(raw)
        if (not isinstance(d,dict) or set(d)!={"schema","updated_at","phase","sequence","duration_seconds","elapsed_seconds"}
                or d["schema"]!=SCHEMA or d["phase"] not in PHASES
                or (d["sequence"] is not None and (type(d["sequence"]) is not int or not 0<=d["sequence"]<10**12))
                or any(type(d[k]) not in (int,float) or not math.isfinite(d[k]) or not 0<=d[k]<=601
                       for k in ("duration_seconds","elapsed_seconds"))
                or d["elapsed_seconds"]>d["duration_seconds"]):return None
        if d["phase"] in ("speech","break","bumper") and (d["sequence"] is None or d["duration_seconds"]<=0):return None
        if d["phase"]=="reserve" and (d["sequence"] is not None or d["duration_seconds"]<=0):return None
        stamp=datetime.fromisoformat(d["updated_at"])
        if stamp.tzinfo is None:return None
        age=((now or datetime.now(timezone.utc))-stamp).total_seconds()
        if age < -5:return None
        d["age_seconds"]=round(max(0,age),1)
        d["stale"]=age>5
        return d
    except (OSError,ValueError,TypeError,OverflowError):return None


class Presentation:
    """Recording rehearsal timing only; never claims that audio is on air."""
    def __init__(self,path,*,clock=monotonic,wait=sleep):
        self.path=Path(path).resolve()
        if self.path.exists() and read(self.path) is None:
            raise ValueError("Dedicated presentation health file required")
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.clock,self.wait=clock,wait

    def write(self,phase,sequence=None,duration=0,elapsed=0):
        data={"schema":SCHEMA,"updated_at":datetime.now(timezone.utc).isoformat(),
              "phase":phase,"sequence":sequence,"duration_seconds":duration,"elapsed_seconds":elapsed}
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=self.path.parent,delete=False) as f:
                tmp=Path(f.name)
                json.dump(data,f,allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp,self.path)
        finally:
            if tmp:tmp.unlink(missing_ok=True)

    def pace(self,event,duration):
        if event.kind not in ("speech","break","bumper") or not 0<duration<=601:
            raise ValueError("Invalid paced event")
        start=self.clock()
        while True:
            elapsed=min(duration,max(0,self.clock()-start))
            self.write(event.kind,event.sequence,duration,elapsed)
            if elapsed>=duration:return
            self.wait(min(1,duration-elapsed))


class Server(HTTPServer):
    def __init__(self,path,port=8768):
        self.path=Path(path).resolve()
        super().__init__(("127.0.0.1",port),Handler)
    def get_request(self):
        sock,addr=super().get_request()
        sock.settimeout(3)
        return sock,addr


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,status,body,mime):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        hosts={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
        if self.headers.get("Host") not in hosts or self.headers.get("Sec-Fetch-Site")=="cross-site" or self.headers.get("Origin") not in (None,*["http://"+h for h in hosts]):
            return self.reply(403,b"Forbidden","text/plain")
        if self.path=="/api/presentation":
            return self.reply(200,json.dumps(read(self.server.path)).encode(),"application/json")
        assets={"/":("index.html","text/html; charset=utf-8"),
                "/app.js":("app.js","application/javascript; charset=utf-8"),
                "/style.css":("style.css","text/css; charset=utf-8")}
        if self.path not in assets:return self.reply(404,b"Not found","text/plain")
        name,mime=assets[self.path]
        self.reply(200,(ASSETS/name).read_bytes(),mime)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--health",type=Path,required=True)
    p.add_argument("--port",type=int,default=8768)
    a=p.parse_args()
    with Server(a.health,a.port) as server:
        print(f"Off-air overlay: http://127.0.0.1:{server.server_port}",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass


if __name__=="__main__":
    main()
