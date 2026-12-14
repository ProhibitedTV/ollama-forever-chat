"""Bounded retry policy for incomplete, uncommitted Ollama turns."""
from dataclasses import dataclass
from time import sleep
from ollama_api import RetryableOllamaError


@dataclass(frozen=True)
class RetryPolicy:
    retries: int = 3
    initial_delay: float = 2.0
    max_delay: float = 60.0

    def __post_init__(self):
        if self.retries < 0 or self.initial_delay <= 0 or self.max_delay < self.initial_delay:
            raise ValueError("Invalid retry policy")


def generate_with_retry(generate, model, messages, policy=RetryPolicy(),
                        on_retry=lambda attempt, delay, error: None, wait=sleep):
    """Retry only transient transport errors; never replay completed output.

    KeyboardInterrupt, invalid responses, callback failures and database errors
    propagate. No retries take place outside the generation boundary.
    """
    delay = policy.initial_delay
    for attempt in range(policy.retries + 1):
        try:
            return generate(model, messages)
        except RetryableOllamaError as exc:
            if attempt >= policy.retries:
                raise
            on_retry(attempt + 1, delay, exc)
            wait(delay)
            delay = min(delay * 2, policy.max_delay)
