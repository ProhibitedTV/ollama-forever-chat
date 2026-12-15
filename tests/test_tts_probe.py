import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from programming import Program,Host
from session_store import SessionStore
from tts_probe import validate_session,summarize


class TTSProbeTests(unittest.TestCase):
    def test_requires_exact_two_bounded_committed_turns(self):
        with TemporaryDirectory() as root:
            store=SessionStore(Path(root)/"db")
            session=store.create("a","b","topic",Program((Host("Elias","Curious"),Host("Grant","Skeptic")),("topic",))).id
            store.append(session,0,"A strange light.")
            with self.assertRaises(ValueError):validate_session(store.path,session)
            store.append(session,1,"Check the timing.")
            self.assertEqual(validate_session(store.path,session),[3,3])

    def test_peak_and_timeout_evidence(self):
        samples=[{"phase":"baseline","gpu":[{"index":0,"memory_used_mib":800}]},
                 {"phase":"render","gpu":[{"index":0,"memory_used_mib":10400}]},
                 {"phase":"render","gpu":None},
                 {"phase":"render","gpu":[{"index":0,"memory_used_mib":9500}]}]
        def event(turn):
            return json.dumps(dict(turn=turn,agent="AB"[turn],words=45,created=True,
                render_elapsed_seconds=30,caption_end_seconds=20,render_to_speech_ratio=1.5))
        complete=summarize(samples,[event(0),event(1)],[45,45],0,False,62)
        self.assertTrue(complete["complete"])
        self.assertEqual(complete["gpu_sampled_peak_total_device_mib"],{"0":10400})
        self.assertEqual(complete["sample_errors"],1)
        self.assertTrue(complete["gpu_evidence_available"])
        timeout=summarize(samples,[event(0)],[45,45],1,True,440)
        self.assertFalse(timeout["complete"])
        self.assertTrue(timeout["timed_out"])
        self.assertEqual(len(timeout["turns"]),1)
        self.assertEqual(timeout["gpu_sampled_peak_total_device_mib"],{"0":10400})
