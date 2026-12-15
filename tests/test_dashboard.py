import http.client
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
import wave

from audio_mastering import GAP_FRAMES, SAMPLE_RATE
from dashboard import Dashboard, Server, TailnetAccess
from session_store import SessionStore


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db = root / "db"
        self.store = SessionStore(self.db)
        self.session = self.store.create("a", "b", "topic")
        self.store.append(self.session.id, 0, "<script>bad</script>")
        self.queue = root / "queue"
        self.queue.mkdir()
        self.wav = self.queue / "000000000000-A.wav"
        frames = GAP_FRAMES + 2400
        with wave.open(str(self.wav), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(SAMPLE_RATE)
            out.writeframes(b"\x01\x00" * 2400 + b"\x00\x00" * GAP_FRAMES)
        (self.queue / "000000000000-A.clip.json").write_text(json.dumps({
            "schema": 1, "session_id": self.session.id, "turn": 0, "agent": "A",
            "wav": self.wav.name, "caption": "<script>bad</script>",
            "frames": frames, "sample_rate": SAMPLE_RATE, "channels": 1,
            "duration_seconds": frames/SAMPLE_RATE, "caption_start_seconds": 0,
            "caption_end_seconds": .1,
        }), encoding="utf-8")
        self.dashboard = Dashboard(self.db, self.queue, self.session.id)
        self.server = Server(self.dashboard, 0)
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(self.server.shutdown)

    def get(self, path, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            connection.request("GET", path, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_status_and_buffer(self):
        status, headers, body = self.get("/api/status/0")
        data = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(data["committed"], 1)
        self.assertEqual(data["clips"][0]["caption"], "<script>bad</script>")
        self.assertAlmostEqual(data["buffer_seconds"], .35)
        self.assertFalse(data["buffer_capped"])
        self.assertEqual(data["clips"][0]["speaker"], "Agent A")
        self.assertEqual(data["clips"][0]["topic"], "topic")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_caller_health_is_aggregate_and_authenticated(self):
        from caller_health import Publisher
        from call_console import Console
        console=Console(moderator=lambda _:None,transcribe=lambda _:"",host_key="H"*32)
        console.review.set_enabled(True)
        console.room.submit("Private alias","Private story",adult_confirmed=True,
            ai_notice=True,recording_consent=True,broadcast_consent=True)
        path=self.db.parent/"caller-health.json"
        Publisher(path,console).publish(force=True)
        self.dashboard.caller_health=path
        self.server.tailnet=TailnetAccess("https://anubis.example.ts.net",["owner@example.test"])
        self.assertEqual(self.get("/api/status/0")[0],403)
        status,_,body=self.get("/api/status/0",{"Host":"anubis.example.ts.net",
            "Tailscale-User-Login":"owner@example.test"})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)["caller_health"]["queue"]["waiting"],1)
        self.assertNotIn(b"Private alias",body)
        self.assertNotIn(b"Private story",body)
        self.assertNotIn(b"H"*32,body)

    def test_named_manifest_speaker(self):
        manifest = self.wav.with_suffix(".clip.json")
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["speaker"] = "Elias Vale"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        status, _, body = self.get("/api/status/0")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["clips"][0]["speaker"], "Elias Vale")

    def test_audio_and_missing_clip(self):
        status, headers, body = self.get("/api/audio/0")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "audio/wav")
        self.assertEqual(body[:4], b"RIFF")
        self.assertEqual(self.get("/api/audio/1")[0], 404)

    def test_corrupt_pcm_is_not_served(self):
        self.wav.write_bytes(self.wav.read_bytes()[:-4])
        self.assertEqual(self.get("/api/audio/0")[0], 503)

    def test_foreign_host_origin_and_site_denied(self):
        self.assertEqual(self.get("/", {"Host": "evil.test"})[0], 403)
        self.assertEqual(self.get("/", {"Origin": "https://evil.test"})[0], 403)
        self.assertEqual(self.get("/", {"Sec-Fetch-Site": "cross-site"})[0], 403)

    def test_tailnet_requires_exact_identity_for_all_routes(self):
        self.server.tailnet = TailnetAccess("https://anubis.example.ts.net", ["owner@example.test"])
        trusted = {"Host":"anubis.example.ts.net","Tailscale-User-Login":"owner@example.test"}
        for path in ("/","/app.js","/api/status/0","/api/audio/0"):
            self.assertEqual(self.get(path,trusted)[0],200)
            self.assertEqual(self.get(path,{"Host":"anubis.example.ts.net"})[0],403)
            self.assertEqual(self.get(path,{**trusted,"Tailscale-User-Login":"other@example.test"})[0],403)
        self.assertEqual(self.get("/")[0],403)
        self.assertEqual(self.get("/",{**trusted,"Origin":"https://wrong.example.ts.net"})[0],403)
        self.assertEqual(self.get("/",{**trusted,"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.get("/",{**trusted,"Host":f"127.0.0.1:{self.server.server_port}"})[0],200)

    def test_tailnet_config_validation(self):
        for origin in ("http://anubis.example.ts.net","https://example.com",
                       "https://anubis.example.ts.net/path","https://user@anubis.example.ts.net"):
            with self.assertRaises(ValueError):
                TailnetAccess(origin,["owner@example.test"])
        with self.assertRaises(ValueError):
            TailnetAccess("https://anubis.example.ts.net",[])
        self.assertEqual(TailnetAccess("https://anubis.example.ts.net:8443",
                                      ["owner@example.test"]).authority,"anubis.example.ts.net:8443")

    def test_path_traversal_not_served(self):
        for path in ("/../db", "/api/audio/../../db", "/api/audio/0000000000000", "/api/status/0?x=y"):
            self.assertEqual(self.get(path)[0], 404)

    def test_assets_have_restrictive_policy(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Local studio", body)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(self.get("/app.js")[0], 200)
        self.assertEqual(self.get("/style.css")[0], 200)

    def test_missing_database_not_created(self):
        missing = self.db.parent / "missing"
        import sqlite3
        with self.assertRaises(sqlite3.Error):
            Dashboard(missing, self.queue, self.session.id)
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
