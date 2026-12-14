"""Headless conversation loop; the caller owns the worker and stop event."""
from dataclasses import dataclass
from threading import Event
from typing import Callable


@dataclass(frozen=True)
class Message:
    speaker: str
    text: str


def build_prompt(history, speaker, max_messages=10, max_chars=12000):
    """Bound the prompt, without duplicating the most recent message."""
    if max_messages < 1 or max_chars < 1:
        raise ValueError("Context limits must be positive")
    transcript = "\n".join(
        f"{message.speaker}: {message.text}"
        for message in history[-max_messages:]
    )
    return (
        "Continue the following conversation as " + speaker
        + ". Respond naturally, avoid repeating earlier turns, "
          "and output only your own next reply.\n\n"
        + transcript[-max_chars:] + "\n\n" + speaker + ":"
    )


def run_conversation(
    models: tuple[str, str],
    seed: str,
    stop: Event,
    generate: Callable[[str, str], str],
    on_message: Callable[[Message], None],
    speak: Callable[[str, str], None] | None = None,
    max_turns: int | None = None,
):
    """Alternate speakers until stopped or the optional turn limit is reached.

    Errors propagate to the owner. Stop is cooperative: a blocking generation
    or speech call must return before the worker can finish.
    """
    if len(models) != 2 or not all(model.strip() for model in models):
        raise ValueError("Two model selections are required")
    if not seed.strip():
        raise ValueError("Enter a conversation topic")
    if max_turns is not None and max_turns < 0:
        raise ValueError("Turn limit cannot be negative")
    history = [Message("User", seed.strip())]
    on_message(history[0])
    turns = 0
    while not stop.is_set() and (max_turns is None or turns < max_turns):
        slot = turns % 2
        speaker = f"Agent {'AB'[slot]} ({models[slot]})"
        reply = generate(models[slot], build_prompt(history, speaker))
        if stop.is_set():
            break
        if not isinstance(reply, str) or not reply.strip():
            raise ValueError("Model returned an empty reply")
        message = Message(speaker, reply.strip())
        history.append(message)
        # Only bounded recent context stays in the worker's memory.
        history = history[-10:]
        on_message(message)
        turns += 1
        if speak is not None and not stop.is_set():
            speak("AB"[slot], message.text)
    return turns
