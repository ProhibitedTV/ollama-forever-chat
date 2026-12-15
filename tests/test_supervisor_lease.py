import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from supervisor_lease import acquire,reboot_proven,LeaseBusy


class LeaseTests(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup)
        self.health=Path(t.name)/"supervisor.json"
        self.lease=self.health.with_name("supervisor.json.lock")
        self.old={"kind":"linux_boot_id","machine":"local","value":"11111111-1111-1111-1111-111111111111"}
        self.new=dict(self.old,value="22222222-2222-2222-2222-222222222222")

    def test_reclaim_only_after_proven_reboot(self):
        with acquire(self.health,marker=lambda:self.old):pass
        with self.assertRaises(LeaseBusy):
            with acquire(self.health,marker=lambda:self.old):self.fail()
        with acquire(self.health,marker=lambda:self.new) as lease:
            self.assertEqual(json.loads(lease.read_text())["boot"],self.new)
            lease.unlink()
        self.assertFalse(self.lease.exists())

    def test_live_guard_blocks_even_different_boot_marker(self):
        with acquire(self.health,marker=lambda:self.old) as lease:
            with self.assertRaises(LeaseBusy):
                with acquire(self.health,marker=lambda:self.new):self.fail()
            self.assertEqual(json.loads(lease.read_text())["boot"],self.old)
            lease.unlink()

    def test_legacy_and_malformed_leases_not_removed(self):
        for data in ("123\n","{",json.dumps({"schema":1,"pid":1,"boot":None})):
            self.lease.write_text(data)
            with self.assertRaises(LeaseBusy):
                with acquire(self.health,marker=lambda:self.new):self.fail()
            self.assertEqual(self.lease.read_text(),data)

    def test_windows_uptime_only_proves_shorter_boot(self):
        old={"kind":"windows_uptime_ms","machine":"local","value":90000}
        self.assertTrue(reboot_proven(old,dict(old,value=2000)))
        self.assertFalse(reboot_proven(old,dict(old,value=95000)))
        self.assertFalse(reboot_proven(old,dict(old,value=89500)))
        self.assertFalse(reboot_proven(old,dict(old,machine="foreign",value=2000)))

    def test_exception_preserves_durable_lease(self):
        with self.assertRaises(RuntimeError):
            with acquire(self.health,marker=lambda:self.old):
                raise RuntimeError("uncertain shutdown")
        self.assertTrue(self.lease.exists())
        with self.assertRaises(LeaseBusy):
            with acquire(self.health,marker=lambda:None):self.fail()
