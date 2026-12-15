"""Run a fixed durable session under an external process supervisor."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import sqlite3
import sys
import tempfile

from durable_chat import run_session
from speaker_guard import SpeakerViolation,DialogueLengthViolation
from ollama_api import OllamaError, RetryableOllamaError, stream_chat_response
from recovery import RetryPolicy, generate_with_retry
from session_store import SessionConflict, SessionStore

EX_TEMPFAIL = 75


class Health:
    """Atomic, content-free status snapshots, updated at turn boundaries."""
    def __init__(self, path, session_id):
        self.path = Path(path).expanduser()
        self.session_id = session_id
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, state, next_turn, **details):
        payload = {
            "schema": 1, "session_id": self.session_id, "pid": os.getpid(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "state": state, "next_turn": next_turn, **details,
        }
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                             dir=self.path.parent, delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(payload, handle, ensure_ascii=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def serve(store, session_id, health, emit, generate=stream_chat_response,
          policy=RetryPolicy(), wait=None, max_turns=None, caller_reply=None, playout_gate=None, research=False):
    """Run an existing session, returning a supervisor-friendly exit status.

    The database is authoritative if a process dies during a health update or
    output. The service never creates replacement sessions or retries a commit.
    """
    session, _ = store.snapshot(session_id)
    next_turn = session.next_turn
    health.write("starting", next_turn)

    def attempt(model, messages):
        health.write("generating", next_turn)
        return generate(model, messages)

    def retry(number, delay, error):
        health.write("retrying", next_turn, retry_number=number, retry_delay_seconds=delay)

    def with_retry(model, messages):
        kwargs = {} if wait is None else {"wait": wait}
        return generate_with_retry(attempt, model, messages, policy, retry, **kwargs)

    def committed(turn):
        nonlocal next_turn
        next_turn = turn.number + 1
        health.write("committed", next_turn)
        emit(turn)

    def finish(state, code, reason=None):
        # Re-read durable progress: a signal may arrive between commit and callback.
        current, _ = store.snapshot(session_id)
        details = {} if reason is None else {"reason": reason}
        health.write(state, current.next_turn, **details)
        return code

    def admit(session,stop):
        return playout_gate.admit(session,stop,lambda turn,cursor:health.write("buffered" if cursor is not None else "waiting_for_playout",turn,playout_cursor=cursor))

    try:
        run_session(store, session_id, with_retry, committed, max_turns=max_turns,
                    caller_reply=caller_reply,before_turn=admit if playout_gate is not None else None,
                    research_topic=store.research_topic if research else None)
        return finish("stopped", 0)
    except KeyboardInterrupt:
        return finish("stopped", 0, "signal")
    except RetryableOllamaError:
        return finish("degraded", EX_TEMPFAIL, "retry_exhausted")
    except DialogueLengthViolation:
        return finish("degraded", EX_TEMPFAIL, "dialogue_length_rejected")
    except SpeakerViolation:
        return finish("degraded", EX_TEMPFAIL, "speaker_format_rejected")
    except (OllamaError, SessionConflict, sqlite3.Error, OSError, ValueError, KeyError) as exc:
        return finish("failed", 1, type(exc).__name__)


def nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("value must be nonnegative")
    return number


def terminate(signum, frame):
    raise KeyboardInterrupt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--session", required=True, help="existing session ID")
    parser.add_argument("--health", type=Path, required=True, help="JSON health snapshot")
    parser.add_argument("--retries", type=nonnegative, default=3)
    parser.add_argument("--turns", type=nonnegative, help="optional finite rehearsal")
    parser.add_argument("--caller-port",type=int,help="Enable optional local caller summaries")
    parser.add_argument("--caller-moderator-model",help="Explicit local reply moderation model")
    parser.add_argument("--caller-voicemail",action="store_true",help="Read screened mailbox paraphrases before host reactions")
    parser.add_argument("--playout-journal",type=Path)
    parser.add_argument("--playout-queue",type=Path)
    parser.add_argument("--max-ahead-turns",type=int,default=12)
    parser.add_argument("--research",action="store_true",help="Use durable sourced programming briefs")
    args = parser.parse_args(argv)
    if (args.playout_journal is None)!=(args.playout_queue is None) or not 4<=args.max_ahead_turns<=100:
        parser.error("Generation gate requires journal and queue, with 4–100 maximum turns")
    if (args.caller_port is None)!=(args.caller_moderator_model is None):
        parser.error("Caller port and moderator model must be supplied together")
    if args.caller_voicemail and args.caller_port is None:
        parser.error("Voicemail requires a local caller port")
    # Never replace the conversation database with a status snapshot.
    if args.db.expanduser().resolve() == args.health.expanduser().resolve():
        parser.error("database and health paths must differ")
    previous = signal.signal(signal.SIGTERM, terminate)
    try:
        store = SessionStore(args.db)
        health = Health(args.health, args.session)

        def emit(turn):
            print(json.dumps({"session_id": args.session, "turn": turn.number,
                              "agent": "AB"[turn.slot], "text": turn.text},
                             ensure_ascii=True), flush=True)

        caller_reply=None
        if args.caller_port is not None:
            from caller_host_bridge import CallerSource, CallerBridge, LocalReply
            from autonomous_calls import OllamaModerator
            caller_reply=CallerBridge(CallerSource(os.environ.get("NIGHT_SIGNAL_HOST_KEY"),args.caller_port),
                                      LocalReply(),OllamaModerator(args.caller_moderator_model),voicemail=args.caller_voicemail)
        playout_gate=None
        if args.playout_journal is not None:
            from generation_gate import PlayoutGate
            playout_gate=PlayoutGate(args.playout_journal,args.playout_queue,args.session,args.max_ahead_turns)
        result = serve(store, args.session, health, emit,
                       policy=RetryPolicy(retries=args.retries), max_turns=args.turns,
                       caller_reply=caller_reply,playout_gate=playout_gate,research=args.research)
        print(f"Service exited with status {result}", file=sys.stderr, flush=True)
        return result
    except KeyboardInterrupt:
        return 0
    except (OllamaError, SessionConflict, sqlite3.Error, OSError, ValueError, KeyError) as exc:
        print(f"Service failed: {type(exc).__name__}", file=sys.stderr, flush=True)
        return 1
    finally:
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    sys.exit(main())
