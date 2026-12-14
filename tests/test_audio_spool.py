import tempfile
from pathlib import Path
import unittest
import wave

from audio_spool import AudioProfile, AudioSpool, inspect_wav, produce_page
from session_store import SessionStore


def fake_speech(text, voice, path):
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x01\x00" * 240)


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = SessionStore(self.root / "sessions.db")
        self.session = self.store.create("a", "b", "topic")
        self.store.append(self.session.id, 0, "first")
        self.store.append(self.session.id, 1, "second")
        self.profile = AudioProfile("fake-v1", "first voice", "second voice")
        self.spool = AudioSpool(self.root / "audio", self.session.id, self.profile)

    def test_ordered_paging(self):
        self.assertEqual([t.number for t in self.store.turns_after(self.session.id, 1, 1)], [1])
        self.assertEqual(self.store.turns_after(self.session.id, 2), [])
        with self.assertRaises(ValueError):
            self.store.turns_after(self.session.id, 0, 0)
        with self.assertRaises(KeyError):
            self.store.turns_after("unknown")

    def test_host_voices_and_resume(self):
        calls, events = [], []
        def synth(text, voice, path):
            calls.append((text, voice))
            fake_speech(text, voice, path)
        self.assertEqual(produce_page(self.store, self.session.id, self.spool, synth, events.append), 2)
        self.assertEqual(calls, [("first", "first voice"), ("second", "second voice")])
        reopened = AudioSpool(self.root / "audio", self.session.id, self.profile)
        produce_page(self.store, self.session.id, reopened, synth, events.append)
        self.assertEqual(len(calls), 2)
        self.assertEqual([e["created"] for e in events], [True, True, False, False])
        self.assertEqual(events[0]["sample_rate"], 24000)

    def test_failed_synthesis_not_published(self):
        def fail(text, voice, path):
            fake_speech(text, voice, path)
            raise RuntimeError("failure")
        with self.assertRaises(RuntimeError):
            produce_page(self.store, self.session.id, self.spool, fail, lambda _: None)
        self.assertEqual(list(self.spool.directory.iterdir()), [])

    def test_invalid_wav_not_published(self):
        def corrupt(text, voice, path):
            path.write_bytes(b"not a wave")
        with self.assertRaises((EOFError, wave.Error)):
            self.spool.produce(self.store.turns_after(self.session.id)[0], corrupt)
        self.assertEqual(list(self.spool.directory.iterdir()), [])

    def test_truncated_wav_rejected(self):
        path = self.root / "truncated.wav"
        fake_speech("", "", path)
        path.write_bytes(path.read_bytes()[:-10])
        with self.assertRaisesRegex(ValueError, "Truncated"):
            inspect_wav(path)

    def test_profile_change_isolated(self):
        other = AudioSpool(self.root / "audio", self.session.id,
                           AudioProfile("fake-v2", "first voice", "second voice"))
        self.assertNotEqual(other.directory, self.spool.directory)
        with self.assertRaises(ValueError):
            AudioProfile("fake", "same", "Same")

    def test_output_callback_failure_keeps_audio(self):
        def fail(event):
            raise OSError("output closed")
        with self.assertRaises(OSError):
            produce_page(self.store, self.session.id, self.spool, fake_speech, fail)
        events = []
        produce_page(self.store, self.session.id, self.spool, fake_speech, events.append)
        self.assertFalse(events[0]["created"])
        self.assertTrue(events[1]["created"])

    def test_corrupt_existing_file_not_silently_replaced(self):
        turn = self.store.turns_after(self.session.id)[0]
        path, _, _ = self.spool.produce(turn, fake_speech)
        path.write_bytes(b"bad")
        with self.assertRaises((EOFError, wave.Error)):
            self.spool.produce(turn, lambda *_: self.fail("must not regenerate"))
        self.assertEqual(path.read_bytes(), b"bad")


if __name__ == "__main__":
    unittest.main()
