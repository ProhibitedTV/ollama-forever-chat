# Consolidated local station entry point

Use one integration build, one existing session, one workspace, one persistent player. The desktop GUI, finite offline recorder and browser audio preview remain diagnostic alternatives, not additional concurrent audio sinks.

Copy examples/night-signal-local.json to a private configuration outside Git. Replace paths and device identity; create the dedicated workspace first (prefer a spacious non-system drive). Choose a local listening-approved music catalog. Install dependencies including the optional Qwen backend, FFmpeg and sounddevice in the same Python environment. The session must already exist. No secrets in configuration files.

**Plan without starting services:**

    python station_local.py --config PATH

This checks the existing session read-only, approved cue hashes, model/FFmpeg paths, initial workspace free space, optional mailbox credentials, and derives the exact TTS profile queue used by dashboard and playout. It does not load inference models or query audio hardware. The printed plan contains local paths, not credentials. Keep it private.

**Bounded off-air run:** verify OBS public outputs are disabled and that no competing station processes or audio sink are running.

    python station_local.py --config PATH --run --confirm-off-air

The launcher verifies the exact private audio device before spawning the existing supervisor. It starts hosts, TTS, local dashboard, local presentation server and persistent playout, plus the optional local mailbox. When finite playout stops or exhausts recovery, the supervisor stops its children. The default run is one hour. It does not start OBS recording, stream or configure external endpoints. The supervisor protects against duplicate processes; ambiguous same-boot crashes require verifying orphaned children. Runtime disk monitoring and optional event-audio retention are described below. Keep disposable rehearsals separate from an existing production journal.

Dashboard: http://127.0.0.1:8765/ (preview audio should remain stopped during persistent device playout).
Overlay: http://127.0.0.1:8768/ (OBS browser source, not audio).
Optional mailbox: add a mailbox object with moderator_model, whisper_model_dir (absolute local directory), and optional whisper_device cpu or cuda. Set distinct NIGHT_SIGNAL_HOST_KEY and NIGHT_SIGNAL_CALLER_INVITE environment credentials before launch. It remains local on port 8769, and sends screened paraphrases only. No public gateway configured.

This is a unified bounded rehearsal entry point, not yet a production daemon. For exact PCM evidence use the documented standalone persistent player with --reference and a separate test journal. Native validation remains required on the consolidated build: full decode, producer restart, device/watchdog recovery, private stream-output reconnect, and extended soak. The previous hour-long pass was on an earlier pinned build.

Preflight also checks free space on the database volume, rejects redirected workspace paths, validates explicit CPU/CUDA TTS selection, and refuses source database, model, catalog, executable, music or Whisper paths overlapping the writable audio/state/playout trees. Existing files occupying runtime directory names are rejected. These are startup checks, not ongoing quota enforcement. Keep models and source data in sibling directories, never inside the station-owned trees.

### Runtime storage guard

The integrated supervisor checks the workspace and database volume before starting children and on each one-second supervision iteration. Falling below the configured minimum_free_gib, or inability to measure free space, ends the rehearsal with nonzero status and stops supervised children. This is a protective shutdown, not uninterrupted fallback. Other processes and in-flight writes may still consume space between checks. No automatic filesystem-wide cleanup is performed.

Optionally set keep_event_audio to an integer 1–10000 (e.g. 32) to retain recent completed playout event WAVs while retiring older ones. The persistent sink verifies the completed journal row, pinned output directory, event metadata and PCM checksum before unlinking only audio.wav. Metadata and journal rows remain; pending events, source TTS clips, music and other files are never deleted. Restart catches up on old acknowledged bundles. Invalid or unexpected bundle contents fail preparation closed, rather than deleting unknown files. Omit the option for full evidence rehearsals; retention cannot be combined with exact reference capture, and retired bundles cannot be reassembled offline. The TTS source queue and conversation database still grow and require a separate retention/backpressure design. No existing local files were touched by this repository change.

### Bounded generation backlog

The unified launcher now supplies the same journal and TTS queue to the host generation gate. max_ahead_turns defaults to 12 (allowed 4–100). Before claiming a mailbox message or beginning a new host turn, it waits whenever committed conversation turns minus acknowledged playout turns reaches the limit. A missing or temporarily locked journal pauses generation; a mismatched session/queue or regressed cursor fails closed. Host status reports buffered or waiting_for_playout while paused. This limits unplayed turn count (not exact minutes or total historical disk use) for one integrated host process. TTS still processes committed turns and never deletes source clips. The reserve continues during generation pauses. Existing diagnostic service invocations without the gate remain unchanged. Native recovery/soak testing is still required.

