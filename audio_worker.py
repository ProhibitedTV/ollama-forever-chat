"""Follow committed conversation turns and publish local clip/caption pairs."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
from time import sleep, monotonic

from audio_mastering import GAP_FRAMES, SAMPLE_RATE, PROFILE, mastered_backend
from audio_spool import AudioProfile, AudioSpool
from speech_backend import make_speech, speech_defaults
from session_store import SessionStore
from speaker_guard import assert_committed,word_count


def publish_manifest(path, payload):
    """A complete manifest is the readiness marker; never overwrite it."""
    with tempfile.TemporaryDirectory(prefix=".manifest-", dir=path.parent) as staging:
        temporary = Path(staging) / "clip.json"
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=True, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
    if json.loads(path.read_text(encoding="utf-8")) != payload:
        raise ValueError(f"Existing manifest differs: {path.name}")


def recover_cursor(directory, session_id):
    """Read the contiguous, ready prefix once at startup.

    Manifests, not console events, are the durable queue. An orphan WAV
    without a manifest is recovered by rendering/reusing the next turn.
    """
    cursor = 0
    for path in sorted(directory.glob("*.clip.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        agent = "AB"[cursor % 2]
        expected = f"{cursor:012d}-{agent}"
        if (path.name != expected + ".clip.json"
                or manifest.get("session_id") != session_id
                or manifest.get("turn") != cursor
                or manifest.get("agent") != agent
                or manifest.get("wav") != expected + ".wav"
                or not (directory / (expected + ".wav")).is_file()):
            raise ValueError("Missing or inconsistent audio queue entry")
        cursor += 1
    return cursor


def follow(store, session_id, spool, synthesize, emit, *, max_turns=None,
           poll_seconds=2, wait=sleep):
    if max_turns is not None and max_turns < 0:
        raise ValueError("Turn limit must be nonnegative")
    if not 0.1 <= poll_seconds <= 60:
        raise ValueError("Poll interval must be 0.1–60 seconds")
    session, _ = store.snapshot(session_id)
    cursor = recover_cursor(spool.directory, session_id)
    if cursor > session.next_turn:
        raise ValueError("Audio queue is ahead of the conversation database")
    completed = 0
    while max_turns is None or completed < max_turns:
        limit = 32 if max_turns is None else min(32, max_turns - completed)
        turns = store.turns_after(session_id, cursor, limit)
        if not turns:
            if max_turns is not None:
                break
            wait(poll_seconds)
            continue
        for turn in turns:
            if turn.number != cursor:
                raise ValueError("Unexpected gap in committed transcript")
            if session.program is not None:
                assert_committed(turn.text,tuple(h.name for h in session.program.hosts),turn.slot)
            started=monotonic()
            path, metadata, created = spool.produce(turn, synthesize)
            elapsed=monotonic()-started
            if (metadata["sample_rate"] != SAMPLE_RATE or metadata["channels"] != 1
                    or metadata["frames"] <= GAP_FRAMES):
                raise ValueError("Unexpected mastered clip format")
            payload = {
                "schema": 1, "session_id": session_id, "turn": cursor,
                "agent": "AB"[turn.slot], "wav": path.name,
                "caption": turn.text, "caption_start_seconds": 0,
                "caption_end_seconds": (metadata["frames"] - GAP_FRAMES) / SAMPLE_RATE,
                **metadata,
            }
            if session.program is not None:
                payload["speaker"] = session.program.hosts[turn.slot].name
            publish_manifest(path.with_suffix(".clip.json"), payload)
            cursor += 1
            completed += 1
            # Console output is diagnostic; a reader can replay manifests.
            speech_seconds=payload["caption_end_seconds"]
            emit({**payload,"words":word_count(turn.text),"created":created,
                  "render_elapsed_seconds":round(elapsed,3),
                  "render_to_speech_ratio":round(elapsed/speech_seconds,3) if created else None})
    return cursor


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--backend", choices=("qwen","kokoro"), default="qwen")
    parser.add_argument("--device")
    parser.add_argument("--language")
    parser.add_argument("--voice-a", required=True)
    parser.add_argument("--voice-b", required=True)
    parser.add_argument("--poll", type=float, default=2)
    parser.add_argument("--turns", type=int, help="finite rehearsal; do not wait for new turns")
    args = parser.parse_args(argv)
    try:
        store = SessionStore(args.db)
        store.snapshot(args.session)
        device, language, _, _ = speech_defaults(args.backend)
        backend = make_speech(args.backend,args.model,args.device or device,args.language or language)
        profile = AudioProfile(backend.identity + ":" + PROFILE, args.voice_a, args.voice_b)
        spool = AudioSpool(args.output, args.session, profile)
        print(f"Audio queue: {spool.directory.resolve()}", file=sys.stderr, flush=True)
        follow(store, args.session, spool, mastered_backend(backend),
               lambda event: print(json.dumps({k: v for k, v in event.items() if k != "caption"}),
                                   flush=True),
               max_turns=args.turns, poll_seconds=args.poll)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"Audio worker failed: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
