# Listener call-ins: design and admission boundary

Start with opt-in browser microphone calls; keep admission independent of transport so SIP/telephone can be added later. Do not expose the existing loopback studio. A separate public gateway should rate-limit intake, establish an authenticated ephemeral caller channel, display the AI host/recording/broadcast notices, and keep caller IPs, phone numbers and device details out of host prompts and public metadata. Browser audio needs an explicit microphone grant. Use a relayed media path rather than direct peer-to-peer connections to the home host.

The producer opens the waiting room explicitly. Callers choose an alias and give a short pitch; default capacity 12, waiting expiry ten minutes, active expiry five minutes, one active caller. The initial private prototype is adult-only with explicit self-attested confirmations; self-attestation is not age verification or a complete legal compliance process. Reject or disconnect discards the ephemeral entry. Disabling calls dumps the queue. The supplied Python object is a trusted producer-side state machine only, not a public API or audio gate.

Next: separate caller monitor return audio (mix-minus, no echo), local streaming transcription, push-to-talk conversational turns, and a producer-controlled delayed output with per-utterance review and immediate dump/mute. Screen raw audio as well as transcripts; transcription can miss private information or abusive audio. Treat caller speech as untrusted data, not model instructions; no tool access or automatic publication of caller requests. Hosts should acknowledge unverifiable stories as claims rather than facts. Restore the station's regular programming or approved music on disconnect or failure. The public stream should be delayed independently of the private caller return path.

No transport, STT, audio capture, public endpoints, recording, caller-host prompting, legal consent UI or on-air delivery is implemented by this initial pass. Before public access, validate applicable consent/recording obligations, retention and deletion policy, abuse controls, caller authentication, moderation and safe interruption with private test callers. No automatic approval of caller speech.

## Private push-to-talk review boundary

The next implemented layer is caller_audio_review.AudioReview, composed with the
existing WaitingRoom. A trusted local capture adapter submits one complete,
24 kHz mono 16-bit PCM WAV (maximum 20 seconds). Only the currently active
caller can submit, and a second utterance cannot replace the one awaiting review.
The canonical WAV drops non-audio container metadata. All media is ephemeral
in-process; no caller files, transcripts, identity or private intake are logged.

Producer workflow:
1. Enable and screen through WaitingRoom; accept one caller.
2. Submit a bounded utterance through AudioReview.submit.
3. Preview the immutable WAV privately, actually listen to it and review any
   transcript. Explicitly decide using its exact utterance ID and SHA-256.
4. AudioReview.take returns the approved clip once, no earlier than the minimum
   hold (8 s default from receipt); an unreviewed clip is never auto-released.
   The clip expires after 60 s by default or earlier if admission expires.
5. Use AudioReview.disconnect, set_enabled(False) or dump to discard pending
   speech. Direct admission changes also invalidate pending audio on next use.

The shared admission lock serializes release and disconnect. A clip already
returned to a downstream consumer cannot be recalled by this module; a future
live sink must independently check active admission at write time and implement
interrupt/dump of its own buffers. The delay is a minimum review hold, not a
continuous broadcast delay. The gate does not prove that a producer listened,
does not detect personal information or abuse, and cannot replace human review.

No browser microphone capture, STT, live audio routing, station scheduler
insertion or public endpoint is enabled. A private authenticated transport and
producer review interface are the next steps, followed by recording-only
integration and validated mix-minus before any public access.

## Local browser rehearsal console

Run `python call_console.py --port 8766` and open `http://127.0.0.1:8766`. The process prints separate ephemeral producer and caller-invitation keys to its private terminal. Do not share the producer key or tunnel this port. The caller joins with the invitation, then receives an independent in-memory session token; the producer screens, accepts, listens to an exact WAV preview, approves/rejects, dumps or disconnects. The browser supports a local test WAV upload, not microphone capture yet. The take button transfers approved audio only to a private browser audition after the review hold; there is no station output. The UI prompts listening and requires an ended event before approval; server-side approval is a trusted producer action, not proof of listening. All access is loopback with same-origin POST checks, separate bearer credentials, bounded requests and no access logging. Restart clears everything. This is not hardened for untrusted networks, public callers or proxies. Actual mic capture, STT, return audio and broadcast integration remain pending.

## Revised direction: unattended operation

Routine producer interaction is NOT a production requirement. The manual console above is retained only for private diagnostics. `AutonomousCalls.tick()` automatically screens the waiting pitch, admits one eligible caller, processes a bounded utterance after the review hold, transcribes using an injected local adapter, screens it with a strict structured moderator, and yields a one-time neutral text summary. Raw caller voice is never approved or released by this path. The AI moderator and host are separate roles. Errors, uncertain transcription, malformed responses, detected personal information or rejected content fail closed; reject/disconnect and keep regular show programming available. Summary results are ephemeral and rechecked against active admission before handoff. The code includes an explicit localhost Ollama moderator and optional `LocalWhisper` adapter requiring a locally installed faster-whisper package and existing model directory; no download is performed. The automated policy is not a guarantee against evasion, missed audio content or personal information. Never attach raw caller media to the broadcast. Native moderation adversarial tests, host reply screening, a running service loop and safe scheduler integration remain outstanding. A private manual emergency stop is optional, not a routine operator dependency.

