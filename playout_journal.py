"""SQLite-backed station checkpoints. Single playout consumer per database."""
from contextlib import contextmanager, closing
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3

from station_scheduler import Event, Scheduler, ready_window


class PlayoutJournal:
    """Persist selection before output and acknowledgement after output.

    Restart repeats the unacknowledged event. Exactly-once external audio
    cannot be guaranteed across a crash between playback and acknowledgement.
    Use one sink; SQLite serializes state writes, not external playback.
    """
    def __init__(self, database, queue, session, cues, *, start=0,
                 turns_per_segment=4, buffer_seconds=15, complete_segments=False):
        self.configure(database, queue, session, cues, start=start,
                       turns_per_segment=turns_per_segment, buffer_seconds=buffer_seconds, complete_segments=complete_segments)
        initial = self.new_scheduler()
        config = self.config_json()
        with self.transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS checkpoint ("
                       "id INTEGER PRIMARY KEY CHECK(id=1), config TEXT NOT NULL, state TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS completed ("
                       "sequence INTEGER PRIMARY KEY, event TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO checkpoint VALUES (1, ?, ?)",
                       (config, self.encode(initial)))
            stored = db.execute("SELECT config FROM checkpoint WHERE id=1").fetchone()[0]
            if stored != config:
                raise ValueError("Journal belongs to a different session, queue or configuration")

    def configure(self,database,queue,session,cues,*,start=0,turns_per_segment=4,buffer_seconds=15,complete_segments=False):
        self.database=Path(database).resolve()
        self.queue=Path(queue).resolve(strict=True)
        if not self.queue.is_dir() or not isinstance(session,str) or not session.strip():
            raise ValueError("Invalid queue or session")
        self.session=session
        self.cues=tuple(cues)
        self.options=dict(start=start,turns_per_segment=turns_per_segment,buffer_seconds=buffer_seconds)
        if complete_segments:self.options["complete_segments"]=True
        self.by_id={cue.id:cue for cue in self.cues}

    def config_json(self):
        # Shared serialization for real initialization and read-only preflight.
        return json.dumps({"schema":1,"queue":str(self.queue),"session":self.session,
            "options":self.options,"cues":[{**asdict(c),"path":str(c.path)} for c in self.cues]},
            sort_keys=True,allow_nan=False)

    @classmethod
    def inspect_existing(cls,database,queue,session,cues,output,*,conversation_cursor,turns_per_segment=4,complete_segments=False):
        """Validate the existing journal without initializing or advancing it."""
        path=Path(database)
        if not path.exists():
            if Path(output).is_dir() and any(Path(output).iterdir()):
                raise ValueError("Existing playout output has no journal; choose a clean workspace")
            return None
        if not path.is_file() or not Path(queue).is_dir():
            raise ValueError("Existing journal requires its original queue")
        obj=cls.__new__(cls)
        obj.configure(path,queue,session,cues,turns_per_segment=turns_per_segment,complete_segments=complete_segments)
        try:
            with closing(sqlite3.connect(obj.database.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
                db.execute("BEGIN")
                row=db.execute("SELECT config FROM checkpoint WHERE id=1").fetchone()
                if row is None or row[0]!=obj.config_json():
                    raise ValueError("Journal belongs to a different session, queue or configuration")
                s=obj.load(db)
                if s.cursor>conversation_cursor:
                    raise ValueError("Journal cursor ahead of conversation")
                count,first,last=db.execute("SELECT count(*),min(sequence),max(sequence) FROM completed").fetchone()
                if count!=s.sequence or (count and (first!=0 or last!=count-1)):
                    raise ValueError("Journal completed sequence inconsistent")
                binding=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recording_sink'").fetchone()
                row=db.execute("SELECT output FROM recording_sink WHERE id=1").fetchone() if binding else None
                if (row and row[0]!=str(Path(output).resolve())) or (not row and s.sequence):
                    raise ValueError("Journal recording directory mismatch")
                if row and not Path(output).is_dir():
                    raise ValueError("Original recording directory missing")
                if s.pending and s.pending.kind=="speech":
                    clips=ready_window(obj.queue,session,s.cursor,limit=1)
                    if not clips or clips[0].frames!=s.pending.speech_frames:
                        raise ValueError("Pending speech missing or changed")
                return {"cursor":s.cursor,"sequence":s.sequence,
                        "pending":obj.event_data(s.pending)}
        except (sqlite3.Error,KeyError,TypeError,IndexError) as exc:
            raise ValueError("Invalid or unavailable existing playout journal") from exc

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.database, timeout=5, isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def new_scheduler(self):
        return Scheduler(self.cues, **self.options)

    @staticmethod
    def event_data(event):
        if event is None:
            return None
        return {"sequence": event.sequence, "kind": event.kind, "reason": event.reason,
                "turn": event.turn, "cue_id": event.cue.id if event.cue else None,
                "speech_frames": event.speech_frames}

    def encode(self, scheduler):
        return json.dumps({**{key: getattr(scheduler, key) for key in
                             ("cursor", "sequence", "break_index", "bumper_index",
                              "bumper_turn", "buffering")},
                           "pending": self.event_data(scheduler.pending)}, sort_keys=True)

    def load(self, db):
        raw = db.execute("SELECT state FROM checkpoint WHERE id=1").fetchone()
        state = json.loads(raw[0])
        scheduler = self.new_scheduler()
        for key in ("cursor", "sequence", "break_index", "bumper_index"):
            value = state[key]
            if type(value) is not int or value < 0:
                raise ValueError("Invalid checkpoint counter")
            setattr(scheduler, key, value)
        if (scheduler.cursor < self.options["start"]
                or scheduler.cursor - self.options["start"] + scheduler.break_index
                + scheduler.bumper_index != scheduler.sequence):
            raise ValueError("Inconsistent checkpoint counters")
        bt = state["bumper_turn"]
        if bt is not None and (type(bt) is not int or not 0 <= bt <= scheduler.cursor
                               or bt % scheduler.turns_per_segment != 0):
            raise ValueError("Invalid bumper checkpoint")
        if type(state["buffering"]) is not bool:
            raise ValueError("Invalid buffering checkpoint")
        scheduler.bumper_turn, scheduler.buffering = bt, state["buffering"]
        pending = state["pending"]
        if pending is not None:
            cue_id = pending["cue_id"]
            cue = self.by_id[cue_id] if cue_id is not None else None
            event = Event(pending["sequence"], pending["kind"], pending["reason"],
                          pending["turn"], cue, pending["speech_frames"])
            if (event.sequence != scheduler.sequence or event.kind not in ("speech", "break", "bumper")
                    or (event.kind == "speech" and (cue is not None or event.turn != scheduler.cursor
                                                    or type(event.speech_frames) is not int))
                    or (event.kind != "speech" and (cue is None or cue.role != event.kind
                                                    or event.turn is not None))):
                raise ValueError("Invalid pending event checkpoint")
            scheduler.pending = event
        return scheduler

    def save(self, db, scheduler):
        db.execute("UPDATE checkpoint SET state=? WHERE id=1", (self.encode(scheduler),))

    def next_event(self):
        """Return a committed selection; revalidate an interrupted selection."""
        with self.transaction() as db:
            s = self.load(db)
            clips = ready_window(self.queue, self.session, s.cursor)
            event = s.choose(clips)
            if event.kind == "speech":
                if not clips or clips[0].turn != event.turn or clips[0].frames != event.speech_frames:
                    raise ValueError("Pending speech missing or changed")
            else:
                event.cue.verify()
            self.save(db, s)
        return event

    def acknowledge(self, event):
        """Commit the completed event and cursor atomically after sink success."""
        with self.transaction() as db:
            s = self.load(db)
            if s.pending is None or self.event_data(s.pending) != self.event_data(event):
                raise ValueError("Stale or unexpected acknowledgement")
            payload = json.dumps(self.event_data(event), sort_keys=True)
            s.complete(s.pending)
            db.execute("INSERT INTO completed VALUES (?, ?)", (event.sequence, payload))
            self.save(db, s)
        return s.cursor

    def status(self):
        with self.transaction() as db:
            s = self.load(db)
            return json.loads(self.encode(s))