### Terminal rehearsal outcome

The supervisor writes an explicit terminal reason and exit code to its existing health snapshot after confirming its children have stopped. The dashboard displays that last-run result, even when its timestamp becomes old. A player restarted by its watchdog cannot count as a clean continuity pass; a producer restart may still pass if it recovered and is running when playout finishes. Any configured companion service not running at that point makes the rehearsal nonpassing. Disk guard and supervisor errors return nonzero, and manual interruption returns 130. An abruptly killed supervisor may have only a stale running snapshot, not a terminal result. This is process-level evidence only, not an OBS recording acceptance report.

### Conservative reboot recovery

The supervisor now holds an OS-released SQLite guard alongside its existing durable lease. A clean shutdown removes the lease only after child termination and terminal status publication. A crash retains the lease. On Linux a changed kernel boot UUID on the same machine ID allows automatic lease reclamation; on Windows a matching MachineGuid and kernel uptime at least one second lower than the old lease can establish a reboot. If Windows has been up longer than the previous recorded uptime, or the boot marker is unavailable, legacy, malformed, or from another machine, recovery remains blocked. Never use this mechanism on a shared or migrated workspace or restored VM snapshot. It does not kill old children, install startup tasks, start OBS, or prove Windows reboot recovery natively. A subsequent explicit off-air launch can reuse its existing journal; same-boot or ambiguous crashes still require an operator to verify all prior children exited before removing the durable lease. The guard file itself should be retained.

### Existing-workspace compatibility

The read-only plan validates any existing playout journal against the exact session, queue/profile, cue order, cue checksums and scheduling configuration that the persistent player will use. It also validates the checkpoint, completed sequence range, pinned output directory and pending speech manifest, and reports the resume cursor and pending event. Changed profiles/catalogs require a separate workspace; existing output without its journal is rejected. No journal is initialized or advanced by planning. This does not decode historical audio or guarantee that another process will not modify files between preflight and startup. The existing sink lock and journal runtime checks remain authoritative.

### Research programming

The integrated launcher enables durable source-backed research by default for sessions with a program. Eight evergreen briefs cover archival UFO records, natural explanations, folklore, radio astronomy and astrobiology. At the start of each segment, the host reserves the next unused brief in SQLite; all turns in that segment reuse it, including after a crash. An existing mid-segment resume keeps its old topic. When the queue is empty, the immutable original playlist remains the fallback. Listener mailbox turns retain their priority. Set research=false to disable new research assignments.

For programmed sessions online replenishment is enabled by default, using the first host’s local Ollama model for review. To override the model or cadence set research to {"moderator_model":"YOUR_LOCAL_OLLAMA_MODEL","interval":900}. Set research={"offline_only":true} for the curated offline queue only. The supervisor then starts a separate producer that polls fixed NASA Science/CNEOS HTTPS feeds, accepts relevant dated entries no more than 45 days old, rejects unapproved origins and unsafe XML, and requires a strict local model review before queueing. It caps pending briefs at 24 and adds at most eight per refresh; deduplicates exact canonical URL and normalized title per session. No arbitrary web crawling or network calls from hosts. Stored briefs retain source URL, publisher, date and excerpt. Feed outages or rejection do not block playout. These are source-attributed briefs, not independent multi-source fact checking or a complete on-air safety filter. Native feed reachability, model review quality and actual spoken accuracy need validation. No public stream starts.

### Civilian UFO investigation leads (MUFON)

The producer also polls the fixed public MUFON UFO news category page. It extracts only recent dated article heading links on mufon.com, with conservative subject exclusions and the existing local review gate. It does not download the article body, images, witness narratives, member-only case database, or attachments. A headline-only brief explicitly states that underlying evidence was not reviewed. The curated queue adds two independently summarized public editorial articles: the Falcon 9 spiral identification and the Alaska jellyfish photo-analysis panel announcement. They are not independent verification of MUFON claims. Hosts must attribute the source, avoid private witness identities and explain limitations. MUFON's case database terms restrict redistribution without permission (https://mufon.com/search_database-terms-and-conditions/); never add CMS/member content to the broadcast pipeline. Native HTML extraction and review must be validated; site structure changes or outages may produce no new leads. Existing sessions receive new curated briefs at subsequent segment boundaries, deduplicated by URL/title.

