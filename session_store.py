"""SQLite checkpoints for explicit, resumable conversation sessions."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import uuid
from programming import Program
from speaker_guard import assert_committed
from research import SCHEMA as RESEARCH_SCHEMA, seed, assign


class SessionConflict(RuntimeError):
    """Another runner has already committed the expected turn."""


@dataclass(frozen=True)
class Session:
    id: str
    model_a: str
    model_b: str
    seed: str
    next_turn: int
    program: Program | None = None


@dataclass(frozen=True)
class Turn:
    number: int
    slot: int
    text: str


class SessionStore:
    def __init__(self, path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    model_a TEXT NOT NULL,
                    model_b TEXT NOT NULL,
                    seed TEXT NOT NULL,
                    next_turn INTEGER NOT NULL DEFAULT 0 CHECK(next_turn >= 0)
                );
                CREATE TABLE IF NOT EXISTS programs (
                    session_id TEXT PRIMARY KEY REFERENCES sessions(id),
                    config TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS turns (
                    session_id TEXT NOT NULL REFERENCES sessions(id),
                    number INTEGER NOT NULL CHECK(number >= 0),
                    slot INTEGER NOT NULL CHECK(slot IN (0, 1) AND slot = number % 2),
                    text TEXT NOT NULL CHECK(length(trim(text)) > 0),
                    PRIMARY KEY(session_id, number)
                );
            """)
            db.executescript(RESEARCH_SCHEMA)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db

    def create(self, model_a, model_b, seed, program=None):
        if not all(isinstance(value, str) and value.strip()
                   for value in (model_a, model_b, seed)):
            raise ValueError("Both models and the initial topic are required")
        if program is not None and not isinstance(program, Program):
            raise ValueError("Expected a validated Program")
        session = Session(uuid.uuid4().hex, model_a.strip(), model_b.strip(), seed.strip(), 0, program)
        with self.connect() as db:
            db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?)",
                       (session.id, session.model_a, session.model_b, session.seed, 0))
            if program is not None:
                db.execute("INSERT INTO programs VALUES (?, ?)", (session.id, program.to_json()))
        return session

    @staticmethod
    def decode(row):
        return Session(*row[:5], Program.from_json(row[5]) if row[5] is not None else None)

    def snapshot(self, session_id, limit=10):
        if limit < 1:
            raise ValueError("History limit must be positive")
        with self.connect() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT sessions.*, programs.config FROM sessions LEFT JOIN programs ON sessions.id = programs.session_id WHERE sessions.id = ?", (session_id,)).fetchone()
            if row is None:
                raise KeyError(f"Unknown session: {session_id}")
            rows = db.execute(
                "SELECT number, slot, text FROM turns WHERE session_id = ? "
                "ORDER BY number DESC LIMIT ?", (session_id, limit)
            ).fetchall()
        return self.decode(row), [Turn(*row) for row in reversed(rows)]

    def research_topic(self,session):
        if session.program is None:return session.seed,None
        segment,fallback,offset=session.program.segment(session.next_turn)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if offset==0 or not db.execute("SELECT 1 FROM research_briefs WHERE session_id=? LIMIT 1",(session.id,)).fetchone():seed(db,session.id)
            return assign(db,session.id,segment,fallback,boundary=offset==0)

    def append(self, session_id, expected_turn, text):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Cannot checkpoint an empty reply")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE sessions SET next_turn = next_turn + 1 WHERE id = ? AND next_turn = ?",
                (session_id, expected_turn),
            ).rowcount
            if changed != 1:
                raise SessionConflict(f"Session {session_id} has advanced or no longer exists")
            config=db.execute("SELECT config FROM programs WHERE session_id=?",(session_id,)).fetchone()
            if config:
                program=Program.from_json(config[0])
                assert_committed(text.strip(),tuple(h.name for h in program.hosts),expected_turn%2)
            turn = Turn(expected_turn, expected_turn % 2, text.strip())
            db.execute("INSERT INTO turns VALUES (?, ?, ?, ?)",
                       (session_id, turn.number, turn.slot, turn.text))
        return turn

    def sessions(self):
        with self.connect() as db:
            return [self.decode(row) for row in db.execute(
                "SELECT sessions.*, programs.config FROM sessions LEFT JOIN programs "
                "ON sessions.id = programs.session_id ORDER BY sessions.rowid DESC"
            )]


    def turns_after(self, session_id, start=0, limit=100):
        """Read an ordered page of committed turns, including the start cursor."""
        if start < 0 or not 1 <= limit <= 1000:
            raise ValueError("Invalid turn page")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone() is None:
                raise KeyError(f"Unknown session: {session_id}")
            rows = db.execute(
                "SELECT number, slot, text FROM turns WHERE session_id = ? AND number >= ? "
                "ORDER BY number LIMIT ?", (session_id, start, limit)
            ).fetchall()
        return [Turn(*row) for row in rows]
