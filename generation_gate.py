"""Read-only generation admission based on committed playout progress."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3


class PlayoutGate:
    def __init__(self,journal,queue,session,maximum=12):
        if type(maximum) is not int or not 4<=maximum<=100:
            raise ValueError("Maximum queued turns must be 4–100")
        self.journal=Path(journal).resolve()
        self.queue=Path(queue).resolve()
        self.session=session
        self.maximum=maximum
        self.last_cursor=None

    def cursor(self):
        # A new player can still be creating the checkpoint. Never permit
        # generation merely because progress cannot be read.
        if not self.journal.is_file():return None
        try:
            with closing(sqlite3.connect(self.journal.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
                table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint'").fetchone()
                if not table:return None
                row=db.execute("SELECT config,state FROM checkpoint WHERE id=1").fetchone()
                if row is None:return None
        except sqlite3.OperationalError as exc:
            if getattr(exc,"sqlite_errorcode",0)&255 in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):
                return None
            raise
        config,state=map(json.loads,row)
        if (not isinstance(config,dict) or config.get("schema")!=1
                or config.get("session")!=self.session
                or config.get("queue")!=str(self.queue)):
            raise ValueError("Generation gate journal identity mismatch")
        cursor=state.get("cursor") if isinstance(state,dict) else None
        if type(cursor) is not int or cursor<0 or (self.last_cursor is not None and cursor<self.last_cursor):
            raise ValueError("Invalid or regressed playout cursor")
        self.last_cursor=cursor
        return cursor

    def admit(self,session,stop,on_wait):
        if session.id!=self.session:raise ValueError("Generation gate session mismatch")
        while not stop.is_set():
            cursor=self.cursor()
            if cursor is not None:
                if cursor>session.next_turn:raise ValueError("Playout cursor ahead of conversation")
                if session.next_turn-cursor<self.maximum:return True
            on_wait(session.next_turn,cursor)
            stop.wait(2)
        return False
