from datetime import datetime,timedelta
import http.client
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from presentation import Presentation,Server,read


class OverlayTests(unittest.TestCase):
    def test_stale_and_invalid(self):
        with TemporaryDirectory() as root:
            path=Path(root)/"health.json"
            p=Presentation(path)
            p.write("break",0,10,1)
            stamp=datetime.fromisoformat(read(path)["updated_at"])
            self.assertTrue(read(path,now=stamp+timedelta(seconds=6))["stale"])
            path.write_text('{"private":"data"}')
            self.assertIsNone(read(path))

    def test_local_only_routes(self):
        with TemporaryDirectory() as root:
            path=Path(root)/"health.json"
            Presentation(path).write("preparing",0)
            with Server(path,0) as server:
                thread=Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    def get(path,headers=None):
                        c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                        try:
                            c.request("GET",path,headers=headers or {})
                            r=c.getresponse()
                            return r.status,r.read()
                        finally:c.close()
                    self.assertEqual(get("/")[0],200)
                    self.assertIn(b"preparing",get("/api/presentation")[1])
                    self.assertEqual(get("/api/presentation",{"Host":"other.test"})[0],403)
                    self.assertEqual(get("/health.json")[0],404)
                finally:
                    server.shutdown()
                    thread.join(2)