### Mystery-first editorial direction

Prefer two previously unused civilian reported-case segments followed by one other research segment when both categories are available. Do not invent an explanation or a witness statement. The public MUFON lead filter now permits non-graphic claimed encounters/contact, abduction, anomalous objects and underwater mysteries rather than excluding a topic merely because it is extraordinary. The reviewer still rejects harmful instructions, personal details, abuse, graphic detail and unsupported claims presented as fact. Added two public editorial summaries: the apparent communicating green orb and speculative submerged-object discussion. These are attributed reports, not independent confirmation. The scheduler falls back to other available briefs if the preferred category runs out.

### Classic overnight mystery format (editorial research)

The official public Coast to Coast AM archive identifies recurring subjects including themed open lines, time travel, ghost reports and EVP, cryptids, near-death experiences, secret facilities, remote viewing and extraordinary places. Twelve independently written discussion briefs draw on these public episode descriptions, the CIA's public history of STARGATE and the Library of Congress folklore archive. They are original Night Signal material, not audio, transcripts, impersonations or claims that the original guests were right. Source links are stored with each brief. Mystery categories count toward the existing two-to-one scheduling preference. A segment gets a strange opening question, developing conversation, competing possibilities and a memorable closing question; real screened mailbox submissions may interrupt, but the hosts never invent a caller. The expanded preset defaults to eight turns per topic and fourteen fallback prompts for new sessions only; existing sessions preserve their committed program and segment lengths. Archive guides are editorial references rather than independent verification of witness claims. Native listening and latency checks remain required.

### Freshness, diversity and airtime

At each new segment, select an unused brief using the existing mystery-first mix, publication recency and soft penalties for repeating the last three categories or immediate publisher. Selection is pinned before inference and survives restarts. A recent story can move ahead of older archives; same-category and same-publisher repetition are discouraged, not absolutely prohibited. The producer reserves 24 pending slots for newly ingested material in addition to the curated library, adds at most three per source and eight total each refresh, and never requeues exact canonical URLs or normalized titles. Distinct follow-up articles can enter as new briefs; detecting changed facts at the same URL or semantic story duplicates still requires additional editorial work. For substantial cases the hosts are prompted to use 45–90 words per turn when there is new material, while headline-only leads stay brief. This is flexible spoken length, not adaptive segment duration or a new timing engine. No source-backed novelty is guaranteed after feeds fail and the queue empties; the original fallback remains. Native listening and live feed validation are outstanding.

### Continuous paranormal discovery

In addition to MUFON and the existing official feeds, the worker polls public Coast to Coast AM news and Singular Fortean Society news indexes. It extracts bounded same-origin article links, classifies paranormal categories, and uses the existing local review gate. Undated headlines remain undated; older Fortean reports retain the date in their article path. A persistent per-session cursor advances through the publisher's older-page links only after a page is considered, while the current index is always checked. The cursor is restricted to numeric offsets on the approved news path and must advance backward in time. No arbitrary crawling, article-body copying, comments, private reports, images or paid material. Round-robin intake across sources, at most three accepted per batch, eight total and eighteen model reviews per refresh, limits GPU contention. Unseen historical stories can replenish programming even when current news is quiet. These are headline leads, not fully researched case dossiers; native extraction, publisher access terms, review throughput and listening quality must be checked. A depleted or unavailable source still cannot guarantee infinite new verified stories. No public broadcast starts.

### Single-speaker validation

Native rehearsal exposed a model generating both hosts in one turn. Every programmed host response now has a deterministic speaker-format check before checkpoint; one optional own-name prefix is removed, but any subsequent recognized host label, role marker or scripted response is rejected in full. One bounded retry uses the same host, topic and clean history. A second failure leaves the cursor unchanged and returns temporary failure 75 in the supervised host service; reserve audio covers starvation, subject to the existing restart budget. Screened mailbox responses and the database/TTS boundaries also check format. The unified launcher audits existing programmed-session transcript rows read-only, refusing recognizable contaminated historical dialogue rather than silently rewriting it or reusing its audio. Use a new session and separate workspace if the prior native run generated bad turns. This detects explicit labels, not all unlabeled impersonation; actual model listening validation remains required. No existing files, clips or journal rows are modified by this change.

### Hard spoken-turn budget and native throughput acceptance

