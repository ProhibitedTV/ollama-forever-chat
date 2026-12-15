"""Deterministic audio-driven rehearsal direction; standard library only.

Amplitude envelopes are jaw-motion proxies, not phoneme/viseme recognition.
No caller data or live inputs are consumed by this tool.
"""
from array import array
import argparse
import json
import math
from pathlib import Path
import random
import sys
import wave

FPS = 30
RATE = 24000
MAX_SECONDS = 180
HOSTS = ("ELIAS", "GRANT")


def envelope(path):
    """Read validated PCM speech and return one bounded mouth value per frame."""
    with wave.open(str(path), "rb") as src:
        if (src.getnchannels(), src.getsampwidth(), src.getframerate(), src.getcomptype()) != (1, 2, RATE, "NONE"):
            raise ValueError("Expected 24 kHz mono PCM16")
        count = src.getnframes()
        if not 1 <= count <= RATE * MAX_SECONDS:
            raise ValueError("Invalid speech duration")
        result = []
        last = 0.0
        step = RATE // FPS
        for offset in range(0, count, step):
            n = min(step, count-offset)
            pcm = src.readframes(n)
            if len(pcm) != 2*n:
                raise ValueError("Truncated speech")
            samples = array("h")
            samples.frombytes(pcm)
            if sys.byteorder == "big":
                samples.byteswap()
            rms = math.sqrt(sum(s*s for s in samples)/n)/32768
            # Noise gate and deliberately restrained jaw movement.
            target = min(.72, max(0., (rms-.012)*3.8))
            last += (target-last)*(.75 if target > last else .55)
            result.append(round(last, 5))
        return result


def plan(clips, *, seed=42):
    """Clips: ordered (ELIAS or GRANT, PCM path) pairs; max 30 minutes."""
    clips = list(clips)
    if not 1 <= len(clips) <= 100:
        raise ValueError("Invalid clip count")
    rng = random.Random(seed)
    events, frames = [], []
    cursor = 1
    next_blink = {h: rng.randint(75, 150) for h in HOSTS}
    last_blink = {h: -100 for h in HOSTS}
    for index, (host, path) in enumerate(clips):
        if host not in HOSTS:
            raise ValueError("Unknown host")
        levels = envelope(path)
        if cursor + len(levels) > FPS*1800+1:
            raise ValueError("Rehearsal exceeds 30 minutes")
        length = len(levels)
        # Stay wide for short turns; establish and return to wide on long turns.
        close = length >= FPS*9
        cuts = [(cursor, "CAM_WIDE")]
        if close:
            cuts += [(cursor+FPS*2, "CAM_"+host), (cursor+length-FPS*2, "CAM_WIDE")]
        events.append({"clip": index, "host": host, "source": str(Path(path).resolve()),
                       "start": cursor, "frames": length, "cuts": cuts})
        for offset, level in enumerate(levels):
            f = cursor + offset
            state = {"frame": f}
            for j, name in enumerate(HOSTS):
                if f >= next_blink[name]:
                    last_blink[name] = f
                    next_blink[name] = f + rng.randint(90, 210)
                blink_step = f-last_blink[name]
                blink = (0.5, 1., .5)[blink_step] if 0 <= blink_step < 3 else 0.
                speaking = host == name
                phase = f/FPS + j*1.9
                state[name] = {"jaw": level if speaking else 0., "blink": blink,
                               "pitch": round(math.sin(phase*1.3)*(.009 if speaking else .015), 5),
                               "yaw": round(math.sin(phase*.73)*.012 + ((-.025 if j==0 else .025) if not speaking else 0),5)}
            frames.append(state)
        cursor += length
    return {"schema":1, "fps":FPS, "frame_end":cursor-1, "events":events, "frames":frames}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--clips", type=Path, required=True, help="JSON array of host/path pairs")
    p.add_argument("--output", type=Path, required=True)
    a=p.parse_args(argv)
    entries=json.loads(a.clips.read_text(encoding="utf-8"))
    result=plan([(e["host"],e["path"]) for e in entries])
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,separators=(",",":"))
    return 0


if __name__=="__main__":
    sys.exit(main())
