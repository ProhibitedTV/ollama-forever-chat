from array import array
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
import wave

from audio_mastering import GAP_FRAMES, SAMPLE_RATE, master_wav, mastered_backend
from audio_spool import AudioProfile, AudioSpool
from audio_worker import follow, recover_cursor
from session_store import SessionStore


def write_pcm(path, samples, channels=1, rate=SAMPLE_RATE):
    data = array("h", samples)
    if sys.byteorder == "big":
        data.byteswap()
    with wave.open(str(path), "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(data.tobytes())


def fake(text, voice, output):
    write_pcm(output, [1000, -1000] * 120)


class AudioWorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = SessionStore(self.root / "db")
        self.session = self.store.create("a", "b", "topic")
        self.store.append(self.session.id, 0, "first")
        self.spool = AudioSpool(self.root / "spool", self.session.id,
                               AudioProfile("master-v1", "one", "two"))
        self.synth = mastered_backend(fake)
        self.events = []

    def test_mastering_levels_and_pause(self):
        path = self.root / "clip.wav"
        write_pcm(path, [1000, -1000] * 120)
        master_wav(path)
        with wave.open(str(path), "rb") as clip:
            self.assertEqual(clip.getnframes(), 240 + GAP_FRAMES)
            self.assertEqual(clip.getnchannels(), 1)
            data = array("h")
            data.frombytes(clip.readframes(clip.getnframes()))
            if sys.byteorder == "big":
                data.byteswap()
        rms = math.sqrt(sum(s*s for s in data[:240]) / 240)
        self.assertAlmostEqual(rms, 3277, delta=2)
        self.assertTrue(all(s == 0 for s in data[240:]))

    def test_stereo_and_peak_ceiling(self):
        path = self.root / "stereo.wav"
        write_pcm(path, [32767, 32767] + [1, 1] * 999, channels=2)
        master_wav(path)
        with wave.open(str(path), "rb") as clip:
            self.assertEqual(clip.getnchannels(), 1)
            peak = int.from_bytes(clip.readframes(1), "little", signed=True)
        self.assertLessEqual(peak, 29205)

    def test_invalid_rate_and_silence(self):
        path = self.root / "bad.wav"
        write_pcm(path, [1], rate=16000)
        with self.assertRaises(ValueError):
            master_wav(path)
        write_pcm(path, [0]*100)
        with self.assertRaisesRegex(ValueError, "Silent"):
            master_wav(path)

    def test_caption_and_resume(self):
        cursor = follow(self.store, self.session.id, self.spool, self.synth,
                        self.events.append, max_turns=1)
        self.assertEqual(cursor, 1)
        manifest = self.events[0]
        self.assertEqual(manifest["caption"], "first")
        self.assertAlmostEqual(manifest["caption_end_seconds"], .01)
        self.assertAlmostEqual(manifest["duration_seconds"], .26)
        self.store.append(self.session.id, 1, "second")
        follow(self.store, self.session.id, self.spool, self.synth,
               self.events.append, max_turns=2)
        self.assertEqual([e["turn"] for e in self.events], [0, 1])
        self.assertEqual(recover_cursor(self.spool.directory, self.session.id), 2)

    def test_orphan_wav_is_reused(self):
        turn = self.store.turns_after(self.session.id)[0]
        self.spool.produce(turn, self.synth)
        follow(self.store, self.session.id, self.spool,
               lambda *_: self.fail("already mastered"), self.events.append, max_turns=1)
        self.assertEqual(self.events[0]["turn"], 0)

    def test_console_failure_does_not_lose_ready_clip(self):
        def fail(event):
            raise OSError("console closed")
        with self.assertRaises(OSError):
            follow(self.store, self.session.id, self.spool, self.synth, fail, max_turns=1)
        self.assertEqual(recover_cursor(self.spool.directory, self.session.id), 1)

    def test_missing_audio_detected_on_resume(self):
        follow(self.store, self.session.id, self.spool, self.synth,
               self.events.append, max_turns=1)
        (self.spool.directory / self.events[0]["wav"]).unlink()
        with self.assertRaises(ValueError):
            recover_cursor(self.spool.directory, self.session.id)

    def test_idle_poll_then_new_turn(self):
        follow(self.store, self.session.id, self.spool, self.synth,
               self.events.append, max_turns=1)
        waits = []
        def wait(seconds):
            waits.append(seconds)
            if len(waits) == 1:
                self.store.append(self.session.id, 1, "arrived")
            else:
                raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            follow(self.store, self.session.id, self.spool, self.synth,
                   self.events.append, wait=wait)
        self.assertEqual(waits, [2, 2])
        self.assertEqual([event["turn"] for event in self.events], [0, 1])

    def test_failed_synthesis_leaves_no_ready_manifest(self):
        def fail(*args):
            raise RuntimeError("failed")
        with self.assertRaises(RuntimeError):
            follow(self.store, self.session.id, self.spool, fail,
                   self.events.append, max_turns=1)
        self.assertEqual(recover_cursor(self.spool.directory, self.session.id), 0)


    def test_legacy_bad_turn_never_reaches_synthesis(self):
        from programming import Program,Host
        from speaker_guard import SpeakerViolation
        s=self.store.create("a","b","topic",Program((Host("Elias","Curious"),Host("Grant","Skeptic")),("topic",)))
        self.store.append(s.id,0,"A clean contribution.")
        with self.store.connect() as db:
            db.execute("UPDATE turns SET text=? WHERE session_id=? AND number=0",
                       ("A light. Grant: A plane.",s.id))
        spool=AudioSpool(self.root/"spool",s.id,AudioProfile("master-v1","one","two"))
        with self.assertRaises(SpeakerViolation):
            follow(self.store,s.id,spool,lambda *_:self.fail("synthesis must not run"),self.events.append,max_turns=1)
        self.assertEqual(recover_cursor(spool.directory,s.id),0)
        self.assertEqual(self.events,[])


    def test_overlong_legacy_turn_never_reaches_synthesis(self):
        from programming import Program,Host
        from speaker_guard import DialogueLengthViolation
        s=self.store.create("a","b","topic",Program((Host("Elias","Curious"),Host("Grant","Skeptic")),("topic",)))
        self.store.append(s.id,0,"A clean contribution.")
        with self.store.connect() as db:
            db.execute("UPDATE turns SET text=? WHERE session_id=? AND number=0",
                       ("word "*280,s.id))
        spool=AudioSpool(self.root/"spool",s.id,AudioProfile("master-v1","one","two"))
        with self.assertRaises(DialogueLengthViolation):
            follow(self.store,s.id,spool,lambda *_:self.fail("synthesis must not run"),self.events.append,max_turns=1)
        self.assertEqual(recover_cursor(spool.directory,s.id),0)

    def test_audio_render_metrics_are_diagnostic_only(self):
        follow(self.store,self.session.id,self.spool,self.synth,self.events.append,max_turns=1)
        e=self.events[0]
        self.assertEqual(e["words"],1)
        self.assertTrue(e["created"])
        self.assertGreaterEqual(e["render_elapsed_seconds"],0)
        self.assertGreaterEqual(e["render_to_speech_ratio"],0)
        manifest=json.loads((self.spool.directory/e["wav"]).with_suffix(".clip.json").read_text())
        self.assertNotIn("render_elapsed_seconds",manifest)


if __name__ == "__main__":
    unittest.main()