Anubis reported clean alternating speakers on #33, but 227–280-word turns and a prior 220-second Qwen render timeout. Programmed turns now have a hard 90-word and 1200-character ceiling (including composed mailbox introductions). A short turn is permitted; do not enforce a minimum or pad it. Reject and retry the same host once with a 30–60-word prompt, using only clean history; never silently cut a sentence or change the meaning. A second violation leaves the cursor unchanged and returns temporary failure with reason dialogue_length_rejected. DB, TTS worker, standalone audio page producer and read-only unified launcher enforce the same budget. Legacy unprogrammed sessions are unchanged. Preserve old long-turn sessions and media; start a new session/workspace for acceptance, not an in-place transcript edit. Audio worker diagnostic JSONL now reports word count, whether a WAV was created, render wall time, and elapsed-to-spoken-duration ratio for newly created audio; cache hits have a null ratio. Immutable manifests are unchanged. This is timing telemetry, not an inference watchdog or proof of real-time performance. Keep Twitch, YouTube and Kick disabled. In a private 60-minute run record per-turn word counts, new-render elapsed time, spoken seconds, buffer depth/reserve utilization over time, device underflows and terminal supervisor result; measure warm and cold starts separately. A render-to-speech ratio above 1 over sustained new clips indicates an inability to keep up without reserve or prebuffer. Confirm no overlength committed turns, no missing/doubled programming, no unexplained dead air, no timeout, and assess whether the ready speech buffer remains sustainable. Native acceptance remains outstanding.

### Two-turn GPU timing probe

Run on Anubis with public outputs disabled and an isolated programmed session containing exactly two newly generated, validated turns (one Elias, one Grant). Stop competing TTS workers; keep representative other GPU services if testing contention and record their state separately. Use a nonexisting output directory and the trusted local NVIDIA executable:

```powershell
python tts_probe.py --db PATH --session ID --output NEW_DIRECTORY --model MODEL_DIRECTORY --voice-a Ryan --voice-b Aiden --nvidia-smi NVIDIA_SMI_PATH --deadline 440 --confirm-off-air
```

This starts only a finite audio worker, with no OBS or audio device connection. The first render includes lazy model load; the second uses the warm model. The independent sampler records total-device memory before starting and roughly every second during inference (query latency adds to cadence). It reports sampled peak, not true hardware high-water mark or process-exclusive VRAM; brief spikes may be missed. The deadline covers both turns and can overshoot by a bounded sample/termination delay. On timeout the worker is terminated, partial diagnostic logs and sampled VRAM remain in the dedicated directory. A successful two-turn benchmark is only a throughput diagnostic, not an unattended broadcast pass. No silent extension of the deadline and no cache reuse. Compare new render elapsed seconds with actual spoken seconds; report warm and cold separately, capture GPU baseline and sampled peak, inspect worker stderr for actual CUDA failures, and then run the separate private hour-long buffer rehearsal.


### Kokoro CPU speech for Night Signal

The example station config now selects Kokoro for fresh talk. Existing configs
without a tts_backend key keep their original Qwen backend, device, and queue
identity. This is a per-workspace selection, not a mid-show voice fallback.

Create a separate Python 3.11+ environment and install
`python -m pip install -r requirements-kokoro.txt`. Place the official files
kokoro-v1.0.onnx and voices-v1.0.bin from
https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1
in the local tts_model directory. No files are fetched by the station.
For the full-precision graph, SHA-256 is
beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a and the
voice-bank SHA-256 is
bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d.

Use tts_backend=kokoro, tts_device=cpu, language=en-us and distinct voice
IDs. The example maps Elias to am_michael and Grant to am_fenrir. The same
24 kHz mastered speech and caption queue is used; the model, voice bank,
voice IDs and language determine the new cache identity. For any backend or
voice change use a fresh private workspace so the old playout journal is
not reused. The Qwen example settings are tts_backend=qwen,
tts_device=cuda:0, language=English, voice_a=Ryan and voice_b=Aiden,
with its existing model directory. Optional caller transcription has its own
dependencies. No public streaming settings are changed by this configuration.

The two-turn native CPU check used the same accepted transcript as the Qwen
reference, a fresh workspace, and the speech worker command from the read-only
station plan. Under concurrent local Ollama generation, it produced 48.43
seconds of speech in 24.88 seconds of worker wall time. Both clips decoded
cleanly. This is a short private demonstration, not a full station soak or
voice-quality approval.
