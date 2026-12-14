import tempfile
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import patch

from durable_chat import run_session, structured_messages
from session_store import SessionStore, SessionConflict
from ollama_api import chat_response, OllamaError


class DurableSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "sessions.sqlite3"
        self.store = SessionStore(self.path)
        self.session = self.store.create("same", "same", "topic")

    def test_resume_with_same_model_preserves_speaker(self):
        calls = []
        def generate(model, messages):
            calls.append(messages)
            return f"reply {len(calls)}"
        run_session(self.store, self.session.id, generate, lambda _: None, max_turns=1)
        reopened = SessionStore(self.path)
        run_session(reopened, self.session.id, generate, lambda _: None, max_turns=2)
        session, turns = reopened.snapshot(self.session.id)
        self.assertEqual(session.next_turn, 3)
        self.assertEqual([t.slot for t in turns], [0, 1, 0])
        self.assertEqual(calls[1][-1], {"role": "user", "content": "Agent A: reply 1"})
        self.assertEqual(calls[2][-2], {"role": "assistant", "content": "reply 1"})

    def test_generation_failure_does_not_advance(self):
        def fail(*args):
            raise RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            run_session(self.store, self.session.id, fail, lambda _: None)
        self.assertEqual(self.store.snapshot(self.session.id)[0].next_turn, 0)

    def test_cancel_does_not_commit_late_reply(self):
        stop = Event()
        def generate(*args):
            stop.set()
            return "late"
        run_session(self.store, self.session.id, generate, lambda _: None, stop=stop)
        self.assertEqual(self.store.snapshot(self.session.id)[1], [])

    def test_output_failure_keeps_checkpoint(self):
        def fail(*args):
            raise OSError("broken pipe")
        with self.assertRaises(OSError):
            run_session(self.store, self.session.id, lambda *_: "reply", fail)
        self.assertEqual(self.store.snapshot(self.session.id)[0].next_turn, 1)

    def test_stale_writer_rejected(self):
        other = SessionStore(self.path)
        self.store.append(self.session.id, 0, "first")
        with self.assertRaises(SessionConflict):
            other.append(self.session.id, 0, "duplicate")
        self.assertEqual(other.snapshot(self.session.id)[1][0].text, "first")

    def test_empty_reply_not_committed(self):
        with self.assertRaises(ValueError):
            self.store.append(self.session.id, 0, " ")
        self.assertEqual(self.store.snapshot(self.session.id)[0].next_turn, 0)

    def test_context_and_history_bounded(self):
        for n in range(15):
            self.store.append(self.session.id, n, "x" * 100)
        session, turns = self.store.snapshot(self.session.id)
        self.assertEqual(len(turns), 10)
        messages = structured_messages(session, turns, max_chars=200)
        self.assertLessEqual(sum(len(m["content"]) for m in messages[1:]), 207)

    def test_unknown_session(self):
        with self.assertRaises(KeyError):
            self.store.snapshot("missing")

    def test_zero_turns(self):
        self.assertEqual(run_session(self.store, self.session.id, lambda *_: self.fail(),
                                     lambda _: None, max_turns=0), 0)


class ChatApiTests(unittest.TestCase):
    @patch("ollama_api.requests.request")
    def test_chat_roles_forwarded(self, request):
        request.return_value.json.return_value = {"message": {"content": " reply "}}
        messages = [{"role": "user", "content": "topic"}]
        self.assertEqual(chat_response("a", messages), "reply")
        self.assertTrue(request.call_args.args[1].endswith("/api/chat"))
        self.assertEqual(request.call_args.kwargs["json"]["messages"], messages)
        self.assertFalse(request.call_args.kwargs["json"]["stream"])

    @patch("ollama_api.requests.request")
    def test_invalid_chat_response(self, request):
        request.return_value.json.return_value = {"message": {"content": ""}}
        with self.assertRaises(OllamaError):
            chat_response("a", [])


if __name__ == "__main__":
    unittest.main()