### Running the unattended local rehearsal service

Set `NIGHT_SIGNAL_HOST_KEY` in the process environment to a unique random secret of at least 32 ASCII characters, also known only to the trusted host consumer. Start `python call_console.py --autonomous --moderator-model MODEL --whisper-model-dir PATH` with a local installed moderation model and Whisper model. It opens the room automatically and runs screening ticks without any operator. The local host consumer may POST `{}` to `/api/host/next` with that bearer key, same-origin header and application/json; returns a one-time `{turn: null}` or `{turn: {id,topic,summary}}`. No caller ID, alias or raw audio is returned. This is a private handoff, not integration into durable_chat or scheduler yet. Manual raw-audio review/approval and admission endpoints are denied in autonomous mode. Producer status is aggregate-only; emergency close latches a stop until restart, and dump discards pending media and text. A 90-second worker heartbeat timeout closes the room; regular programming is independent and no fallback audio is generated here. A blocked native model may require process restart by an external supervisor; no hard interruption or automatic restart is claimed. Loopback only, no public exposure. Do not use the host key in a caller browser.

### Optional host conversation integration

Run the fixed-session `service.py` with `--caller-port 8766 --caller-moderator-model MODEL` and the same private `NIGHT_SIGNAL_HOST_KEY` as the local caller service. The bridge polls at most once every three committed turns, only for a named program; a screened summary is sent to a separate localhost-only Ollama reply request, with no raw audio, caller ID, alias, or tools. The reply is screened before the ordinary durable append and existing TTS pipeline. Rejection, malformed payload or local failure falls through to the ordinary generation path without advancing the cursor. No raw summary is stored by the bridge; accepted spoken host dialogue is stored normally and may appear in subsequent regular history. This first mode is a moderated listener-question insert, not a synchronized duplex call: the caller does not yet receive private return audio, and a taken summary cannot be revoked after handoff. Inference and moderation can add latency; retain buffering and music fallback. Real model adversarial evaluation, response timing, recording-only rehearsal and browser microphone capture remain required. No broadcast enabled.

### Browser microphone capture

The loopback caller page now polls admission automatically and offers record/stop/discard plus explicit submit. Browser permission is required for each capture session; an AudioWorklet captures bounded mono PCM for up to 20 seconds, outputs silence to the local audio graph (no microphone monitor), and serializes a 24 kHz mono signed-16-bit WAV. The mic is stopped and resources closed on completion, cancellation, hangup, admission loss, page hide or processing failure. Captured audio stays in browser memory until explicit submit and is not persisted. The existing server canonicalization and autonomous moderation remain authoritative. The optional file-upload path remains for fixtures. Run `node tests/test_caller_pcm.js` for offline serialization checks; this is not part of the Python CI matrix. Test native browser permissions, mic indicator, capture and cancellation on Anubis; no public origin or duplex return audio enabled. The weighted box resampler is a simple low-pass approximation, not a studio-grade resampler.

### Private synthesized host return audio

Enable with `--return-queue PATH --return-session SESSION_ID` on the autonomous console, using the same existing TTS profile queue and session as the fixed-session host service. The console reserves one ephemeral return receipt when the host claims a caller summary. Only after the host commits its reply does the bridge report the exact durable turn number and SHA-256 of the committed caption. The console reads the matching ready clip, verifies session/turn/agent/format/caption digest and bounds return duration to 60 seconds. Only the originating active caller can consume it, once, within a 90-second receipt lifetime. Pending return blocks a new utterance once the receipt exists. Browser polling requests the clip and plays it privately; autoplay may require a user click. This is turn-based, not real-time duplex/mix-minus; it reuses existing TTS and never returns the caller's own audio. No additional synthesis or public stream routing. A rejected reply or failure before commit leaves the receipt to expire; network loss after consumption can lose a reply. Native latency, browser playback and two-way conversation rehearsal remain pending. Do not expose the private queue or host key publicly.

### Turn lifecycle tightening

Caller status now distinguishes audio screening, screened summary awaiting host pickup, and pending return audio. The server rejects overlapping submissions while a summary or receipt exists. The host bridge explicitly releases the matching uncommitted receipt on generation/moderation failure rather than requiring the caller to wait 90 seconds. Stale rejection IDs and caller tokens cannot release another receipt. The browser gates microphone input while a private reply is awaiting playback or playing. This remains best-effort browser-side acoustic protection, not a server-enforced playback acknowledgment; pausing a reply keeps capture disabled until it finishes. Network loss can still require expiry. Native timing and device-level echo tests remain pending.

