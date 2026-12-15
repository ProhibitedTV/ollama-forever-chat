from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from audio_mastering import SAMPLE_RATE, GAP_FRAMES
from playout_journal import PlayoutJournal
from station_scheduler import Cue


class JournalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.queue = self.root / "queue"
        self.queue.mkdir()
        self.db = self.root / "playout.db"
        self.cues = []
        for cid in ("one", "two"):
            p = self.root / (cid + ".wav")
            p.write_bytes(cid.encode())
            self.cues.append(Cue(cid, "break", p, hashlib.sha256(p.read_bytes()).hexdigest(), 30))

    def open(self, **options):
        return PlayoutJournal(self.db, self.queue, "session", self.cues, buffer_seconds=0, **options)

    def clip(self, turn):
        agent = "AB"[turn % 2]
        stem = f"{turn:012d}-{agent}"
        frames = GAP_FRAMES + SAMPLE_RATE
        (self.queue / (stem + ".wav")).touch()
        (self.queue / (stem + ".clip.json")).write_text(json.dumps({
            "schema": 1, "session_id": "session", "turn": turn, "agent": agent,
            "wav": stem + ".wav", "sample_rate": SAMPLE_RATE, "channels": 1,
            "frames": frames, "caption": "Test", "caption_start_seconds": 0,
            "caption_end_seconds": 1, "duration_seconds": frames / SAMPLE_RATE
        }), encoding="utf-8")

    def test_restart_replays_pending_break_and_keeps_rotation(self):
        j = self.open()
        first = j.next_event()
        self.assertEqual(first.cue.id, "one")
        j = self.open()
        self.assertEqual(j.next_event(), first)
        self.assertEqual(j.acknowledge(first), 0)
        self.assertEqual(self.open().next_event().cue.id, "two")

    def test_speech_checkpoint_advances_only_on_ack(self):
        self.clip(0)
        j = self.open()
        e = j.next_event()
        self.assertEqual(e.kind, "speech")
        self.assertEqual(j.status()["cursor"], 0)
        self.assertEqual(self.open().next_event(), e)
        self.assertEqual(j.acknowledge(e), 1)
        j = self.open()
        self.assertEqual(j.status()["cursor"], 1)
        with self.assertRaises(ValueError):
            j.acknowledge(e)

    def test_pending_missing_speech_fails_without_advance(self):
        self.clip(0)
        j = self.open()
        j.next_event()
        (self.queue / "000000000000-A.clip.json").unlink()
        with self.assertRaises(ValueError):
            self.open().next_event()
        self.assertEqual(j.status()["cursor"], 0)

    def test_pending_changed_music_fails(self):
        j = self.open()
        j.next_event()
        self.cues[0].path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.open().next_event()

    def test_configuration_pin(self):
        self.open()
        with self.assertRaises(ValueError):
            self.open(turns_per_segment=8)

    def test_ack_transaction_rolls_back_on_write_failure(self):
        j = self.open()
        e = j.next_event()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TRIGGER reject_ack BEFORE UPDATE ON checkpoint "
                       "BEGIN SELECT RAISE(ABORT, 'injected failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            j.acknowledge(e)
        with closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM completed").fetchone()[0], 0)
            db.execute("DROP TRIGGER reject_ack")
        self.assertEqual(j.next_event(), e)
        j.acknowledge(e)
        self.assertEqual(j.status()["sequence"], 1)
