# Night Signal music reserve

The station should play from a local library. Music generation runs ahead of airtime, ideally while the speech GPU worker is idle. Never make playback wait for a model.

| Role | First reserve | Playback |
| --- | --- | --- |
| Station bumpers | Carrier Lock; Midnight Identification; Night Signal Return | Play a short opening or return cue, then hand off to speech. |
| Under-voice beds | Quiet Receiver; Antenna Pattern; Desk Lamp; Open Frequency | Use an audited loop edit, mixed below speech. Fade it before the next segment. |
| Instrumental breaks | Empty Highway; Weather Service; County Line; Low Orbit; Fog Advisory; Wrong Number; Not on the Map; Mile Marker Zero; Night Watch; Last Caller | If a segment isn't ready, play a complete vetted break. Rotate titles before repeating. |

The first off-air render contains 17 cues (27:29 total, including 25:00 of full-length breaks), generated locally with [ACE-Step 1.5 Turbo](https://huggingface.co/ACE-Music/Ace-Step1.5) and saved as 48 kHz stereo FLAC. Rendered files and alternate loop edits are kept outside Git. Passing hash, decode, and signal-level checks does not make a cue approved for air.

For playback, keep a local manifest with cue ID, role, duration, relative path, checksum, provenance, and listening-review status. Only explicitly approved cues may enter the station’s rotation. Keep independently approved fallback music on disk so the player still works if generation and the network are unavailable. Before launch, listen for stray vocals, abrupt edits, clipping, and music masking speech. Also rehearse a missing-file event and a stopped speech producer in an off-air recording. No player or scheduler is implemented by this document.

## Paced BRB overlay rehearsal

Use a dedicated off-air journal and output directory. Add `--presentation-health PATH` to `playout_record.py` with its usual queue/session/catalog arguments. The recording sink now optionally simulates real-time event duration and publishes content-free presentation state before recording, during the paced interval and after completion. The scheduler's approved break/bumper/speech selection is authoritative; no timer guesses that a host is speaking. On a separate local process run `python presentation.py --health PATH --port 8768`. Add `http://127.0.0.1:8768` as a 1920x1080 browser source above the studio in a private OBS rehearsal scene. The overlay is transparent only during fresh simulated speech; breaks show the branded intermission, bumpers the return card, missing/stale state the standby card. No stream starts, no OBS scene is changed, and no audio is played by the overlay. The sink writes validated audio bundles and acknowledges only after the simulated interval completes; interruption repeats the same unacknowledged event. This is not actual synchronized live playback or proof of on-air continuity. Native OBS capture, actual audio-device/browser playout, prefetching to eliminate encoding gaps, and audio/visual synchronization remain required. The reserve catalog must contain listening-approved local music. Do not mark unreviewed candidate music approved just to pass rehearsal.
