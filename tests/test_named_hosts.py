import json
from pathlib import Path
import unittest

from durable_chat import run_session, spoken_line
from programming import Program
from session_store import SessionStore
from audio_worker import follow
from audio_spool import AudioSpool, AudioProfile
from record_show import record
from test_audio_worker import fake
from audio_mastering import mastered_backend
from tempfile import TemporaryDirectory

class NamedHostTests(unittest.TestCase):
    def test_exact_prefix_only(self):
        self.assertEqual(spoken_line("**Elias Vale:** Keep listening.", "Elias Vale"), "Keep listening.")
        self.assertEqual(spoken_line("Host B: It was three lights.", "Grant Mercer"), "It was three lights.")
        self.assertEqual(spoken_line("I'm Elias Vale. Grant: are you there?", "Elias Vale"),
                         "I'm Elias Vale. Grant: are you there?")

    def test_saved_names_reach_spoken_text_and_captions(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = Program.from_json(Path("examples/night-signal.json").read_text())
            store = SessionStore(root / "session.sqlite")
            session = store.create("a", "b", "unused", config)
            replies = iter(["Elias Vale: I have a question.", "Grant: I have a test."])
            run_session(store, session.id, lambda *_: next(replies), lambda _: None, max_turns=2)
            spool = AudioSpool(root / "queue", session.id, AudioProfile("test", "Ryan", "Aiden"))
            events = []
            follow(store, session.id, spool, mastered_backend(fake), events.append, max_turns=2)
            assert [(m["agent"], m["speaker"], m["caption"]) for m in events] == [
                ("A", "Elias Vale", "I have a question."), ("B", "Grant Mercer", "I have a test.")]
            record(spool.directory, session.id, root / "bundle", turns=2)
            captions = (root / "bundle" / "show.vtt").read_text()
            self.assertIn("Elias Vale: I have a question.", captions)
            self.assertIn("Grant Mercer: I have a test.", captions)
            self.assertNotIn("Agent A", captions)
