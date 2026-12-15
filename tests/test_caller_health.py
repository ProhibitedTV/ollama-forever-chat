from datetime import datetime,timezone,timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from call_console import Console
from caller_health import Publisher,read,snapshot


class CallerHealthTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"health.json"
        self.console=Console(moderator=lambda _:None,transcribe=lambda _:"",host_key="H"*32)
        self.console.review.set_enabled(True)

    def test_write_and_stale(self):
        Publisher(self.path,self.console).publish(force=True)
        data=read(self.path)
        self.assertEqual(data["phase"],"idle")
        self.assertFalse(data["stale"])
        now=datetime.fromisoformat(data["updated_at"])+timedelta(seconds=11)
        self.assertTrue(read(self.path,now=now)["stale"])

    def test_unknown_data_never_forwarded(self):
        data=snapshot(self.console)
        data["alias"]="Private"
        self.path.write_text(json.dumps(data))
        self.assertIsNone(read(self.path))
        with self.assertRaises(ValueError):
            Publisher(self.path,self.console)

    def test_bad_counts_and_future(self):
        data=snapshot(self.console)
        data["queue"]["active"]=2
        self.path.write_text(json.dumps(data))
        self.assertIsNone(read(self.path))
        data=snapshot(self.console)
        data["updated_at"]=(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat()
        self.path.write_text(json.dumps(data))
        self.assertIsNone(read(self.path))

    def test_shutdown_snapshot(self):
        pub=Publisher(self.path,self.console)
        self.console.worker.trip("operator_stop")
        pub.publish(force=True)
        data=read(self.path)
        self.assertEqual(data["phase"],"closed")
        self.assertEqual(data["fault"],"operator_stop")
        self.assertFalse(data["worker_running"])
