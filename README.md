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


## Durable headless sessions (experimental)

The separate headless runner uses Ollama's structured, streaming `/api/chat` endpoint and SQLite. The existing desktop GUI still uses its in-memory conversation engine.

```sh
python headless.py new --model-a qwen2.5:7b --model-b qwen2.5:7b --topic "How do computers work?" --turns 4
python headless.py list
python headless.py resume SESSION_ID --turns 4
```

Replace model names with installed models and SESSION_ID with the emitted ID. Omit `--turns` for an indefinite session; Ctrl+C stops it. A session's model choices and topic are retained, with the next agent derived from the number of successfully committed replies. The last ten turns are considered for context, bounded by a 12,000-character budget (not an exact token count). All committed turns stay in the database.

By default the database is stored at `~/.ollama-forever-chat/sessions.sqlite3`. To override it, pass `--db /path/to/sessions.sqlite3` before the subcommand. Conversations are stored in plaintext; use a private location and appropriate filesystem permissions. Long-running sessions consume disk space; there is no automatic deletion.

Each reply is committed before it is printed to stdout as JSON Lines, with the session ID and zero-based turn number. Metadata/errors go to stderr. If inference fails or the process exits before a commit, resume regenerates the uncommitted turn. A committed turn is not regenerated even if the process exited before output. Run only one process per session: stale concurrent writers are rejected, but inference may have been duplicated before that check. Automatic service startup, transcript replay, and desktop integration are not implemented yet.


### Streaming and reconnect behavior

Headless new/resume commands consume streamed Ollama NDJSON by default. Only a complete response with a terminal completion frame is checkpointed and printed to stdout. Optional `--preview` displays provisional chunks on stderr; interrupted previews are discarded, and must not be used as committed captions or broadcast audio.

Transient connection failures, incomplete streams and selected temporary HTTP status codes receive up to three retries per turn (2, 4, 8 seconds between attempts). Change the budget with `--retries N`; zero disables retries. Permanent errors and exhausted retries exit nonzero, retaining all previously committed turns. Ctrl+C interrupts the runner, including retry waits. HTTP timeouts are connect/read-inactivity limits, not a hard total wall-clock deadline. Responses exceeding 65,536 characters are rejected.

```sh
python headless.py resume SESSION_ID --preview --retries 5
```

For unattended operation, use a supervisor that resumes the existing session ID rather than creating a new session after every restart. A service definition and health telemetry are future work.
