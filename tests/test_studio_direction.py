import tempfile
from pathlib import Path
import unittest
import wave

from visual.direction_plan import envelope, plan, RATE, FPS


class DirectionTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)

    def clip(self,name,seconds,amplitude=4000,channels=1):
        p=self.root/name
        with wave.open(str(p),"wb") as f:
            f.setnchannels(channels)
            f.setsampwidth(2)
            f.setframerate(RATE)
            f.writeframes(amplitude.to_bytes(2,"little",signed=True)*int(seconds*RATE)*channels)
        return p

    def test_silence_and_speaking(self):
        self.assertEqual(envelope(self.clip("silent.wav",1,0)),[0.]*FPS)
        p=self.clip("speech.wav",1)
        q=plan([("ELIAS",p),("GRANT",p)])
        self.assertEqual(q["frame_end"],60)
        self.assertGreater(q["frames"][0]["ELIAS"]["jaw"],0)
        self.assertEqual(q["frames"][0]["GRANT"]["jaw"],0)
        self.assertEqual(q["frames"][30]["ELIAS"]["jaw"],0)
        self.assertGreater(q["frames"][30]["GRANT"]["jaw"],0)

    def test_camera_dwell_and_repeatable(self):
        p=self.clip("long.wav",10)
        a=plan([("GRANT",p)])
        self.assertEqual(a,plan([("GRANT",p)]))
        self.assertEqual(a["events"][0]["cuts"],[(1,"CAM_WIDE"),(61,"CAM_GRANT"),(241,"CAM_WIDE")])

    def test_reject_invalid_audio_and_host(self):
        with self.assertRaises(ValueError):
            envelope(self.clip("stereo.wav",1,channels=2))
        with self.assertRaises(ValueError):
            plan([("caller",self.clip("mono.wav",1))])

    def test_partial_frame(self):
        p=self.clip("partial.wav",.05)
        self.assertEqual(len(envelope(p)),2)
