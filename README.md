# Ollama Talk Radio

An AM-style talk station built around two local AI hosts. It started as **Ollama Forever Chat**, a desktop experiment where two Ollama agents take turns talking. That mode still works, and no cloud account is required.

**What works today:** the headless runner saves completed turns and can resume after a restart. The optional Qwen3-TTS worker gives the hosts distinct voices and queues finished clips. The offline recorder assembles those clips into a WAV with timed captions. It does not broadcast or play live audio.

**Station direction:** let the text producer stay ahead of speech synthesis, then start playback only after a buffer of finished audio is ready. Measure that buffer in seconds of audio, not number of turns. A future on-air player can use a local station ID or music bed if the ready queue runs low. The next reliability test is a pacing and underrun rehearsal, not a public stream.

## Consolidated station rehearsal

For the integrated Night Signal candidate, use the single local configuration and supervisor entry point described in [Consolidated local station](docs/night-signal-local.md). The instructions below also document the older desktop and diagnostic tools; do not start multiple audio sinks for the same session. The current entry point is deliberately bounded and off-air.

## Setup

Install [Ollama](https://ollama.com/), Python 3.11 or newer with Tk, and at least one local model. On Debian/Ubuntu, Tk and optional speech may require `python3-tk` and `espeak-ng` (plus its shared libraries).

```sh
git clone https://github.com/ProhibitedTV/ollama-talk-radio.git
cd ollama-talk-radio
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

For unattended operation, use a supervisor that resumes the existing session ID rather than creating a new session after every restart. An example systemd user service and health telemetry are described below.


## Fixed-session service runner

Create a session once with `headless.py new --model-a MODEL_A --model-b MODEL_B --topic TOPIC --turns 0`. Save the returned session ID, then run a short rehearsal:

```sh
python service.py --db ~/.ollama-forever-chat/sessions.sqlite3 --session SESSION_ID --health ~/.ollama-forever-chat/health.json --turns 4
```

Omit `--turns` for ongoing operation. Use a unique health path per session and only one service process for each session. JSONL stdout contains committed turns; the health JSON contains no topic, transcript, or raw exception text. It records the PID, UTC update time, state and durable next-turn cursor. Updates are atomic and occur at generation/retry/commit/exit boundaries, not on a periodic heartbeat. A stale timestamp during inference is not by itself proof of a hung process. A stale snapshot after a crash is possible; check process liveness and the SQLite cursor.

Exit codes: 0 for a clean stop or finite completion, 75 for exhausted transient retries, and 1 for permanent errors or database/output failures. SIGINT and SIGTERM request a clean stop via Python's interrupt handling; a supervisor may terminate a nonresponsive process after its configured timeout. A committed reply is never regenerated, but output lost after commit is not automatically replayed.

### Linux systemd example

Review `deploy/ollama-forever-chat.service`, replace the session ID and adjust paths to match your installation. The example assumes a local Ollama server and a user-owned checkout at ~/ollama-forever-chat. Install the edited file in ~/.config/systemd/user/ and run:

```sh
systemctl --user daemon-reload
systemctl --user enable --now ollama-forever-chat.service
systemctl --user status ollama-forever-chat.service
journalctl --user -u ollama-forever-chat.service -f
```

The unit restarts on transient exhaustion or unexpected process failure, except exit 1, with a 30-second delay and bounded start frequency. It resumes the fixed ID, not a new conversation. User service startup before login requires separately configuring systemd lingering if desired. The journal contains conversation text: restrict access and configure retention. Stop with `systemctl --user stop ollama-forever-chat.service`. Windows users can use an external process supervisor with equivalent exit-code policy; no Windows service installer is supplied.

Native acceptance remains required: run a finite rehearsal, interrupt during generation, disconnect Ollama and restore it, kill and restart the service, verify speaker parity/cursor and no duplicate committed turn, and inspect service restart behavior. No live broadcast is started.


## Host personalities and scheduled topics

*The Night Signal* preset pairs **Elias Vale**, an unhurried, curious host,
with **Grant Mercer**, a skeptical radio technician. Its sample topic is
explicitly fictional. Use `--program examples/night-signal.json` to start a
new session. For Qwen CustomVoice, pair Elias with Ryan and Grant with Aiden.

New named-host clips carry a display speaker in their manifest and WebVTT
captions. Stable A/B IDs still drive ordering and caching. Legacy clips
without a display name retain their existing labels.

Create a show with a JSON configuration, for example `examples/technology-roundtable.json`:

```sh
python headless.py new --model-a MODEL_A --model-b MODEL_B --topic "Fallback topic" --program examples/technology-roundtable.json --turns 8
```

The configuration contains two distinct host names and persona descriptions, a playlist of 1–100 topics, a segment length of 2–1000 committed turns, and one format: discussion, debate or interview (host A interviews host B). The configuration is validated and saved atomically with the new session. Resume and service mode automatically use the saved configuration; editing the source JSON does not mutate existing sessions. Legacy sessions remain unchanged. The required topic argument is retained for compatibility; when a program is present its playlist overrides the seed.

Segments advance by committed turn count and wrap around the playlist, not by clock time. At a boundary the prompt drops prior segment history; each new segment receives an opening cue and each last turn a closing cue. The transcript remains durable. This reduces context bleed but does not guarantee that models obey personas, avoid repetition, or produce accurate factual claims. There is no external research or broadcast safety filter yet. Host names affect prompts; committed JSONL continues to use stable A/B IDs for compatibility. Program settings are stored in plaintext alongside the transcript.


## Local audio production (experimental)

The audio worker reads only committed turns, in order, and produces individual PCM WAV files. No playback or broadcast is launched. Existing complete WAVs are validated and reused on replay. Failed synthesis stays in a staging directory and is not published. Output profiles isolate different backend/model/device/language/voice combinations; use immutable local model paths or revisions to prevent model changes within one profile. The output volume must support same-filesystem hard links (e.g. NTFS or ext4). A hard-killed worker may leave an orphaned hidden staging directory; remove it only after the worker has stopped.

Install Qwen3-TTS in a suitable separate Python environment following the [upstream instructions](https://github.com/QwenLM/Qwen3-TTS). Install this project's base dependencies there as well. The optional adapter uses the upstream CustomVoice API, a cached or local model, SDPA attention, and one lazy-loaded model per process. It does not download weights during rendering or silently fall back from CUDA.

```sh
python render_audio.py --db /path/to/sessions.sqlite3 --session SESSION_ID --output ./audio --model /path/to/CustomVoice --voice-a Ryan --voice-b Aiden --limit 4
```

Use speaker names supported by the selected model; the two voices must be distinct. CPU mode is explicit with `--device cpu`. Use `--start N` to continue from a cursor, or rerun from zero to validate and reuse existing outputs. Each output JSONL event includes the turn, speaker slot, absolute path, sample rate and duration; the next cursor is printed on stderr. This is a finite batch worker, not real-time playback or a supervised continuous TTS queue yet.

Native validation: render two short turns with distinct voices; inspect pronunciation, audio duration, peak memory, inference speed and GPU contention with Ollama. No native Qwen inference has been validated by CI. The mocked tests use synthetic PCM only. Audio and database contain conversation content; protect their permissions, disk usage and retention. Do not publish unscreened model output.


## Continuous mastered audio queue (local rehearsal)

Run a separate audio worker against the same committed session database:

```sh
python audio_worker.py --db /path/to/sessions.sqlite3 --session SESSION_ID --output ./audio --model /path/to/CustomVoice --voice-a Ryan --voice-b Aiden --turns 4
```

Omit `--turns` to follow newly committed turns indefinitely; `--poll` sets the idle polling interval (default two seconds). The worker resumes its contiguous ready queue on startup, reuses a WAV if interrupted before manifest publication, and fails on missing or inconsistent queue entries. Use one worker per session/profile; the output volume must support hard links. Finite runs process up to the requested number of new clips without waiting for new turns.

This profile expects 24 kHz PCM16 input, downmixes stereo to mono, targets -20 dBFS RMS with a -1 dBFS peak ceiling and at most +12 dB gain, and appends a 250 ms silent transition. Silent, oversized, or unsupported clips fail explicitly. This is not LUFS normalization or a resampling implementation. Mastered output is isolated from earlier raw WAV profiles.

A `*.clip.json` file is the durable readiness marker, published only after its WAV. It contains the caption, agent, turn, filename, sample rate, clip duration, and clip-relative caption start/end (excluding the pause). These are utterance-level timing estimates, not word alignment or a synchronized live player. Console events are diagnostic; consumers should read ready manifests in order and validate the WAV before use. Startup checks ready-prefix consistency and file presence, not the integrity of every historical WAV. Do not delete individual queue entries while the producer is running. The queue and transcript grow indefinitely; retention/backpressure and a playback consumer remain future work.

Native rehearsal must verify actual Qwen output format, sound levels, voice quality, GPU contention, and sustained generation/playback rates before broadcast. No audio device, OBS connection, or public stream is opened by this worker.


## Buffered local recording rehearsal

Use the queue directory printed by `audio_worker.py` (the session/profile subdirectory, not its parent):

```sh
python record_show.py --queue /path/to/queue --session SESSION_ID --output ./rehearsal-001 --turns 8 --prebuffer 2 --timeout 30
```

The finite recorder waits for the initial ready buffer, then reads the next clips in order. A missing manifest waits up to the per-clip timeout; corrupt or inconsistent ready entries fail immediately. It validates actual PCM and metadata before publishing a new recording directory containing `show.wav`, `show.vtt` and `report.json`. The report includes frame counts, duration and waiting statistics. Captions are timed using cumulative sample counts, excluding inter-host pauses, and text is escaped for WebVTT. There is no word-level alignment.

A restart can repeat the same range or start a new recording at the report's next_turn using `--start`; no consumed files are deleted. The recorder is offline assembly, not wall-clock-paced playback: waiting for a new clip does not insert fabricated silence or advance media time. If a clip times out or fails validation, no completed recording directory is published. Use a new destination, a single writer, and an immutable queue. A hard kill may leave a hidden staging directory; remove it only after the process exits. Classic WAV size limits apply.

Listen to the resulting local file and inspect its captions, levels and timing before proceeding toward live output. No OBS, Icecast, audio device or external stream is opened.

## Private local playback dashboard

With the continuous audio worker producing ready manifests, run:

```sh
python dashboard.py --db /path/to/sessions.sqlite3 --queue /path/to/session-profile-queue --session SESSION_ID --health /path/to/health.json
```

Open http://127.0.0.1:8765 on the same machine. Select a starting turn and a ready-audio duration (10 seconds by default; first-ready-clip mode is useful for short finite rehearsals). Playback waits for that duration at startup or after starvation, or starts when the 20-clip status window is full. It displays the currently playing topic and named speaker, falling back to the stored session names for legacy manifests. The producer cursor is separate from the playback cursor. Pause replays the current clip on restart; position is not durable across reloads.

The dashboard is loopback-only, read-only, and unauthenticated. Do not expose it via a tunnel or reverse proxy. WAVs are validated before serving; queue status checks metadata rather than decoding all ready audio. Browser autoplay, audio routing, transition gaps and real-time pacing need native acceptance. No music mixing, gapless output, OBS, or Icecast connection is implemented here.

## Private Tailscale dashboard

The dashboard can be monitored without starting audio playback; it refreshes the committed conversation and service snapshot every three seconds while visible. Playback is a private independent cursor, not a live OBS monitor or proof that an item went on air.

On the machine running the dashboard and Tailscale, use the existing database, TTS queue, session and health paths. Configure `--tailscale-origin https://YOUR-NODE.YOUR-TAILNET.ts.net --tailscale-login YOUR-TAILSCALE-LOGIN` (repeat the login flag for additional explicitly permitted users). The backend remains bound to 127.0.0.1; this mode requires the matching Serve identity header on every asset, status and audio request, including local direct requests. No public or unauthenticated fallback. The host itself must be trusted because a local process could forge headers. Tagged clients without a user identity are refused. Restrict tailnet access policy to your intended users/devices.

On Windows use an Administrator terminal: check `tailscale serve status` and `tailscale funnel status` first. Choose an unused HTTPS port or the unused default root; do not overwrite an existing Serve/Funnel mapping. For the default unused HTTPS port, run `tailscale serve --bg 8765`. If using an alternate unused HTTPS port, e.g. 8443, use `tailscale serve --bg --https=8443 8765` and include `:8443` in the configured origin. Use only Serve, never Funnel, and verify from an allowed phone on Tailscale plus a denied user and a non-tailnet connection. Tailscale may require enabling HTTPS/MagicDNS first. Do not configure another reverse proxy to this backend. Stop the specific mapping with `tailscale serve --https=PORT off` when appropriate. See https://tailscale.com/docs/features/tailscale-serve and https://tailscale.com/docs/reference/tailscale-cli/serve. Native tailnet routing and identity headers must be verified before use; no actual Serve configuration is installed by this repository.
