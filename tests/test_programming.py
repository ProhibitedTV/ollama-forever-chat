import sqlite3
from contextlib import closing
import tempfile
from pathlib import Path
import unittest
from dataclasses import replace

from programming import Host, Program
from session_store import SessionStore
from durable_chat import structured_messages, run_session


class ProgramTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "sessions.db"
        self.store = SessionStore(self.path)
        self.program = Program((Host("Ada", "Curious engineer"), Host("Max", "Skeptic")),
                               ("First topic", "Second topic"), 2, "debate")

    def test_roundtrip(self):
        self.assertEqual(Program.from_json(self.program.to_json()), self.program)

    def test_duplicate_hosts_rejected(self):
        with self.assertRaises(ValueError):
            Program((Host("Ada", "A"), Host("ada", "B")), ("topic",))

    def test_invalid_config(self):
        for source in ('{}', '{"hosts": [1]}', 'null'):
            with self.subTest(source=source), self.assertRaises(ValueError):
                Program.from_json(source)
        with self.assertRaises(ValueError):
            replace(self.program, turns_per_topic=True)
        with self.assertRaises(ValueError):
            replace(self.program, topics=())

    def test_segment_wraparound(self):
        self.assertEqual(self.program.segment(0), (0, "First topic", 0))
        self.assertEqual(self.program.segment(3), (1, "Second topic", 1))
        self.assertEqual(self.program.segment(4), (2, "First topic", 0))

    def test_persistence_and_rotation_after_restart(self):
        session = self.store.create("same", "same", "fallback", self.program)
        prompts = []
        def generate(model, messages):
            prompts.append(messages)
            return "reply " + str(len(prompts))
        run_session(self.store, session.id, generate, lambda _: None, max_turns=2)
        reopened = SessionStore(self.path)
        run_session(reopened, session.id, generate, lambda _: None, max_turns=1)
        self.assertEqual(reopened.sessions()[0].program, self.program)
        self.assertIn("Curious engineer", prompts[0][0]["content"])
        self.assertIn("Skeptic", prompts[1][0]["content"])
        self.assertIn("Conclude", prompts[1][0]["content"])
        self.assertEqual(prompts[1][-1]["content"], "Ada: reply 1")
        self.assertEqual(prompts[2][1]["content"], "Topic: Second topic")
        self.assertEqual(len(prompts[2]), 2)

    def test_legacy_session_unchanged(self):
        session = self.store.create("a", "b", "original topic")
        self.assertIsNone(self.store.snapshot(session.id)[0].program)
        messages = structured_messages(session, [])
        self.assertEqual(messages[1]["content"], "Topic: original topic")
        self.assertIn("Agent A", messages[0]["content"])

    def test_existing_database_migrates(self):
        old = Path(self.tmp.name) / "old.db"
        with closing(sqlite3.connect(old)) as db, db:
            db.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, model_a TEXT, model_b TEXT, seed TEXT, next_turn INTEGER)")
            db.execute("INSERT INTO sessions VALUES ('old', 'a', 'b', 'topic', 0)")
        store = SessionStore(old)
        self.assertIsNone(store.snapshot("old")[0].program)
        self.assertEqual(store.create("a", "b", "fallback", self.program).program, self.program)

    def test_interview_roles(self):
        session = self.store.create("a", "b", "topic", replace(self.program, format="interview"))
        self.assertIn("Ask focused", structured_messages(session, [])[0]["content"])
        self.assertIn("Answer concretely", structured_messages(replace(session, next_turn=1), [])[0]["content"])


if __name__ == "__main__":
    unittest.main()
