import json
from pathlib import Path
import tempfile
import unittest

from ollama_api import OllamaError, RetryableOllamaError
from recovery import RetryPolicy
from service import Health, serve, EX_TEMPFAIL
from session_store import SessionStore


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.store = SessionStore(self.path / "sessions.db")
        self.session = self.store.create("a", "b", "private topic")
        self.health = Health(self.path / "health.json", self.session.id)
        self.output = []

    def status(self):
        return json.loads(self.health.path.read_text(encoding="utf-8"))

    def test_resume_and_health_without_topic_or_reply(self):
        self.store.append(self.session.id, 0, "earlier")
        def generate(model, messages):
            self.assertEqual(model, "b")
            self.assertEqual(self.status()["state"], "generating")
            self.assertEqual(self.status()["next_turn"], 1)
            return "private reply"
        code = serve(self.store, self.session.id, self.health, self.output.append,
                     generate=generate, max_turns=1)
        self.assertEqual(code, 0)
        self.assertEqual(self.output[0].number, 1)
        self.assertEqual(self.status()["next_turn"], 2)
        self.assertEqual(self.status()["state"], "stopped")
        self.assertNotIn("private", self.health.path.read_text())

    def test_retry_and_recover(self):
        calls = []
        def generate(*args):
            calls.append(1)
            if len(calls) == 1:
                raise RetryableOllamaError("offline")
            return "recovered"
        def wait(delay):
            self.assertEqual(self.status()["state"], "retrying")
            self.assertEqual(self.status()["retry_number"], 1)
            self.assertEqual(delay, 2)
        code = serve(self.store, self.session.id, self.health, self.output.append,
                     generate=generate, wait=wait, max_turns=1)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.output), 1)

    def test_retry_exhaustion_preserves_cursor(self):
        def generate(*args):
            raise RetryableOllamaError("offline")
        code = serve(self.store, self.session.id, self.health, self.output.append,
                     generate=generate, policy=RetryPolicy(0))
        self.assertEqual(code, EX_TEMPFAIL)
        self.assertEqual(self.status()["state"], "degraded")
        self.assertEqual(self.status()["next_turn"], 0)
        self.assertEqual(self.output, [])

    def test_permanent_error_not_restarted(self):
        def generate(*args):
            raise OllamaError("private error")
        code = serve(self.store, self.session.id, self.health, self.output.append,
                     generate=generate)
        self.assertEqual(code, 1)
        self.assertEqual(self.status()["reason"], "OllamaError")
        self.assertNotIn("private", self.health.path.read_text())

    def test_interrupt_preserves_cursor(self):
        def generate(*args):
            raise KeyboardInterrupt
        code = serve(self.store, self.session.id, self.health, self.output.append,
                     generate=generate)
        self.assertEqual(code, 0)
        self.assertEqual(self.status()["reason"], "signal")
        self.assertEqual(self.status()["next_turn"], 0)

    def test_output_failure_does_not_replay_committed_turn(self):
        def emit(turn):
            raise OSError("broken pipe")
        code = serve(self.store, self.session.id, self.health, emit,
                     generate=lambda *_: "reply", max_turns=1)
        self.assertEqual(code, 1)
        self.assertEqual(self.status()["next_turn"], 1)
        self.assertEqual(self.store.snapshot(self.session.id)[1][0].text, "reply")

    def test_health_atomic_replacement_leaves_no_temp_file(self):
        self.health.write("starting", 0)
        self.health.write("generating", 0)
        self.assertEqual(self.status()["state"], "generating")
        self.assertEqual(sorted(p.name for p in self.path.iterdir()),
                         ["health.json", "sessions.db"])

    def test_unknown_session_never_created(self):
        with self.assertRaises(KeyError):
            serve(self.store, "missing", self.health, self.output.append)
        self.assertEqual(len(self.store.sessions()), 1)


    def test_admission_gate_precedes_mailbox_and_generation(self):
        from unittest.mock import Mock
        gate=Mock()
        gate.admit.return_value=False
        caller=Mock()
        generate=Mock()
        code=serve(self.store,self.session.id,self.health,self.output.append,
                   generate=generate,caller_reply=caller,playout_gate=gate,max_turns=1)
        self.assertEqual(code,0)
        gate.admit.assert_called_once()
        caller.assert_not_called()
        generate.assert_not_called()
        self.assertEqual(self.store.snapshot(self.session.id)[0].next_turn,0)


if __name__ == "__main__":
    unittest.main()
