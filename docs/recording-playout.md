# Recording-only station playout

Use a new local journal and output directory for each rehearsal:

```sh
python playout_record.py --journal ./rehearsal.db --queue /path/to/ready-queue --session SESSION_ID --manifest /local/music/music.json --output ./events --events 10
```

Requires FFmpeg on PATH (or --ffmpeg) with WAV/FLAC and alimiter latency compensation. Use the same session, catalog, segment length, buffer and output directory on restart. The output is one 48 kHz stereo PCM WAV plus event.json per completed selection, ordered by zero-padded event sequence. Captions have event-relative frame timing. This is fast offline event assembly, not wall-clock paced audio; the station is not on air. Repeated invocations allow testing producer outages and recovery.

Each event is decoded into staging, checked for frame count, hashed and published before journal acknowledgement. If interrupted after publishing but before acknowledging, an identical verified event bundle is reused rather than rendered twice. A separate SQLite exclusive lock prevents two cooperating recording sinks for the same journal; use a local filesystem and never delete the lock file while running. Inputs must remain immutable. A damaged pending event or inconsistent duration fails closed; music duration allows 250 ms tolerance, speech is exact. File contents and metadata need actual listening review. Keep the output and journal together; removing completed artifacts is not automatically repaired. No device output, OBS, Icecast, music beds, crossfades, integrated loudness measurement or real-time scheduling are implemented by this sink.
