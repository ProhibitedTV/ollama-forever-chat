import unittest
from threading import Event
from conversation import Message, build_prompt, run_conversation


class ConversationTests(unittest.TestCase):
    def test_alternates_even_with_identical_models(self):
        received = []
        calls = []
        spoken = []
        def generate(model, prompt):
            calls.append((model, prompt))
            return f"reply {len(calls)}"
        turns = run_conversation(("same", "same"), "Topic", Event(), generate,
                                 received.append, lambda slot, text: spoken.append(slot), 3)
        self.assertEqual(turns, 3)
        self.assertEqual([m.speaker for m in received],
                         ["User", "Agent A (same)", "Agent B (same)", "Agent A (same)"])
        self.assertEqual(spoken, ["A", "B", "A"])
        self.assertEqual(calls[1][1].count("reply 1"), 1)

    def test_stop_during_generation_discards_reply(self):
        stop = Event()
        received = []
        def generate(*args):
            stop.set()
            return "late reply"
        self.assertEqual(run_conversation(("a", "b"), "topic", stop,
                         generate, received.append), 0)
        self.assertEqual(received, [Message("User", "topic")])

    def test_stop_during_speech_prevents_next_generation(self):
        stop = Event()
        calls = []
        def generate(model, prompt):
            calls.append(model)
            return "reply"
        self.assertEqual(run_conversation(("a", "b"), "topic", stop, generate,
                         lambda _: None, lambda *_: stop.set()), 1)
        self.assertEqual(calls, ["a"])

    def test_bounded_context(self):
        history = [Message("old", "discard me")] + [Message("new", "x"*500) for _ in range(12)]
        prompt = build_prompt(history, "A", max_messages=10, max_chars=100)
        self.assertNotIn("discard me", prompt)
        self.assertLess(len(prompt), 400)

    def test_empty_response_fails(self):
        with self.assertRaises(ValueError):
            run_conversation(("a", "b"), "topic", Event(), lambda *_: "  ", lambda _: None)

    def test_error_propagates(self):
        def generate(*args):
            raise RuntimeError("offline")
        with self.assertRaisesRegex(RuntimeError, "offline"):
            run_conversation(("a", "b"), "topic", Event(), generate, lambda _: None)

    def test_empty_seed_rejected(self):
        with self.assertRaises(ValueError):
            run_conversation(("a", "b"), "", Event(), lambda *_: "reply", lambda _: None)

    def test_pre_stopped_worker_does_not_generate(self):
        stop = Event()
        stop.set()
        def unexpected(*args):
            self.fail("generation must not run")
        self.assertEqual(run_conversation(("a", "b"), "topic", stop, unexpected, lambda _: None), 0)


if __name__ == "__main__":
    unittest.main()
