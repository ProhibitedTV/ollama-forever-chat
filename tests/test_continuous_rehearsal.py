import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

from continuous_rehearsal import assemble,compare,hashfile,RATE


def make(path,levels):
    with wave.open(str(path),"wb") as f:
        f.setnchannels(2);f.setsampwidth(2);f.setframerate(RATE)
        for level,seconds in levels:
            f.writeframes(int(level).to_bytes(2,"little",signed=True)*2*int(seconds*RATE))


class ContinuousRehearsalTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.events=self.root/"events";self.events.mkdir()
        for i,kind in enumerate(("break","speech","bumper")):
            d=self.events/f"{i:012d}";d.mkdir()
            make(d/"audio.wav",[(3000+i,1)])
            (d/"event.json").write_text(json.dumps({"schema":1,"session":"s","journal":"j",
                "event":{"sequence":i,"kind":kind},"sample_rate":RATE,"channels":2,
                "frames":RATE,"audio_sha256":hashfile(d/"audio.wav")}))
    def test_exact_frames_and_picture_cues(self):
        out=self.root/"bundle"
        d=assemble(self.events,out,count=3)
        self.assertEqual(d["frames"],3*RATE)
        self.assertEqual([e["phase"] for e in d["events"]],["break","speech","bumper"])
        self.assertEqual(d["events"][1]["start_frame"],RATE)
        with wave.open(str(out/"continuous.wav"),"rb") as f:
            actual=f.readframes(3*RATE)
        expected=b""
        for i in range(3):
            with wave.open(str(self.events/f"{i:012d}"/"audio.wav"),"rb") as f:expected+=f.readframes(RATE)
        self.assertEqual(actual,expected)
    def test_corruption_refuses_publication(self):
        (self.events/"000000000001"/"audio.wav").write_bytes(b"broken")
        out=self.root/"bundle"
        with self.assertRaises(ValueError):assemble(self.events,out,count=3)
        self.assertFalse(out.exists())
    def test_detects_ten_second_dropout(self):
        ref=self.root/"ref.wav";cap=self.root/"cap.wav"
        make(ref,[(3000,15)]);make(cap,[(3000,2),(0,10),(3000,3)])
        report=compare(ref,cap)
        self.assertFalse(report["passed"])
        self.assertEqual(report["gaps"],[{"start_seconds":2,"end_seconds":12}])
    def test_intentional_silence_and_offset(self):
        ref=self.root/"ref.wav";cap=self.root/"cap.wav"
        make(ref,[(3000,1),(0,2),(3000,1)])
        make(cap,[(0,1),(3000,1),(0,2),(3000,1)])
        self.assertTrue(compare(ref,cap,offset_frames=RATE)["passed"])
    def test_short_capture_not_pass(self):
        ref=self.root/"ref.wav";cap=self.root/"cap.wav"
        make(ref,[(3000,2)]);make(cap,[(3000,1)])
        with self.assertRaises(ValueError):compare(ref,cap)
