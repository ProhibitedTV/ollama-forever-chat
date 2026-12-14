import json
import unittest
from unittest.mock import MagicMock, patch
import requests

from ollama_api import OllamaError, RetryableOllamaError, stream_chat_response
from recovery import RetryPolicy, generate_with_retry


def response(frames, status=200):
    reply = MagicMock()
    reply.__enter__.return_value = reply
    reply.status_code = status
    reply.iter_lines.return_value = iter(
        json.dumps(frame).encode("utf-8") if isinstance(frame, dict) else frame
        for frame in frames
    )
    return reply


class StreamingTests(unittest.TestCase):
    @patch("ollama_api.requests.post")
    def test_chunks_and_completion(self, post):
        post.return_value = response([
            {"message": {"content": "Hello ", "thinking": "private"}, "done": False},
            b"",
            {"message": {"content": "world"}, "done": True},
        ])
        chunks = []
        self.assertEqual(stream_chat_response("a", [], chunks.append), "Hello world")
        self.assertEqual(chunks, ["Hello ", "world"])
        self.assertTrue(post.call_args.kwargs["stream"])
        self.assertTrue(post.call_args.kwargs["json"]["stream"])
        post.return_value.__exit__.assert_called_once()

    @patch("ollama_api.requests.post")
    def test_truncated_reply_never_completes(self, post):
        post.return_value = response([{"message": {"content": "partial"}}])
        with self.assertRaises(RetryableOllamaError):
            stream_chat_response("a", [])

    @patch("ollama_api.requests.post")
    def test_bad_json_is_permanent(self, post):
        post.return_value = response([b"not json"])
        with self.assertRaises(OllamaError) as error:
            stream_chat_response("a", [])
        self.assertNotIsInstance(error.exception, RetryableOllamaError)

    @patch("ollama_api.requests.post")
    def test_server_error_frame(self, post):
        post.return_value = response([{"error": "model missing"}])
        with self.assertRaises(OllamaError) as error:
            stream_chat_response("a", [])
        self.assertNotIsInstance(error.exception, RetryableOllamaError)

    @patch("ollama_api.requests.post")
    def test_temporary_http_failure(self, post):
        post.return_value = response([], status=503)
        with self.assertRaises(RetryableOllamaError):
            stream_chat_response("a", [])

    @patch("ollama_api.requests.post", side_effect=requests.ConnectionError)
    def test_disconnected_server(self, post):
        with self.assertRaises(RetryableOllamaError):
            stream_chat_response("a", [])

    @patch("ollama_api.requests.post")
    def test_empty_completion_rejected(self, post):
        post.return_value = response([{"done": True}])
        with self.assertRaises(OllamaError):
            stream_chat_response("a", [])

    @patch("ollama_api.requests.post")
    def test_response_size_bounded(self, post):
        post.return_value = response([{"message": {"content": "x"*65537}, "done": True}])
        with self.assertRaises(OllamaError):
            stream_chat_response("a", [])

    @patch("ollama_api.requests.post")
    def test_callback_failure_closes_stream(self, post):
        post.return_value = response([{"message": {"content": "x"}}])
        def fail(chunk):
            raise OSError("output closed")
        with self.assertRaises(OSError):
            stream_chat_response("a", [], fail)
        post.return_value.__exit__.assert_called_once()


class RetryTests(unittest.TestCase):
    def test_recovery_with_exponential_backoff(self):
        delays, attempts = [], []
        def generate(*args):
            attempts.append(1)
            if len(attempts) < 4:
                raise RetryableOllamaError("offline")
            return "complete"
        self.assertEqual(generate_with_retry(generate, "a", [], wait=delays.append), "complete")
        self.assertEqual(delays, [2, 4, 8])

    def test_exhausted_retries(self):
        delays = []
        def fail(*args):
            raise RetryableOllamaError("offline")
        with self.assertRaises(RetryableOllamaError):
            generate_with_retry(fail, "a", [], RetryPolicy(2, 2, 3), wait=delays.append)
        self.assertEqual(delays, [2, 3])

    def test_no_retry_on_permanent_failure(self):
        def fail(*args):
            raise OllamaError("bad model")
        with self.assertRaises(OllamaError):
            generate_with_retry(fail, "a", [], wait=lambda _: self.fail("retried"))

    def test_interrupt_propagates(self):
        def fail(*args):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            generate_with_retry(fail, "a", [], wait=lambda _: self.fail("retried"))

    def test_zero_retries(self):
        def fail(*args):
            raise RetryableOllamaError("offline")
        with self.assertRaises(RetryableOllamaError):
            generate_with_retry(fail, "a", [], RetryPolicy(0), wait=lambda _: self.fail("retried"))


if __name__ == "__main__":
    unittest.main()
