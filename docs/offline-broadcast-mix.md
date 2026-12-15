# Offline broadcast mix rehearsal

This is a separate post-production step for a completed `record_show.py` bundle, not a live player. It does not modify the source WAV, captions or model environments.

Use a locally installed FFmpeg with `sidechaincompress`, `alimiter` (latency compensation), FLAC and WAV support. Use a new destination directory. The source recording is limited to 30 minutes.

The local music manifest uses schema 1 with a cues array. Each bed entry must include id, role ("bed"), path (relative WAV or FLAC inside the manifest directory), sha256, provenance, duration_seconds, review_status ("approved"), and loop_approved (true). Only set approval fields after listening to the actual file and loop boundary. Never commit local media or unreviewed approvals.

```sh
python mix_show.py --recording ./rehearsal-001 --manifest /local/music/music.json --cue quiet-receiver --output ./mix-001
```

The tool resamples the 24 kHz mono speech to 48 kHz stereo, loops an approved bed, applies -18 dB bed gain, sidechain compression keyed from speech (15 ms attack, 250 ms release), music-only opening/closing fades, and a -1 dBFS sample-peak limiter with latency compensation. It validates the output's actual frame count and peak, copies the source WebVTT unchanged, and stages the entire bundle before publishing it. Inputs must remain immutable while mixing. File-only decoding, checksum verification and review fields prevent accidental use of arbitrary unreviewed library entries; they do not replace listening.

This first pass uses fixed gains, not integrated LUFS normalization, true-peak metering, crossfades between separate cues, or live underrun fallback. Test by listening to the actual Night Signal music and Qwen voices, comparing isolated speech and the mix, checking the bed loop seam and speech intelligibility, and measuring true peak and LUFS with your broadcast tools before going on air. No OBS, Icecast, stream or external model is started.
