"""Offline stereo broadcast rehearsal from a completed speech recording.

Only explicitly reviewed loop edits enter the mix. No device or network I/O.
"""
import argparse
from array import array
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave

RATE = 48000
SPEECH_RATE = 24000
MAX_SECONDS = 1800
PEAK = 0.891250938  # -1 dBFS sample peak, not true peak


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def approved_bed(manifest, cue_id):
    manifest = Path(manifest).resolve(strict=True)
    root = manifest.parent
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("cues"), list):
        raise ValueError("Invalid music manifest")
    matches = [c for c in data["cues"] if isinstance(c, dict) and c.get("id") == cue_id]
    if len(matches) != 1:
        raise ValueError("Expected exactly one selected cue")
    cue = matches[0]
    if (cue.get("role") != "bed" or cue.get("review_status") != "approved"
            or cue.get("loop_approved") is not True):
        raise ValueError("Music requires explicit listening and loop approval")
    relative = cue.get("path")
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError("Music path must be relative")
    path = (root / relative).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file() or path.suffix.lower() not in (".wav", ".flac"):
        raise ValueError("Music must be a local WAV or FLAC inside the manifest directory")
    if not isinstance(cue.get("provenance"), str) or not cue["provenance"].strip():
        raise ValueError("Music provenance required")
    seconds = cue.get("duration_seconds")
    if type(seconds) not in (int, float) or not math.isfinite(seconds) or not 0 < seconds <= 600:
        raise ValueError("Invalid music duration")
    digest = sha256(path)
    if digest != cue.get("sha256"):
        raise ValueError("Music checksum mismatch")
    return path, digest


def inspect_pcm(path, rate, channels, max_frames):
    with wave.open(str(path), "rb") as reader:
        frames = reader.getnframes()
        if (reader.getframerate(), reader.getnchannels(), reader.getsampwidth(),
                reader.getcomptype()) != (rate, channels, 2, "NONE") or not 0 < frames <= max_frames:
            raise ValueError("Invalid or oversized PCM WAV")
        remaining, peak = frames, 0
        while remaining:
            count = min(remaining, 8192)
            pcm = reader.readframes(count)
            if len(pcm) != count * channels * 2:
                raise ValueError("Truncated PCM WAV")
            samples = array("h")
            samples.frombytes(pcm)
            if sys.byteorder == "big":
                samples.byteswap()
            peak = max(peak, max(abs(s) for s in samples))
            remaining -= count
    return frames, peak


def filtergraph(frames):
    fade = min(RATE // 4, frames // 2)
    return (
        "[0:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        "asetpts=PTS-STARTPTS,asplit=2[voice][key];"
        "[1:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"atrim=end_sample={frames},asetpts=PTS-STARTPTS,volume=-18dB,"
        f"afade=t=in:ss=0:ns={fade},afade=t=out:ss={frames-fade}:ns={fade}[bed];"
        "[bed][key]sidechaincompress=threshold=0.025:ratio=6:attack=15:release=250[ducked];"
        "[voice][ducked]amix=inputs=2:duration=first:normalize=0,"
        f"alimiter=limit={PEAK}:level=0:latency=1,atrim=end_sample={frames}[out]"
    )


def mix(bundle, manifest, cue_id, destination, *, ffmpeg="ffmpeg"):
    """Publish a complete new mix bundle only after PCM and peak checks."""
    bundle, destination = Path(bundle).resolve(strict=True), Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    speech = bundle / "show.wav"
    captions = bundle / "show.vtt"
    report = json.loads((bundle / "report.json").read_text(encoding="utf-8"))
    if not isinstance(report, dict) or report.get("schema") != 1:
        raise ValueError("Invalid source recording report")
    speech_frames, speech_peak = inspect_pcm(speech, SPEECH_RATE, 1, SPEECH_RATE * MAX_SECONDS)
    if speech_peak == 0 or speech_frames < 2:
        raise ValueError("Empty or silent speech recording")
    if report.get("frames") != speech_frames or report.get("sample_rate") != SPEECH_RATE:
        raise ValueError("Source recording report disagrees with PCM")
    if not captions.is_file() or not captions.read_bytes().startswith(b"WEBVTT"):
        raise ValueError("Missing WebVTT source captions")
    bed, digest = approved_bed(manifest, cue_id)
    frames = speech_frames * 2
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mix-", dir=destination.parent) as staging:
        stage = Path(staging) / "bundle"
        stage.mkdir()
        output = stage / "show.wav"
        cmd = [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-n",
               "-protocol_whitelist", "file", "-f", "wav", "-i", str(speech),
               "-stream_loop", "-1", "-protocol_whitelist", "file",
               "-f", bed.suffix.lower()[1:], "-i", str(bed),
               "-filter_complex", filtergraph(frames), "-map", "[out]",
               "-c:a", "pcm_s16le", "-ar", str(RATE), "-ac", "2", "-f", "wav", str(output)]
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, timeout=900)
        actual, peak = inspect_pcm(output, RATE, 2, RATE * MAX_SECONDS)
        if actual != frames or peak > math.ceil(32768 * PEAK) + 2:
            raise ValueError("Mix failed frame-count or sample-peak validation")
        if peak == 0:
            raise ValueError("Silent mix")
        # Inputs are immutable for the rehearsal; detect a changed music file.
        if sha256(bed) != digest:
            raise ValueError("Music changed during mix")
        shutil.copyfile(captions, stage / "show.vtt")
        result = {"schema": 1, "source_session_id": report.get("session_id"),
                  "source_start_turn": report.get("start_turn"), "source_next_turn": report.get("next_turn"),
                  "music_cue": cue_id, "music_sha256": digest, "sample_rate": RATE,
                  "channels": 2, "frames": frames, "duration_seconds": frames / RATE,
                  "sample_peak_dbfs": 20 * math.log10(peak / 32768),
                  "audio": "show.wav", "captions": "show.vtt",
                  "mode": "offline-ducked-bed", "true_peak_measured": False}
        (stage / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        if destination.exists():
            raise FileExistsError(destination)
        os.rename(stage, destination)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recording", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--cue", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(mix(args.recording, args.manifest, args.cue, args.output, ffmpeg=args.ffmpeg)))
        return 0
    except (OSError, ValueError, EOFError, wave.Error, subprocess.SubprocessError) as exc:
        print(f"Mix failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
