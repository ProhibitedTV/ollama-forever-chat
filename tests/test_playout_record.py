import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
import wave

from audio_mastering import GAP_FRAMES, SAMPLE_RATE
from playout_journal import PlayoutJournal
from playout_record import exclusive, record_event, rehearse
from station_scheduler import Cue


def wav(path, rate, channels, frames):
    with wave.open(str(path), "wb") as f:
        f.setframerate(rate)
        f.setnchannels(channels)
        f.setsampwidth(2)
        f.writeframes(b"\x01\x00" * channels * frames)


def fake_encoder(source, target, _):
    with wave.open(str(source), "rb") as f:
        frames = f.getnframes() * 48000 // f.getframerate()
    wav(target, 48000, 2, frames)


class RecordingSinkTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.queue = self.root / "queue"
        self.queue.mkdir()
        self.out = self.root / "out"
        music = self.root / "break.wav"
        wav(music, 48000, 2, 48000)
        self.cues = [Cue("break", "break", music, hashlib.sha256(music.read_bytes()).hexdigest(), 1)]
        self.j = PlayoutJournal(self.root / "playout.db", self.queue, "session", self.cues, buffer_seconds=0)

    def speech(self):
        frames = GAP_FRAMES + SAMPLE_RATE
        stem = "000000000000-A"
        wav(self.queue / (stem + ".wav"), SAMPLE_RATE, 1, frames)
        (self.queue / (stem + ".clip.json")).write_text(json.dumps({
            "schema": 1, "session_id": "session", "turn": 0, "agent": "A",
            "wav": stem + ".wav", "sample_rate": SAMPLE_RATE, "channels": 1,
            "frames": frames, "caption": "Test", "caption_start_seconds": 0,
            "caption_end_seconds": 1, "duration_seconds": frames / SAMPLE_RATE
        }), encoding="utf-8")

    def test_fallback_then_speech(self):
        self.assertEqual(rehearse(self.j, self.out, events=1, encoder=fake_encoder)[0]["event"]["kind"], "break")
        self.speech()
        result = rehearse(self.j, self.out, events=1, encoder=fake_encoder)[0]
        self.assertEqual(result["event"]["kind"], "speech")
        self.assertEqual(result["frames"], 60000)
        self.assertEqual(result["caption_end_frame"], 48000)
        self.assertEqual(self.j.status()["cursor"], 1)

    def test_publication_before_ack_reused(self):
        self.out.mkdir()
        e = self.j.next_event()
        original = record_event(self.j, e, self.out, encoder=fake_encoder)
        def never(*args):
            self.fail("Already published event should not be re-encoded")
        self.assertEqual(rehearse(self.j, self.out, events=1, encoder=never)[0], original)
        self.assertEqual(self.j.status()["sequence"], 1)

    def test_bad_output_does_not_ack(self):
        def wrong(source, target, _):
            wav(target, 48000, 2, 100)
        with self.assertRaises(ValueError):
            rehearse(self.j, self.out, events=1, encoder=wrong)
        self.assertEqual(self.j.status()["sequence"], 0)
        self.assertFalse((self.out / "000000000000").exists())

    def test_corrupt_published_event_not_reused(self):
        self.out.mkdir()
        e = self.j.next_event()
        record_event(self.j, e, self.out, encoder=fake_encoder)
        (self.out / "000000000000" / "audio.wav").write_bytes(b"broken")
        with self.assertRaises((ValueError, EOFError, wave.Error)):
            rehearse(self.j, self.out, events=1, encoder=fake_encoder)
        self.assertEqual(self.j.status()["sequence"], 0)

    def test_output_pin(self):
        rehearse(self.j, self.out, events=1, encoder=fake_encoder)
        with self.assertRaises(ValueError):
            rehearse(self.j, self.root / "other", events=1, encoder=fake_encoder)

    def test_exclusive_lock(self):
        with exclusive(self.j):
            with self.assertRaises(RuntimeError):
                rehearse(self.j, self.out, events=1, encoder=fake_encoder)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg unavailable")
    def test_real_encoder_speech(self):
        self.speech()
        self.assertEqual(rehearse(self.j, self.out, events=1)[0]["frames"], 60000)

    def test_paced_presentation_follows_actual_recorded_events(self):
        from presentation import Presentation,read
        now=[0]
        states=[]
        path=self.root/"presentation.json"
        def wait(seconds):
            data=read(path)
            states.append(data["phase"])
            now[0]+=seconds
            if data["phase"]=="break":
                self.speech()
        p=Presentation(path,clock=lambda:now[0],wait=wait)
        result=rehearse(self.j,self.out,events=2,encoder=fake_encoder,presentation=p)
        self.assertEqual([r["event"]["kind"] for r in result],["break","speech"])
        self.assertIn("break",states)
        self.assertIn("speech",states)
        self.assertEqual(read(path)["phase"],"stopped")
        self.assertAlmostEqual(now[0],2.25)
        self.assertEqual(self.j.status()["cursor"],1)

    def test_paced_failure_preserves_pending_event(self):
        from presentation import Presentation,read
        path=self.root/"presentation.json"
        def fail(_):raise RuntimeError("Injected interruption")
        p=Presentation(path,wait=fail)
        with self.assertRaises(RuntimeError):
            rehearse(self.j,self.out,events=1,encoder=fake_encoder,presentation=p)
        self.assertEqual(self.j.status()["sequence"],0)
        self.assertEqual(read(path)["phase"],"failed")
