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
