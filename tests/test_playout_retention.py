import json
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import contextmanager
import sqlite3
from types import SimpleNamespace
import unittest
import wave

from playout_record import digest
from playout_retention import retire,catch_up


class RetentionTests(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.output=self.root/"events";self.output.mkdir()
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE completed(sequence INTEGER,event TEXT)")
        self.db.execute("CREATE TABLE recording_sink(id INTEGER,output TEXT)")
        self.db.execute("INSERT INTO recording_sink VALUES (1,?)",(str(self.output),))
        @contextmanager
        def transaction():yield self.db
        self.journal=SimpleNamespace(database=self.root/"journal.sqlite3",session="s",
            transaction=transaction,status=lambda:{"sequence":3})

    def bundle(self,sequence,*,completed=True):
        folder=self.output/f"{sequence:012d}";folder.mkdir()
        wav=folder/"audio.wav"
        with wave.open(str(wav),"wb") as f:
            f.setnchannels(2);f.setsampwidth(2);f.setframerate(48000);f.writeframes(b"\x01\x00\x01\x00"*960)
        event={"sequence":sequence,"kind":"break"}
        if completed:self.db.execute("INSERT INTO completed VALUES (?,?)",(sequence,json.dumps(event)))
        (folder/"event.json").write_text(json.dumps({"schema":1,"session":"s","journal":str(self.journal.database),
            "event":event,"frames":960,"audio_sha256":digest(wav)}))
        return folder

    def test_retire_only_acknowledged_old_audio(self):
        a=self.bundle(0);b=self.bundle(1);c=self.bundle(2);pending=self.bundle(3,completed=False)
        self.assertEqual(catch_up(self.journal,self.output,2),1)
        self.assertFalse((a/"audio.wav").exists())
        self.assertTrue((a/"event.json").exists())
        for folder in (b,c,pending):self.assertTrue((folder/"audio.wav").exists())
        self.assertFalse(retire(self.journal,self.output,3))
        self.assertEqual(catch_up(self.journal,self.output,2),0)

    def test_changed_or_foreign_bundle_not_deleted(self):
        a=self.bundle(0)
        (a/"extra.txt").write_text("keep")
        with self.assertRaises(ValueError):retire(self.journal,self.output,0)
        self.assertTrue((a/"audio.wav").exists())
        (a/"extra.txt").unlink()
        (a/"audio.wav").write_bytes(b"changed")
        with self.assertRaises((ValueError,EOFError,wave.Error)):retire(self.journal,self.output,0)
        self.assertTrue((a/"audio.wav").exists())
