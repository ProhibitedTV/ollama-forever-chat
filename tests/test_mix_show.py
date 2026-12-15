import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave

from mix_show import approved_bed, inspect_pcm, mix, sha256


def tone(path, rate, channels, seconds, hz, amplitude):
    frames = round(rate * seconds)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"".join(struct.pack("<h", round(amplitude * math.sin(2 * math.pi * hz * i / rate))) * channels
                                 for i in range(frames)))


class MixTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bundle = self.root / "speech"
        self.bundle.mkdir()
        tone(self.bundle / "show.wav", 24000, 1, 2, 440, 8000)
        (self.bundle / "show.vtt").write_text("WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nElias: Hello\n", encoding="utf-8")
        (self.bundle / "report.json").write_text(json.dumps({"schema": 1, "frames": 48000, "sample_rate": 24000}), encoding="utf-8")
        self.bed = self.root / "bed.wav"
        tone(self.bed, 48000, 2, 1, 100, 12000)
        self.manifest = self.root / "music.json"
        self.cue = {"id": "quiet", "role": "bed", "path": self.bed.name,
                    "sha256": sha256(self.bed), "provenance": "synthetic test",
                    "duration_seconds": 1, "review_status": "approved", "loop_approved": True}
        self.write_manifest()

    def write_manifest(self):
        self.manifest.write_text(json.dumps({"schema": 1, "cues": [self.cue]}), encoding="utf-8")

    def test_reject_unapproved_or_unreviewed_loop(self):
        for field, value in (("review_status", "pending"), ("loop_approved", False), ("role", "break")):
            original = self.cue[field]
            self.cue[field] = value
            self.write_manifest()
            with self.assertRaises(ValueError):
                approved_bed(self.manifest, "quiet")
            self.cue[field] = original

    def test_hash_and_path_fail_closed(self):
        self.cue["sha256"] = "0" * 64
        self.write_manifest()
        with self.assertRaises(ValueError):
            approved_bed(self.manifest, "quiet")
        self.cue["path"] = str(self.bed.resolve())
        self.write_manifest()
        with self.assertRaises(ValueError):
            approved_bed(self.manifest, "quiet")

    def test_truncated_pcm(self):
        p = self.bundle / "show.wav"
        p.write_bytes(p.read_bytes()[:-8])
        with self.assertRaises(ValueError):
            inspect_pcm(p, 24000, 1, 48000)

    def test_bad_manifest_never_publishes(self):
        self.cue["review_status"] = "pending"
        self.write_manifest()
        dest = self.root / "out"
        with self.assertRaises(ValueError):
            mix(self.bundle, self.manifest, "quiet", dest)
        self.assertFalse(dest.exists())

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg not installed")
    def test_mix_wav_and_flac_exact_frames(self):
        flac = self.root / "bed.flac"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(self.bed), str(flac)], check=True)
        for path in (self.bed, flac):
            self.cue.update(path=path.name, sha256=sha256(path))
            self.write_manifest()
            dest = self.root / ("out" + path.suffix)
            result = mix(self.bundle, self.manifest, "quiet", dest)
            self.assertEqual(result["frames"], 96000)
            self.assertEqual(result["channels"], 2)
            self.assertLessEqual(result["sample_peak_dbfs"], -.99)
            self.assertEqual((dest / "show.vtt").read_bytes(), (self.bundle / "show.vtt").read_bytes())
            with self.assertRaises(FileExistsError):
                mix(self.bundle, self.manifest, "quiet", dest)

    def test_failed_encoder_never_publishes(self):
        dest = self.root / "out"
        with self.assertRaises(OSError):
            mix(self.bundle, self.manifest, "quiet", dest, ffmpeg=str(self.root / "missing-ffmpeg"))
        self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
