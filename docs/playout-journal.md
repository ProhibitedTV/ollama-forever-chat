# Durable playout checkpoints

The new PlayoutJournal wraps the station scheduler in a separate local SQLite database. A selection is committed before the caller plays it; acknowledgement and the updated speech cursor/rotation are committed in one transaction after the sink confirms completion. Restart returns the pending selection rather than skipping it. A crash after sound has played but before acknowledgement can repeat that event; exactly-once external audio is not possible with this contract.

Create one journal per session/queue/profile using the same approved catalog, start turn, segment length and buffer settings on restart. Configuration and ordered cue identities are pinned; change them only by explicitly creating a new journal. Use a local filesystem with normal SQLite durability guarantees. One playout process per journal is required; SQLite serializes state changes but cannot prevent two consumers from emitting the same event.

Call next_event(), validate and decode the selected immutable clip or cue, deliver it to a sink, then acknowledge(event) only on success. Do not acknowledge just because bytes were written to a device queue. If the sink fails, stop or retry without acknowledgement. status() provides counters and the pending event. Pending speech manifest disappearance or changed duration fails closed, and pending music is rehashed. Speech PCM still requires sink validation; the journal itself does not play or decode audio.

The completed event table is an audit trail and grows indefinitely. Retention and exclusive process supervision are separate future work. Tests inject failed SQLite writes and simulated restarts; they do not validate power-loss behavior or actual audio. No OBS or Icecast connections are opened.
