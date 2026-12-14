"""Headless command-line entry point for durable local conversations."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from durable_chat import run_session
from ollama_api import OllamaError, chat_response
from session_store import SessionStore, SessionConflict


def nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("turn count cannot be negative")
    return number


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path,
                   default=Path.home() / ".ollama-forever-chat" / "sessions.sqlite3")
    sub = p.add_subparsers(dest="command", required=True)
    new = sub.add_parser("new", help="create a session and begin chatting")
    new.add_argument("--model-a", required=True)
    new.add_argument("--model-b", required=True)
    new.add_argument("--topic", required=True)
    new.add_argument("--turns", type=nonnegative)
    resume = sub.add_parser("resume", help="continue an existing session")
    resume.add_argument("session_id")
    resume.add_argument("--turns", type=nonnegative)
    sub.add_parser("list", help="list session IDs, model names and committed turn counts")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    session_id = None
    try:
        store = SessionStore(args.db)
        if args.command == "list":
            for session in store.sessions():
                print(json.dumps({
                    "session_id": session.id, "model_a": session.model_a,
                    "model_b": session.model_b, "turns": session.next_turn,
                }), flush=True)
            return 0
        if args.command == "new":
            session_id = store.create(args.model_a, args.model_b, args.topic).id
        else:
            session_id = args.session_id
            store.snapshot(session_id)
        # Metadata goes to stderr; stdout is machine-readable JSONL turns.
        print(f"Session: {session_id}", file=sys.stderr, flush=True)

        def emit(turn):
            print(json.dumps({"session_id": session_id, "turn": turn.number,
                              "agent": "AB"[turn.slot], "text": turn.text},
                             ensure_ascii=True), flush=True)

        run_session(store, session_id, chat_response, emit, max_turns=args.turns)
        return 0
    except KeyboardInterrupt:
        print("Stopped. Committed turns remain available for resume.", file=sys.stderr)
        return 130
    except (OllamaError, SessionConflict, sqlite3.Error, OSError, ValueError, KeyError) as exc:
        print(f"Session error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