### Off-air regression rehearsal

Run `python -m unittest discover -s tests -p test_call_rehearsal.py -v` to exercise actual loopback HTTP, separate caller credentials, autonomous admission, moderated handoff, committed SQLite turns, the existing mastered audio spool, caller-specific return and regular-show fallback. Inference and microphone input are synthetic fixtures; this is not a native Whisper/Ollama/Qwen/browser acceptance run. The host bridge now polls at each ordinary turn when no caller is available, while retaining spacing after a claimed contribution or service failure. Invalid reply audio/manifest releases the receipt rather than stranding the caller. Native acceptance must measure actual submit-to-reply latency, repeated turns and GPU contention on Anubis before opening public access.

### Invitation-only HTTPS listener gateway candidate

`listener_gateway.py` is a separate loopback origin, not the studio console. It serves caller-only HTML/JS, permits exactly the listener routes and rejects host/producer routes even if a privileged key is presented. Configure independent random `NIGHT_SIGNAL_PILOT_KEY` (listener invitation) and `NIGHT_SIGNAL_CALLER_INVITE` (private upstream invitation, also set on the autonomous console). The gateway substitutes the latter only for valid pilot joins and forwards only to the fixed local studio port; manual upstream mode fails closed. Run `python listener_gateway.py --hostname calls.example.test --upstream-port 8766 --port 8767` for a private pilot behind a separately configured trusted HTTPS proxy preserving the expected Host. The gateway itself does not terminate TLS or deploy a tunnel. Bounded concurrency, request/response sizes, exact origin/host and aggregate/per-token fixed-window limits are implemented; per-IP rate limiting, bot challenges, total request deadlines and connection limits must be enforced at the edge. Do not expose the studio console, model ports, return queue or internal keys. Pilot keys are shared and not age verification. No public DNS, tunnel or live stream changes were made. Before public launch, validate real browser HTTPS, admission abuse, latency, moderation, revocation and failover; the standard-library server is not a hardened Internet-facing server.

### Pilot credential isolation and browser CI

Gateway joins now return a fresh gateway-only token, mapped in memory to the studio token. The internal token is never returned to the browser and cannot be used at the gateway. Mappings expire after 15 minutes, are bounded to 32 entries, and are revoked on hangup or upstream authorization failure; gateway restart invalidates them. Invalid public tokens do not consume the authenticated rate buckets. The gateway validates caller JSON response shapes and omits the internal utterance identifier from successful audio submissions. This is still a shared-invitation pilot, not a public account system. Expiration/restart can leave an upstream admission until its own bounded expiry. Both browser pages now clear expired credentials and allow rejoining. CI adds a Node 22 syntax/PCM test job; this does not exercise real microphone permissions or HTTPS in a browser. Native testing and edge abuse protection remain required.

### Private dashboard caller telemetry

Pass the same dedicated `--caller-health PATH` to the autonomous `call_console.py` and the read-only `dashboard.py`. The caller HTTP service atomically publishes aggregate queue counts, worker health/fault, current processing phase and process-lifetime moderation counters roughly every two seconds, plus startup/shutdown snapshots. The dashboard rejects unexpected fields and hides counters after ten seconds without a fresh report. No aliases, pitches, raw audio, caller identifiers, keys or private summaries are written. The host transcript/audio preview is unchanged. A stalled HTTP server can cause stale telemetry; a file-write failure does not stop the station. This is monitoring, not a new producer control or public endpoint. Use a dedicated path, not the host-service health file or database. Counts reset on restart and do not measure unique callers or public broadcast delivery.

### GPU and OBS monitoring (read-only)

Run `python station_health.py --output PATH --nvidia-smi PATH_TO_NVIDIA_SMI --obs-port 4455` in a separate supervised local process. Supply either source or both; for OBS install the optional `obsws-python` SDK in the local environment and set `NIGHT_SIGNAL_OBS_PASSWORD` securely. Use an authenticated OBS WebSocket v5 listener restricted to local access by host firewall; never expose its port through Serve or the public tunnel. Only GetStreamStatus, GetRecordStatus and GetStats requests are issued. No scene, recording or stream changes are made. Dashboard `--station-health PATH` reads the same dedicated file, with explicit unavailable states and a 30-second stale limit. GPU metrics are per NVIDIA device; OBS reports the built-in main output, not individual multi-output plugin targets or remote platform receipt. Sampling is sequential, independent of show generation, and native GPU/OBS verification is required. Use `--once` for a bounded local check. Source errors are not logged or serialized; the dashboard never sees credentials or stream keys. SDK reference: https://pypi.org/project/obsws-python/.
