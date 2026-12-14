import unittest
from unittest.mock import Mock, patch
import requests
import ollama_api


class ApiTests(unittest.TestCase):
    @patch("ollama_api.requests.request")
    def test_models_and_configurable_host(self, request):
        request.return_value.json.return_value = {"models": [{"model": "a"}, {"name": "b"}]}
        with patch.dict("os.environ", {"OLLAMA_HOST": "http://example.test:11434/"}):
            self.assertEqual(ollama_api.list_models(), ["a", "b"])
        request.assert_called_once_with("GET", "http://example.test:11434/api/tags", timeout=(5, 120))

    @patch("ollama_api.requests.request")
    def test_empty_models(self, request):
        request.return_value.json.return_value = {"models": []}
        self.assertEqual(ollama_api.list_models(), [])

    @patch("ollama_api.requests.request")
    def test_malformed_models(self, request):
        request.return_value.json.return_value = {"models": [{}]}
        with self.assertRaises(ollama_api.OllamaError):
            ollama_api.list_models()

    @patch("ollama_api.requests.request", side_effect=requests.Timeout)
    def test_timeout_reported(self, request):
        with self.assertRaisesRegex(ollama_api.OllamaError, "Timeout"):
            ollama_api.generate_response("a", "private topic")

    @patch("ollama_api.requests.request")
    def test_generation(self, request):
        request.return_value.json.return_value = {"response": " reply "}
        self.assertEqual(ollama_api.generate_response("a", "topic"), "reply")
        self.assertEqual(request.call_args.kwargs["json"], {"model": "a", "prompt": "topic", "stream": False})

    @patch("ollama_api.requests.request")
    def test_malformed_generation(self, request):
        request.return_value.json.return_value = {"error": "bad response"}
        with self.assertRaises(ollama_api.OllamaError):
            ollama_api.generate_response("a", "topic")


if __name__ == "__main__":
    unittest.main()
