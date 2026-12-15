# Night Signal music reserve

The station should play from a local library. Music generation runs ahead of airtime, ideally while the speech GPU worker is idle. Never make playback wait for a model.

| Role | First reserve | Playback |
| --- | --- | --- |
| Station bumpers | Carrier Lock; Midnight Identification; Night Signal Return | Play a short opening or return cue, then hand off to speech. |
| Under-voice beds | Quiet Receiver; Antenna Pattern; Desk Lamp; Open Frequency | Use an audited loop edit, mixed below speech. Fade it before the next segment. |
| Instrumental breaks | Empty Highway; Weather Service; County Line; Low Orbit; Fog Advisory; Wrong Number; Not on the Map; Mile Marker Zero; Night Watch; Last Caller | If a segment isn't ready, play a complete vetted break. Rotate titles before repeating. |

The first off-air render contains 17 cues (27:29 total, including 25:00 of full-length breaks), generated locally with [ACE-Step 1.5 Turbo](https://huggingface.co/ACE-Music/Ace-Step1.5) and saved as 48 kHz stereo FLAC. Rendered files and alternate loop edits are kept outside Git. Passing hash, decode, and signal-level checks does not make a cue approved for air.

For playback, keep a local manifest with cue ID, role, duration, relative path, checksum, provenance, and listening-review status. Only explicitly approved cues may enter the station’s rotation. Keep independently approved fallback music on disk so the player still works if generation and the network are unavailable. Before launch, listen for stray vocals, abrupt edits, clipping, and music masking speech. Also rehearse a missing-file event and a stopped speech producer in an off-air recording. No player or scheduler is implemented by this document.
