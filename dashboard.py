"""Read-only dashboard: loopback by default, optional identity-gated Tailscale Serve."""
import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
import wave

from audio_mastering import SAMPLE_RATE, GAP_FRAMES
from record_show import read_clip, copy_pcm
from session_store import SessionStore
from research import assigned_topic
from caller_health import read as read_caller_health
from station_health import read as read_station_health
from station_supervisor import read as read_supervisor_health
from playout_health import read as read_playout_health

ASSETS = Path(__file__).resolve().parent / "dashboard"
MAX_BUFFER = 20
MAX_TURN = 10**12 - 1


class Dashboard:
    def __init__(self, db, queue, session, health=None, caller_health=None, station_health=None, supervisor_health=None, playout_health=None):
        self.db = Path(db).expanduser().resolve()
        self.queue = Path(queue).expanduser().resolve()
        self.session = session
        self.health = Path(health).expanduser() if health else None
        self.caller_health = Path(caller_health).expanduser() if caller_health else None
        self.station_health = Path(station_health).expanduser() if station_health else None
        self.supervisor_health = Path(supervisor_health).expanduser() if supervisor_health else None
        self.playout_health = Path(playout_health).expanduser() if playout_health else None
        if not self.queue.is_dir():
            raise ValueError("Queue directory must exist")
        self.snapshot(0)

    def snapshot(self, cursor):
        if not 0 <= cursor <= MAX_TURN:
            raise ValueError("Invalid cursor")
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("BEGIN")
            row = db.execute(
                "SELECT sessions.*, programs.config FROM sessions LEFT JOIN programs "
                "ON sessions.id = programs.session_id WHERE sessions.id = ?", (self.session,)
            ).fetchone()
            if row is None:
                raise ValueError("Unknown session")
            session = SessionStore.decode(row)
            history = db.execute("SELECT number, slot, text FROM turns WHERE session_id=? "
                                 "ORDER BY number DESC LIMIT 12", (self.session,)).fetchall()
            topic=assigned_topic(db,session,session.next_turn)
            topics={turn:assigned_topic(db,session,turn) for turn in range(cursor,min(session.next_turn,cursor+MAX_BUFFER))}
        hosts = ([h.name for h in session.program.hosts] if session.program else ["Agent A", "Agent B"])
        clips = []
        for turn in range(cursor, min(session.next_turn, cursor + MAX_BUFFER)):
            clip = read_clip(self.queue, self.session, turn)
            if clip is None:
                break
            clips.append({"turn": turn, "agent": clip.agent, "caption": clip.caption,
                          "speaker": clip.speaker or hosts[0 if clip.agent == "A" else 1],
                          "topic": topics[turn],
                          "duration": clip.frames / SAMPLE_RATE,
                          "speech_duration": (clip.frames - GAP_FRAMES) / SAMPLE_RATE})
        health = None
        if self.health:
            try:
                data = json.loads(self.health.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("session_id") == self.session:
                    health = {k: data.get(k) for k in ("state", "updated_at", "next_turn")}
            except (OSError, ValueError):
                pass
        return {"session": self.session, "hosts": hosts, "models": [session.model_a, session.model_b],
                "topic": topic, "committed": session.next_turn, "clips": clips,
                "buffer_seconds": sum(c["duration"] for c in clips),
                "buffer_capped": len(clips) == MAX_BUFFER,
                "caller_health": read_caller_health(self.caller_health) if self.caller_health else None,
                "caller_health_configured": self.caller_health is not None,
                "station_health": read_station_health(self.station_health) if self.station_health else None,
                "station_health_configured": self.station_health is not None,
                "supervisor_health": read_supervisor_health(self.supervisor_health) if self.supervisor_health else None,
                "supervisor_health_configured": self.supervisor_health is not None,
                "playout_health": read_playout_health(self.playout_health) if self.playout_health else None,
                "playout_health_configured": self.playout_health is not None,
                "history": [{"turn": n, "agent": "AB"[s], "text": t[:4000]}
                            for n, s, t in reversed(history)], "health": health}

    def audio(self, turn):
        import io
        clip = read_clip(self.queue, self.session, turn)
        if clip is None:
            return None
        # Validate and reconstruct a bounded WAV before sending any bytes.
        # Only ready clips with canonical filenames are reachable.
        out = io.BytesIO()
        with wave.open(out, "wb") as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(SAMPLE_RATE)
            copy_pcm(clip, writer)
        return out.getvalue()


class TailnetAccess:
    """Trust identity headers only from a local Tailscale Serve reverse proxy.

    A local process can forge headers; the host itself must be trusted.
    Never proxy this backend through Funnel or another reverse proxy.
    """
    def __init__(self, origin, logins):
        url = urlsplit(origin)
        if (url.scheme != "https" or not url.hostname
                or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+\.ts\.net", url.hostname)
                or url.username is not None or url.password is not None
                or url.path or url.query or url.fragment
                or url.netloc != url.hostname + (f":{url.port}" if url.port else "")):
            raise ValueError("Supply exact HTTPS .ts.net origin, without a trailing slash")
        if not logins or any(not isinstance(login,str) or not 1<=len(login)<=254
                or not login.isascii() or not re.fullmatch(r"[^\s@]+@[^\s@]+",login) for login in logins):
            raise ValueError("Explicit Tailscale user login allowlist required")
        self.origin = origin
        self.authority = url.netloc
        self.logins = frozenset(logins)

    def permits(self, headers, port):
        hosts = headers.get_all("Host", [])
        origins = headers.get_all("Origin", [])
        identities = headers.get_all("Tailscale-User-Login", [])
        # Some proxy versions preserve the external Host; others rewrite it.
        allowed = {self.authority, f"127.0.0.1:{port}", f"localhost:{port}"}
        return (len(hosts)==1 and hosts[0] in allowed
                and (not origins or origins == [self.origin])
                and headers.get("Sec-Fetch-Site") != "cross-site"
                and len(identities)==1 and identities[0] in self.logins)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, dashboard, port, tailnet=None):
        self.dashboard = dashboard
        self.tailnet = tailnet
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_payload(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; media-src blob:; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, data):
        self.send_payload(status, json.dumps(data, ensure_ascii=True).encode(), "application/json")

    def do_GET(self):
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        local = (self.headers.get_all("Host", []) in [[h] for h in allowed]
                 and self.headers.get_all("Origin", []) in [[], *[["http://" + h] for h in allowed]]
                 and self.headers.get("Sec-Fetch-Site") != "cross-site")
        permitted = self.server.tailnet.permits(self.headers, port) if self.server.tailnet else local
        if not permitted:
            self.json(403, {"error": "Dashboard access denied"})
            return
        try:
            path = urlsplit(self.path)
            if path.netloc or path.scheme or path.query or path.fragment:
                self.json(404, {"error": "Not found"})
                return
            assets = {"/": ("index.html", "text/html; charset=utf-8"),
                      "/app.js": ("app.js", "application/javascript; charset=utf-8"),
                      "/style.css": ("style.css", "text/css; charset=utf-8")}
            if path.path in assets:
                name, mime = assets[path.path]
                self.send_payload(200, (ASSETS / name).read_bytes(), mime)
                return
            match = re.fullmatch(r"/api/(status|audio)/([0-9]{1,12})", path.path)
            if match:
                kind, turn = match.group(1), int(match.group(2))
                if kind == "status":
                    self.json(200, self.server.dashboard.snapshot(turn))
                else:
                    audio = self.server.dashboard.audio(turn)
                    if audio is None:
                        self.json(404, {"error": "Clip not ready"})
                    else:
                        self.send_payload(200, audio, "audio/wav")
                return
            self.json(404, {"error": "Not found"})
        except (BrokenPipeError, ConnectionResetError):
            return
        except (OSError, ValueError, EOFError, wave.Error, sqlite3.Error, KeyError):
            self.json(503, {"error": "Local data unavailable or inconsistent"})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--queue", type=Path, required=True)
    p.add_argument("--session", required=True)
    p.add_argument("--health", type=Path)
    p.add_argument("--caller-health", type=Path, help="Aggregate caller telemetry JSON")
    p.add_argument("--station-health",type=Path,help="Read-only hardware/OBS telemetry JSON")
    p.add_argument("--supervisor-health",type=Path,help="Read-only service recovery telemetry JSON")
    p.add_argument("--playout-health",type=Path,help="Persistent audio submission telemetry JSON")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--tailscale-origin", help="Exact HTTPS .ts.net origin")
    p.add_argument("--tailscale-login", action="append", help="Allowed Serve user login; repeat for additional users")
    args = p.parse_args(argv)
    if bool(args.tailscale_origin) != bool(args.tailscale_login):
        p.error("Tailscale origin and login allowlist must be supplied together")
    try:
        tailnet = TailnetAccess(args.tailscale_origin,args.tailscale_login) if args.tailscale_origin else None
    except ValueError as exc:
        p.error(str(exc))
    with Server(Dashboard(args.db, args.queue, args.session, args.health, args.caller_health, args.station_health, args.supervisor_health, args.playout_health), args.port, tailnet) as server:
        print(f"Dashboard backend: 127.0.0.1:{server.server_port}", flush=True)
        if tailnet:
            print(f"Private Serve origin expected: {tailnet.origin}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
