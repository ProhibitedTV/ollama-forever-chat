from queue import Queue
from threading import Event
from types import SimpleNamespace
import unittest
from persistent_playout import BLOCK,Prepared,Pump,ReferenceWriter,OutputPresentation,Producer,run_device,DeviceFailure
from pathlib import Path
from tempfile import TemporaryDirectory
import wave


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

    def test_reference_contains_reserve_and_event_exactly(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"reference.wav"
            ref=ReferenceWriter(path)
            ref.start()
            pump=Pump(self.reserve,self.queue,ref)
            pump.step(self.write)
            item=Prepared(None,b"\x02\x00\x02\x00"*10,Event())
            self.queue.put(item)
            pump.step(self.write)
            report=ref.finish(pump.frames)
            self.assertEqual(report["frames"],BLOCK*2)
            with wave.open(str(path),"rb") as f:
                self.assertEqual(f.readframes(f.getnframes()),b"".join(self.output))

    def test_reference_overflow_never_publishes(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"reference.wav"
            ref=ReferenceWriter(path,blocks=1)
            ref.submit(self.reserve)
            ref.submit(self.reserve)
            ref.start()
            self.assertIsNone(ref.finish(BLOCK*2))
            self.assertFalse(path.exists())

    def test_reference_frame_mismatch_never_publishes(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"reference.wav"
            ref=ReferenceWriter(path)
            ref.start()
            ref.submit(self.reserve)
            self.assertIsNone(ref.finish(BLOCK+1))
            self.assertFalse(path.exists())

    def test_partial_event_not_acknowledged(self):
        item=Prepared(None,b"\x02\x00\x02\x00"*(BLOCK*2),Event())
        self.queue.put(item)
        self.pump.step(self.write)
        self.assertFalse(item.done.is_set())
        self.assertEqual(self.pump.report()["partial_event_frames"],BLOCK)

    def test_presentation_follows_device_not_queue(self):
        from presentation import read
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"phase.json"
            pub=OutputPresentation(path,self.pump)
            self.assertFalse(pub.publish_once())
            self.pump.step(self.write)
            self.assertTrue(pub.publish_once())
            self.assertEqual(read(path)["phase"],"reserve")
            self.assertFalse(pub.publish_once())
            self.queue.put(Prepared(SimpleNamespace(kind="speech",sequence=7),
                b"\x02\x00\x02\x00"*(BLOCK*2),Event()))
            self.pump.step(self.write)
            self.assertTrue(pub.publish_once())
            self.assertEqual(read(path)["phase"],"speech")
            self.assertEqual(read(path)["sequence"],7)
            self.pump.step(self.write)
            self.pump.step(self.write)
            self.assertTrue(pub.publish_once())
            self.assertEqual(read(path)["phase"],"reserve")

    def test_stalled_device_does_not_refresh_presentation(self):
        from presentation import read
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"phase.json"
            self.pump.step(self.write)
            stamp=self.pump.presentation[1]
            pub=OutputPresentation(path,self.pump,clock=lambda:stamp+3)
            self.assertFalse(pub.publish_once())
            self.assertIsNone(read(path))

    def test_failed_write_does_not_publish_new_phase(self):
        self.pump.step(self.write)
        previous=self.pump.presentation
        self.queue.put(Prepared(SimpleNamespace(kind="speech",sequence=1),
            b"\x02\x00\x02\x00"*BLOCK,Event()))
        def fail(_):raise OSError("device")
        with self.assertRaises(OSError):self.pump.step(fail)
        self.assertEqual(self.pump.presentation,previous)

    def test_retry_only_preparation_and_never_ack(self):
        from unittest.mock import Mock
        journal=Mock()
        journal.acknowledge.side_effect=OSError("uncertain commit")
        p=Producer(journal,".","ffmpeg")
        item=Prepared(None,self.reserve,Event())
        item.done.set()
        p.prepare=Mock(side_effect=[OSError("temporary"),item])
        p.stop=Mock()
        p.stop.is_set.return_value=False
        p.stop.wait.return_value=False
        p.run()
        self.assertEqual(p.retries,1)
        self.assertEqual(p.prepare.call_count,2)
        journal.acknowledge.assert_called_once()
        self.assertTrue(p.failed.is_set())

    def test_corrupt_event_not_retried(self):
        from unittest.mock import Mock
        p=Producer(Mock(),".","ffmpeg")
        p.prepare=Mock(side_effect=ValueError("invalid audio"))
        p.run()
        self.assertEqual(p.retries,0)
        self.assertTrue(p.failed.is_set())
        p.prepare.assert_called_once()

    def test_playout_health_stale_and_reserve(self):
        from playout_health import Publisher,read
        from datetime import datetime,timedelta
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"health.json"
            producer=SimpleNamespace(state="retrying",retries=2)
            p=Publisher(path,self.pump,producer)
            self.pump.step(self.write)
            self.assertTrue(p.publish_once())
            d=read(path)
            self.assertEqual(d["phase"],"reserve")
            self.assertEqual(d["reserve_frames"],BLOCK)
            self.assertEqual(d["retries"],2)
            self.assertFalse(p.publish_once())
            self.assertTrue(read(path,now=datetime.fromisoformat(d["updated_at"])+timedelta(seconds=6))["stale"])

    def test_failed_mixed_block_rolls_back_both_cursors(self):
        item=Prepared(None,b"\x02\x00\x02\x00"*10,Event())
        self.queue.put(item)
        def fail(_):raise OSError("device")
        with self.assertRaises(OSError):self.pump.step(fail)
        self.assertEqual(self.pump.frames,0)
        self.assertEqual(self.pump.pos,0)
        self.assertEqual(self.pump.reserve_pos,0)
        self.assertEqual(self.pump.reserve_frames,0)
        self.assertFalse(item.done.is_set())
        self.pump.step(self.write)
        self.assertTrue(item.done.is_set())
        self.assertEqual(self.output[0],item.pcm+self.reserve[:(BLOCK-10)*4])

    def test_reconnect_replays_failed_block_only(self):
        from contextlib import contextmanager
        item=Prepared(None,b"\x02\x00\x02\x00"*(2*BLOCK),Event())
        self.queue.put(item)
        calls=[]
        waits=[]
        @contextmanager
        def open_stream():
            calls.append(1)
            index=len(calls)
            def write(raw):
                if index==1 and len(self.output)==1:raise OSError("disconnected")
                return self.write(raw)
            yield SimpleNamespace(write=write)
        run_device(self.pump,open_stream,2*BLOCK,recoverable=(OSError,),wait=waits.append)
        self.assertEqual(b"".join(self.output),item.pcm)
        self.assertTrue(item.done.is_set())
        self.assertEqual(waits,[1])
        self.assertEqual(self.pump.device_failures,1)
        self.assertEqual(self.pump.reconnects,1)

    def test_reconnect_budget_and_no_false_ack(self):
        from contextlib import contextmanager
        item=Prepared(None,self.reserve,Event())
        self.queue.put(item)
        @contextmanager
        def open_stream():
            def fail(_):raise OSError("offline")
            yield SimpleNamespace(write=fail)
        waits=[]
        with self.assertRaises(DeviceFailure):
            run_device(self.pump,open_stream,BLOCK,recoverable=(OSError,),wait=waits.append,attempts=2)
        self.assertEqual(waits,[1,2])
        self.assertEqual(self.pump.device_failures,3)
        self.assertEqual(self.pump.frames,0)
        self.assertFalse(item.done.is_set())

    def test_identity_error_not_retried(self):
        def mismatch():raise ValueError("wrong device")
        with self.assertRaises(ValueError):
            run_device(self.pump,mismatch,BLOCK,recoverable=(OSError,),wait=lambda _:None)
        self.assertEqual(self.pump.device_failures,0)
