"""Small, bounded Ollama HTTP client. No prompts are logged."""
import os
import requests


class OllamaError(RuntimeError):
    """Ollama could not complete a request."""


def _request(method, path, **kwargs):
    base = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    try:
        response = requests.request(method, base + path, timeout=(5, 120), **kwargs)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        raise OllamaError(f"Ollama {path} request failed: {type(exc).__name__}") from exc


def list_models():
    data = _request("GET", "/api/tags")
    try:
        models = data["models"]
        if not isinstance(models, list):
            raise TypeError("models is not a list")
        names = [item.get("model") or item.get("name") for item in models]
        if not all(isinstance(name, str) and name.strip() for name in names):
            raise ValueError("invalid model name")
        return names
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise OllamaError("Invalid model list from Ollama") from exc


def generate_response(model, prompt):
    data = _request("POST", "/api/generate", json={
        "model": model, "prompt": prompt, "stream": False,
    })
    if not isinstance(data, dict) or not isinstance(data.get("response"), str):
        raise OllamaError("Invalid generation response from Ollama")
    if not data["response"].strip():
        raise OllamaError("Ollama returned an empty response")
    return data["response"].strip()


def chat_response(model, messages):
    """Request a structured, non-streaming chat turn."""
    data = _request("POST", "/api/chat", json={
        "model": model, "messages": messages, "stream": False,
        "options": {"num_predict": 512},
    })
    message = data.get("message") if isinstance(data, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise OllamaError("Invalid or empty chat response from Ollama")
    return content.strip()
