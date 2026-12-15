import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from station_scheduler import Cue, Scheduler, load_catalog, ready_window


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / "music.json"
        self.rows = []
        for cid, role in (("intro", "bumper"), ("one", "break"), ("two", "break")):
            p = self.root / (cid + ".flac")
            p.write_bytes(cid.encode())
            self.rows.append({"id": cid, "role": role, "path": p.name,
                              "duration_seconds": 30, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                              "review_status": "approved", "provenance": "test placeholder"})
        self.save()
        self.cues = load_catalog(self.manifest)

    def save(self):
        self.manifest.write_text(json.dumps({"schema": 1, "cues": self.rows}), encoding="utf-8")

    def scheduler(self):
        return Scheduler(self.cues, turns_per_segment=4, buffer_seconds=15)

    def clips(self, start, count, frames=120000):
        return [SimpleNamespace(turn=start + i, frames=frames) for i in range(count)]

    def test_fallback_rotates_until_ready_without_skipping_speech(self):
        s = self.scheduler()
        for cid in ("one", "two", "one"):
            e = s.choose([])
            self.assertEqual((e.kind, e.cue.id), ("break", cid))
            s.complete(e)
            self.assertEqual(s.cursor, 0)
        e = s.choose(self.clips(0, 3))
        self.assertEqual(e.kind, "bumper")
        s.complete(e)
        e = s.choose(self.clips(0, 3))
        self.assertEqual((e.kind, e.turn), ("speech", 0))
        s.complete(e)
        self.assertEqual(s.cursor, 1)

    def test_midsegment_starvation_rebuffers_and_does_not_repeat_bumper(self):
        s = self.scheduler()
        s.complete(s.choose(self.clips(0, 4)))
        s.complete(s.choose(self.clips(0, 4)))
        s.complete(s.choose([]))
        self.assertEqual(s.cursor, 1)
        self.assertEqual(s.choose(self.clips(1, 3)).kind, "speech")

    def test_short_complete_segment_does_not_wait_forever(self):
        s = self.scheduler()
        clips = self.clips(0, 4, 12000)
        s.complete(s.choose(clips))
        self.assertEqual(s.choose(clips).kind, "speech")

    def test_pending_and_failure_are_idempotent(self):
        s = self.scheduler()
        e = s.choose([])
        self.assertIs(s.choose(self.clips(0, 4)), e)
        self.assertIs(s.retry(e), e)
        self.assertEqual(s.cursor, 0)
        s.complete(e)
        with self.assertRaises(ValueError):
            s.complete(e)

    def test_reject_noncontiguous_window(self):
        with self.assertRaises(ValueError):
            self.scheduler().choose(self.clips(1, 2))

    def test_no_fallback_if_unapproved(self):
        for row in self.rows:
            if row["role"] == "break":
                row["review_status"] = "pending"
        self.save()
        with self.assertRaises(ValueError):
            load_catalog(self.manifest)

    def test_changed_cue_fails_before_scheduling(self):
        (self.root / "one.flac").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.scheduler().choose([])

    def test_catalog_rejects_path_escape(self):
        self.rows[1]["path"] = "../outside.flac"
        self.save()
        with self.assertRaises((ValueError, FileNotFoundError)):
            load_catalog(self.manifest)

    def test_empty_queue(self):
        self.assertEqual(ready_window(self.root, "session", 0), ())

    def test_complete_topic_waits_even_when_partial_audio_exceeds_buffer(self):
        s=Scheduler(self.cues,turns_per_segment=8,complete_segments=True)
        e=s.choose(self.clips(0,7,240000))
        self.assertEqual(e.kind,"break")
        s.complete(e)
        s.complete(s.choose(self.clips(0,8)))
        for i in range(8):
            e=s.choose(self.clips(i,8-i))
            self.assertEqual((e.kind,e.turn),("speech",i))
            s.complete(e)
        self.assertEqual(s.choose(self.clips(8,7,240000)).kind,"break")

    def test_complete_topic_cannot_exceed_window(self):
        with self.assertRaises(ValueError):
            Scheduler(self.cues,turns_per_segment=21,complete_segments=True)
