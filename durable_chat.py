"""Resumable structured Ollama chat, independent of the GUI and audio."""
from threading import Event


def structured_messages(session, history, max_chars=12000):
    if max_chars < 1:
        raise ValueError("Context budget must be positive")
    slot = session.next_turn % 2
    speaker, partner = ("A", "B") if slot == 0 else ("B", "A")
    seed = session.seed[:min(4000, max_chars)]
    messages = [{
        "role": "system",
        "content": f"You are Agent {speaker} in a conversation with Agent {partner}. "
                   "Discuss the user's topic naturally, add new ideas, avoid repeating "
                   "earlier replies, and speak only for yourself.",
    }, {"role": "user", "content": "Topic: " + seed}]
    remaining = max_chars - len(seed)
    recent = []
    for turn in reversed(history):
        if remaining <= 0:
            break
        own = turn.slot == slot
        label = "" if own else f"Agent {partner}: "
        if remaining <= len(label):
            break
        content = label + turn.text[-(remaining - len(label)):]
        recent.append({"role": "assistant" if own else "user", "content": content})
        remaining -= len(content)
    messages.extend(reversed(recent))
    return messages


def run_session(store, session_id, generate, on_turn, stop=None, max_turns=None):
    """Commit each completed reply before notifying the caller.

    A crash during inference may regenerate an uncommitted reply on resume.
    A competing writer is rejected rather than silently duplicating a turn.
    """
    if max_turns is not None and max_turns < 0:
        raise ValueError("Turn limit cannot be negative")
    stop = stop if stop is not None else Event()
    completed = 0
    while not stop.is_set() and (max_turns is None or completed < max_turns):
        session, history = store.snapshot(session_id)
        model = (session.model_a, session.model_b)[session.next_turn % 2]
        text = generate(model, structured_messages(session, history))
        if stop.is_set():
            break
        turn = store.append(session_id, session.next_turn, text)
        completed += 1
        on_turn(turn)
    return completed
