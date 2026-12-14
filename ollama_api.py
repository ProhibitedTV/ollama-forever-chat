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


class RetryableOllamaError(OllamaError):
    """A transient failure before a complete generation was received."""


def stream_chat_response(model, messages, on_chunk=lambda _: None):
    """Consume Ollama NDJSON, requiring an explicit completion marker.

    Chunks are provisional until this function returns successfully.
    Reasoning/thinking fields are deliberately not forwarded.
    """
    import json

    base = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    pieces = []
    size = 0
    try:
        with requests.post(base + "/api/chat", json={
            "model": model, "messages": messages, "stream": True,
            "options": {"num_predict": 512},
        }, stream=True, timeout=(5, 120)) as response:
            if response.status_code in (408, 429, 500, 502, 503, 504):
                raise RetryableOllamaError(f"Ollama temporarily unavailable (HTTP {response.status_code})")
            response.raise_for_status()
            for raw in response.iter_lines(chunk_size=512):
                if not raw:
                    continue
                try:
                    data = json.loads(raw)
                except (ValueError, UnicodeError) as exc:
                    raise OllamaError("Malformed Ollama stream frame") from exc
                if not isinstance(data, dict):
                    raise OllamaError("Invalid Ollama stream frame")
                if data.get("error"):
                    raise OllamaError("Ollama reported a generation error")
                message = data.get("message", {})
                if not isinstance(message, dict):
                    raise OllamaError("Invalid Ollama stream message")
                chunk = message.get("content", "")
                if not isinstance(chunk, str):
                    raise OllamaError("Invalid Ollama content chunk")
                if chunk:
                    size += len(chunk)
                    if size > 65536:
                        raise OllamaError("Stream response exceeds 65536 characters")
                    pieces.append(chunk)
                    on_chunk(chunk)
                if data.get("done") is True:
                    result = "".join(pieces).strip()
                    if not result:
                        raise OllamaError("Ollama returned an empty reply")
                    return result
    except requests.HTTPError as exc:
        raise OllamaError(f"Ollama HTTP request rejected ({exc.response.status_code if exc.response is not None else 'unknown'})") from exc
    except (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError) as exc:
        raise RetryableOllamaError(f"Ollama stream interrupted: {type(exc).__name__}") from exc
    except requests.RequestException as exc:
        raise OllamaError(f"Ollama stream failed: {type(exc).__name__}") from exc
    raise RetryableOllamaError("Ollama stream ended before completion")
