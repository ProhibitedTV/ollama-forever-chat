import json
from pathlib import Path
import tempfile
import unittest
import wave

from audio_mastering import GAP_FRAMES, SAMPLE_RATE
from record_show import record, read_clip, timestamp


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.queue = self.root / "queue"
        self.queue.mkdir()
        self.output = self.root / "recording"
        self.session = "session"

    def clip(self, turn, text="hello", speech=2400):
        agent = "AB"[turn % 2]
        stem = f"{turn:012d}-{agent}"
        path = self.queue / (stem + ".wav")
        frames = speech + GAP_FRAMES
        with wave.open(str(path), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(SAMPLE_RATE)
            output.writeframes(b"\x01\x00" * speech + b"\x00\x00" * GAP_FRAMES)
        manifest = self.queue / (stem + ".clip.json")
        manifest.write_text(json.dumps({
            "schema": 1, "session_id": self.session, "turn": turn, "agent": agent,
            "wav": path.name, "caption": text, "sample_rate": SAMPLE_RATE,
            "channels": 1, "frames": frames, "duration_seconds": frames / SAMPLE_RATE,
            "caption_start_seconds": 0, "caption_end_seconds": speech / SAMPLE_RATE,
        }), encoding="utf-8")
        return path, manifest

    def test_recording_and_frame_aligned_captions(self):
        self.clip(0, "one")
        self.clip(1, "two")
        result = record(self.queue, self.session, self.output, turns=2, timeout=0)
        self.assertEqual(result["frames"], 2 * (2400 + GAP_FRAMES))
        self.assertEqual(result["waited_clips"], 0)
        with wave.open(str(self.output / "show.wav"), "rb") as audio:
            self.assertEqual(audio.getnframes(), result["frames"])
            self.assertEqual(len(audio.readframes(result["frames"])), result["frames"] * 2)
        vtt = (self.output / "show.vtt").read_text()
        self.assertIn("00:00:00.000 --> 00:00:00.100", vtt)
        self.assertIn("00:00:00.350 --> 00:00:00.450", vtt)
        self.assertEqual(json.loads((self.output / "report.json").read_text()), result)

    def test_buffer_wait_then_recovery(self):
        self.clip(0)
        ticks = [0.0]
        def wait(seconds):
            ticks[0] += seconds
            self.clip(1)
        report = record(self.queue, self.session, self.output, turns=2,
                        prebuffer=1, timeout=1, clock=lambda: ticks[0], wait=wait)
        self.assertEqual(report["waited_clips"], 1)
        self.assertEqual(report["wait_seconds"], .25)

    def test_timeout_does_not_publish_partial_recording(self):
        self.clip(0)
        with self.assertRaises(TimeoutError):
            record(self.queue, self.session, self.output, turns=2, prebuffer=1, timeout=0)
        self.assertFalse(self.output.exists())

    def test_corrupt_wav_does_not_publish(self):
        self.clip(0)
        path, _ = self.clip(1)
        path.write_bytes(path.read_bytes()[:-4])
        with self.assertRaises(ValueError):
            record(self.queue, self.session, self.output, turns=2, timeout=0)
        self.assertFalse(self.output.exists())

    def test_wrong_manifest_session_rejected(self):
        self.clip(0)
        with self.assertRaises(ValueError):
            read_clip(self.queue, "wrong", 0)

    def test_ready_missing_wav_is_error(self):
        path, _ = self.clip(0)
        path.unlink()
        with self.assertRaises(ValueError):
            read_clip(self.queue, self.session, 0)

    def test_caption_escaping_and_nonzero_start(self):
        self.clip(7, "<b>hello</b>\n\n--> & world")
        result = record(self.queue, self.session, self.output, start=7,
                        turns=1, prebuffer=1, timeout=0)
        self.assertEqual(result["next_turn"], 8)
        self.assertIn("Agent B: &lt;b&gt;hello&lt;/b&gt; --&gt; &amp; world",
                      (self.output / "show.vtt").read_text())

    def test_existing_destination_not_overwritten(self):
        self.output.mkdir()
        (self.output / "keep").write_text("original")
        with self.assertRaises(FileExistsError):
            record(self.queue, self.session, self.output)
        self.assertEqual((self.output / "keep").read_text(), "original")

    def test_timestamp_does_not_wrap_at_hour(self):
        self.assertEqual(timestamp(3661 * SAMPLE_RATE), "01:01:01.000")

    def test_invalid_settings(self):
        with self.assertRaises(ValueError):
            record(self.queue, self.session, self.output, turns=1, prebuffer=2)


if __name__ == "__main__":
    unittest.main()
