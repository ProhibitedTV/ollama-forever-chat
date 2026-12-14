# Ollama Forever Chat

A local desktop application where two Ollama agents alternate replies indefinitely, with optional spoken output. Both agents may use the same model. No cloud account is required.

## Setup

Install [Ollama](https://ollama.com/), Python 3.11 or newer with Tk, and at least one local model. On Debian/Ubuntu, Tk and optional speech may require `python3-tk` and `espeak-ng` (plus its shared libraries).

```sh
git clone https://github.com/ProhibitedTV/ollama-forever-chat.git
cd ollama-forever-chat
python -m venv .venv
```

Activate the environment (`.venv\Scripts\activate` on Windows or `source .venv/bin/activate` on Linux/macOS), then:

```sh
python -m pip install -r requirements.txt
python main.py
```

Ensure Ollama is running. Use `ollama pull <model>` to install a model if necessary. Choose two models, enter a topic, and press Start. Refresh models after installing additional models.

The default endpoint is `http://localhost:11434`. Set `OLLAMA_HOST` to an alternative full HTTP(S) base URL if needed. Only send conversations to a server you trust.

## Reliability behavior

- One conversation worker at a time; the GUI stays responsive while Ollama or speech is busy.
- Stop is cooperative: the in-flight HTTP request or speech utterance must return before another conversation can start. Connection timeout is five seconds; HTTP read inactivity timeout is 120 seconds, not a hard total deadline.
- Replies arriving after cancellation are discarded; speech is optional and failures fall back to silent operation.
- Agent A and Agent B remain distinct even when they share a model. Recent context is capped at ten messages and 12,000 transcript characters.
- A new Start clears the visible transcript; there is no persistence yet. The visible transcript is trimmed after 3,000 lines.
- Full prompts and generated responses are not printed by the HTTP client.

## Development

```sh
python -m unittest discover -s tests -v
```

The headless tests use fake model responses and mocked HTTP requests. They do not require a real Ollama server, GPU, Tk display, or speech device.

Manual desktop acceptance: start with Ollama offline, start with no installed models, refresh after a model is installed, select the same model twice, run with speech disabled and enabled, press Stop during generation and speech, and restart only after the prior worker exits. Check that closing during generation does not hang the GUI. Native speech and real-model latency must be validated on each target platform.

## Roadmap

Persistent sessions and recovery; streaming and structured chat; agent personas and topic scheduling; natural voice backends; OBS-ready output.

The original README described this project as MIT-licensed. A standalone license file has not yet been added; verify licensing before redistribution.
