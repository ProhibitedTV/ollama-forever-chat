# Consolidated local station entry point

Use one integration build, one existing session, one workspace, one persistent player. The desktop GUI, finite offline recorder and browser audio preview remain diagnostic alternatives, not additional concurrent audio sinks.

Copy examples/night-signal-local.json to a private configuration outside Git. Replace paths and device identity; create the dedicated workspace first (prefer a spacious non-system drive). Choose a local listening-approved music catalog. Install dependencies including the optional Qwen backend, FFmpeg and sounddevice in the same Python environment. The session must already exist. No secrets in configuration files.

**Plan without starting services:**

    python station_local.py --config PATH

This checks the existing session read-only, approved cue hashes, model/FFmpeg paths, initial workspace free space, optional mailbox credentials, and derives the exact TTS profile queue used by dashboard and playout. It does not load inference models or query audio hardware. The printed plan contains local paths, not credentials. Keep it private.

**Bounded off-air run:** verify OBS public outputs are disabled and that no competing station processes or audio sink are running.

    python station_local.py --config PATH --run --confirm-off-air

The launcher verifies the exact private audio device before spawning the existing supervisor. It starts hosts, TTS, local dashboard, local presentation server and persistent playout, plus the optional local mailbox. When finite playout stops or exhausts recovery, the supervisor stops its children. The default run is one hour. It does not start OBS recording, stream or configure external endpoints. The supervisor's existing stale lease safeguard still requires verifying orphaned children after a supervisor crash. No automatic deletion or retention is implemented; disk check is initial only. Keep disposable rehearsals separate from an existing production journal.

Dashboard: http://127.0.0.1:8765/ (preview audio should remain stopped during persistent device playout).
Overlay: http://127.0.0.1:8768/ (OBS browser source, not audio).
Optional mailbox: add a mailbox object with moderator_model, whisper_model_dir (absolute local directory), and optional whisper_device cpu or cuda. Set distinct NIGHT_SIGNAL_HOST_KEY and NIGHT_SIGNAL_CALLER_INVITE environment credentials before launch. It remains local on port 8769, and sends screened paraphrases only. No public gateway configured.

This is a unified bounded rehearsal entry point, not yet a production daemon. For exact PCM evidence use the documented standalone persistent player with --reference and a separate test journal. Native validation remains required on the consolidated build: full decode, producer restart, device/watchdog recovery, private stream-output reconnect, and extended soak. The previous hour-long pass was on an earlier pinned build.

Preflight also checks free space on the database volume, rejects redirected workspace paths, validates explicit CPU/CUDA TTS selection, and refuses source database, model, catalog, executable, music or Whisper paths overlapping the writable audio/state/playout trees. Existing files occupying runtime directory names are rejected. These are startup checks, not ongoing quota enforcement. Keep models and source data in sibling directories, never inside the station-owned trees.
