"""Headless command-line entry point for durable local conversations."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from durable_chat import run_session
from ollama_api import OllamaError, stream_chat_response
from recovery import RetryPolicy, generate_with_retry
from session_store import SessionStore, SessionConflict
from programming import Program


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
    new.add_argument("--program", type=Path, help="optional immutable JSON show configuration")
    new.add_argument("--turns", type=nonnegative)
    resume = sub.add_parser("resume", help="continue an existing session")
    resume.add_argument("session_id")
    resume.add_argument("--turns", type=nonnegative)
    for command in (new, resume):
        command.add_argument("--retries", type=nonnegative, default=3,
                             help="transient retries per turn (default: 3)")
        command.add_argument("--preview", action="store_true",
                             help="show provisional streamed text on stderr")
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
            program = Program.from_json(args.program.read_text(encoding="utf-8")) if args.program else None
            session_id = store.create(args.model_a, args.model_b, args.topic, program).id
        else:
            session_id = args.session_id
            store.snapshot(session_id)
        # Metadata goes to stderr; stdout is machine-readable JSONL turns.
        print(f"Session: {session_id}", file=sys.stderr, flush=True)

        def emit(turn):
            print(json.dumps({"session_id": session_id, "turn": turn.number,
                              "agent": "AB"[turn.slot], "text": turn.text},
                             ensure_ascii=True), flush=True)

        policy = RetryPolicy(retries=args.retries)

        def attempt(model, messages):
            if args.preview:
                print("\n[Provisional reply]", file=sys.stderr, flush=True)
            def preview(chunk):
                if args.preview:
                    print(chunk, end="", file=sys.stderr, flush=True)
            try:
                return stream_chat_response(model, messages, preview)
            finally:
                if args.preview:
                    print(file=sys.stderr, flush=True)

        def retry(number, delay, error):
            print(f"Uncommitted attempt discarded: {error}; retry {number} in {delay:g}s",
                  file=sys.stderr, flush=True)

        def generate(model, messages):
            return generate_with_retry(attempt, model, messages, policy, retry)

        run_session(store, session_id, generate, emit, max_turns=args.turns)
        return 0
    except KeyboardInterrupt:
        print("Stopped. Committed turns remain available for resume.", file=sys.stderr)
        return 130
    except (OllamaError, SessionConflict, sqlite3.Error, OSError, ValueError, KeyError) as exc:
        print(f"Session error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
