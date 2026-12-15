from queue import Queue
from threading import Event
from types import SimpleNamespace
import unittest
from persistent_playout import BLOCK,Prepared,Pump


class PersistentPumpTests(unittest.TestCase):
    def setUp(self):
        self.reserve=b"\x01\x00\x01\x00"*BLOCK
        self.queue=Queue()
        self.pump=Pump(self.reserve,self.queue)
        self.output=[]
    def write(self,data):
        self.output.append(data)
        return False
    def test_missing_producer_keeps_output_continuous(self):
        for _ in range(100):self.pump.step(self.write)
        self.assertEqual(b"".join(self.output),self.reserve*100)
        self.assertEqual(self.pump.report()["reserve_frames"],BLOCK*100)
    def test_event_boundary_fills_from_reserve(self):
        item=Prepared(SimpleNamespace(kind="speech"),b"\x02\x00\x02\x00"*(BLOCK+7),Event())
        self.queue.put(item)
        self.pump.step(self.write)
        self.assertFalse(item.done.is_set())
        self.pump.step(self.write)
        self.assertTrue(item.done.is_set())
        self.assertEqual(b"".join(self.output),item.pcm+self.reserve[:(BLOCK-7)*4])
        self.assertEqual(self.pump.report()["events_accepted"],1)
    def test_write_failure_does_not_ack(self):
        item=Prepared(None,b"\x02\x00\x02\x00"*BLOCK,Event())
        self.queue.put(item)
        def fail(_):raise OSError("device")
        with self.assertRaises(OSError):self.pump.step(fail)
        self.assertFalse(item.done.is_set())
    def test_underflow_reported(self):
        self.pump.step(lambda _:True)
        self.assertEqual(self.pump.report()["device_underflows"],1)
