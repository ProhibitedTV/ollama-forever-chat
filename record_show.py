"""Finite, buffered local recording of ready clips; no device or network I/O."""
import argparse
from dataclasses import dataclass
from html import escape
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from time import monotonic, sleep
import wave

from audio_mastering import SAMPLE_RATE, GAP_FRAMES, MAX_SPEECH_FRAMES


@dataclass(frozen=True)
class Clip:
    path: Path
    turn: int
    agent: str
    caption: str
    frames: int
    speaker: str | None = None


def read_clip(queue, session, turn):
    """Return None only for an unpublished manifest; reject inconsistent clips."""
    agent = "AB"[turn % 2]
    stem = f"{turn:012d}-{agent}"
    manifest = queue / (stem + ".clip.json")
    if not manifest.exists():
        return None
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid clip manifest")
    expected = {"schema": 1, "session_id": session, "turn": turn, "agent": agent,
                "wav": stem + ".wav", "sample_rate": SAMPLE_RATE, "channels": 1}
    if any(data.get(key) != value for key, value in expected.items()):
        raise ValueError(f"Inconsistent manifest for turn {turn}")
    frames = data.get("frames")
    caption = data.get("caption")
    if (type(frames) is not int or not GAP_FRAMES < frames <= MAX_SPEECH_FRAMES + GAP_FRAMES
            or not isinstance(caption, str) or not caption.strip() or len(caption) > 65536):
        raise ValueError(f"Invalid clip data for turn {turn}")
    for key, target in (("caption_start_seconds", 0),
                        ("caption_end_seconds", (frames - GAP_FRAMES) / SAMPLE_RATE),
                        ("duration_seconds", frames / SAMPLE_RATE)):
        value = data.get(key)
        if type(value) not in (int, float) or not math.isclose(value, target, rel_tol=0, abs_tol=1e-6):
            raise ValueError(f"Inconsistent {key} for turn {turn}")
    path = queue / expected["wav"]
    if not path.is_file():
        raise ValueError(f"Ready manifest missing WAV for turn {turn}")
    speaker = data.get("speaker")
    if speaker is not None and (not isinstance(speaker, str) or not speaker.strip()
                                or len(speaker) > 60 or any(ord(c) < 32 for c in speaker)):
        raise ValueError(f"Invalid speaker name for turn {turn}")
    return Clip(path, turn, agent, caption, frames, speaker)


def wait_clip(queue, session, turn, timeout, *, clock=monotonic, wait=sleep):
    started = clock()
    polls = 0
    while True:
        clip = read_clip(queue, session, turn)
        if clip is not None:
            return clip, polls, max(0.0, clock() - started)
        remaining = timeout - (clock() - started)
        if remaining <= 0:
            raise TimeoutError(f"Ready clip {turn} unavailable after {timeout:g}s")
        polls += 1
        wait(min(0.25, remaining))


def copy_pcm(clip, output):
    """Validate actual PCM while copying; no silent padding of corrupt clips."""
    with wave.open(str(clip.path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate(),
                source.getcomptype(), source.getnframes()) != (1, 2, SAMPLE_RATE, "NONE", clip.frames):
            raise ValueError(f"Unexpected WAV format for turn {clip.turn}")
        remaining = clip.frames
        while remaining:
            count = min(remaining, 8192)
            pcm = source.readframes(count)
            if len(pcm) != count * 2:
                raise ValueError(f"Truncated WAV for turn {clip.turn}")
            output.writeframesraw(pcm)
            remaining -= count


def timestamp(frames):
    ms = frames * 1000 // SAMPLE_RATE
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{ms:03d}"


def record(queue, session, destination, *, start=0, turns=4, prebuffer=2,
           timeout=30, clock=monotonic, wait=sleep):
    """Assemble a finite gapless recording from an immutable ready queue.

    Waits occur in wall time only; no fabricated audio is inserted. Outputs
    are staged and exposed together after all clips are checked. Use a new
    destination for each rehearsal and do not mutate the queue concurrently.
    """
    queue, destination = Path(queue), Path(destination)
    if (start < 0 or not 1 <= turns <= 1000 or not 1 <= prebuffer <= turns
            or not math.isfinite(timeout) or not 0 <= timeout <= 3600):
        raise ValueError("Invalid start, clip count, prebuffer or timeout")
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    initial = []
    stalls = 0
    wait_seconds = 0.0

    def obtain(turn):
        nonlocal stalls, wait_seconds
        clip, polls, elapsed = wait_clip(queue, session, turn, timeout,
                                        clock=clock, wait=wait)
        if polls:
            stalls += 1
            wait_seconds += elapsed
        return clip

    for turn in range(start, start + prebuffer):
        initial.append(obtain(turn))
    with tempfile.TemporaryDirectory(prefix=".recording-", dir=destination.parent) as staging:
        stage = Path(staging) / "bundle"
        stage.mkdir()
        frames = 0
        with wave.open(str(stage / "show.wav"), "wb") as output, \
                (stage / "show.vtt").open("w", encoding="utf-8", newline="\n") as captions:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(SAMPLE_RATE)
            captions.write("WEBVTT\n\n")
            for index in range(turns):
                clip = initial[index] if index < prebuffer else obtain(start + index)
                # Classic RIFF WAV has a 32-bit size field.
                if (frames + clip.frames) * 2 > 0xFFFFFFFF - 36:
                    raise ValueError("Recording exceeds classic WAV size limit")
                copy_pcm(clip, output)
                end = frames + clip.frames - GAP_FRAMES
                if timestamp(end) <= timestamp(frames):
                    raise ValueError("Caption duration below millisecond resolution")
                text = escape(" ".join(clip.caption.split()), quote=False)
                speaker = escape(clip.speaker or f"Agent {clip.agent}", quote=False)
                captions.write(f"{clip.turn}\n{timestamp(frames)} --> {timestamp(end)}\n"
                               f"{speaker}: {text}\n\n")
                frames += clip.frames
        report = {
            "schema": 1, "session_id": session, "start_turn": start,
            "next_turn": start + turns, "clips": turns, "initial_buffer_clips": prebuffer,
            "sample_rate": SAMPLE_RATE, "frames": frames,
            "duration_seconds": frames / SAMPLE_RATE, "waited_clips": stalls,
            "wait_seconds": wait_seconds, "audio": "show.wav", "captions": "show.vtt",
        }
        (stage / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if destination.exists():
            raise FileExistsError(destination)
        os.rename(stage, destination)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--queue", type=Path, required=True)
    p.add_argument("--session", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--turns", type=int, default=4)
    p.add_argument("--prebuffer", type=int, default=2)
    p.add_argument("--timeout", type=float, default=30)
    args = p.parse_args(argv)
    try:
        result = record(args.queue, args.session, args.output, start=args.start,
                        turns=args.turns, prebuffer=args.prebuffer, timeout=args.timeout)
        print(json.dumps(result), flush=True)
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, EOFError, wave.Error) as exc:
        print(f"Recording failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
