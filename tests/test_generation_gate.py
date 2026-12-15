import json
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from generation_gate import PlayoutGate


class FakeStop:
    def __init__(self,callback):self.callback=callback;self.stopped=False
    def is_set(self):return self.stopped
    def wait(self,seconds):self.callback(self)


class GateTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.path=self.root/"journal.sqlite3"
        self.queue=self.root/"queue"
        self.gate=PlayoutGate(self.path,self.queue,"s",4)
        self.session=SimpleNamespace(id="s",next_turn=4)

    def write(self,cursor,session="s"):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY,config TEXT,state TEXT)")
            db.execute("INSERT OR REPLACE INTO checkpoint VALUES(1,?,?)",(
                json.dumps(dict(schema=1,session=session,queue=str(self.queue))),
                json.dumps(dict(cursor=cursor))))

    def test_missing_journal_pauses_then_admits(self):
        waits=[]
        stop=FakeStop(lambda _:self.write(1))
        self.assertTrue(self.gate.admit(self.session,stop,lambda n,c:waits.append((n,c))))
        self.assertEqual(waits,[(4,None)])

    def test_full_queue_waits_until_committed_cursor_advances(self):
        self.write(0)
        waits=[]
        stop=FakeStop(lambda _:self.write(1))
        self.assertTrue(self.gate.admit(self.session,stop,lambda n,c:waits.append((n,c))))
        self.assertEqual(waits,[(4,0)])

    def test_wrong_identity_and_regression_fail_closed(self):
        self.write(1,"foreign")
        with self.assertRaises(ValueError):self.gate.cursor()
        self.write(2)
        self.assertEqual(self.gate.cursor(),2)
        self.write(1)
        with self.assertRaises(ValueError):self.gate.cursor()

    def test_stop_while_waiting_does_not_admit(self):
        stop=FakeStop(lambda s:setattr(s,"stopped",True))
        self.assertFalse(self.gate.admit(self.session,stop,lambda *_:None))
