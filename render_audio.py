"""Render a finite page of committed turns into local WAV files."""
import argparse
import json
from pathlib import Path
import sys

from audio_spool import AudioProfile, AudioSpool, produce_page
from qwen_voice import QwenVoice
from session_store import SessionStore


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", required=True, help="local/cached Qwen3-TTS CustomVoice model")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--language", default="English")
    parser.add_argument("--voice-a", required=True)
    parser.add_argument("--voice-b", required=True)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args(argv)
    try:
        store = SessionStore(args.db)
        store.snapshot(args.session)
        synth = QwenVoice(args.model, args.device, args.language)
        profile = AudioProfile(synth.identity, args.voice_a, args.voice_b)
        spool = AudioSpool(args.output, args.session, profile)
        cursor = produce_page(store, args.session, spool, synth,
                              lambda event: print(json.dumps(event), flush=True),
                              start=args.start, limit=args.limit)
        print(f"Next audio cursor: {cursor}", file=sys.stderr)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"Audio rendering failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
