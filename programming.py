"""Immutable, validated show configuration and deterministic segment selection."""
from dataclasses import dataclass, asdict
import json


def clean(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} must be nonempty text of at most {limit} characters")
    return value.strip()


@dataclass(frozen=True)
class Host:
    name: str
    persona: str

    def __post_init__(self):
        object.__setattr__(self, "name", clean(self.name, "host name", 60))
        object.__setattr__(self, "persona", clean(self.persona, "persona", 1500))


@dataclass(frozen=True)
class Program:
    hosts: tuple[Host, Host]
    topics: tuple[str, ...]
    turns_per_topic: int = 8
    format: str = "discussion"

    def __post_init__(self):
        if len(self.hosts) != 2 or not all(isinstance(h, Host) for h in self.hosts):
            raise ValueError("Exactly two hosts are required")
        if self.hosts[0].name.casefold() == self.hosts[1].name.casefold():
            raise ValueError("Host names must be distinct")
        if not isinstance(self.topics, (list, tuple)) or not 1 <= len(self.topics) <= 100:
            raise ValueError("Provide 1–100 topics")
        topics = tuple(clean(t, "topic", 1000) for t in self.topics)
        object.__setattr__(self, "topics", topics)
        object.__setattr__(self, "hosts", tuple(self.hosts))
        if type(self.turns_per_topic) is not int or not 2 <= self.turns_per_topic <= 1000:
            raise ValueError("turns_per_topic must be an integer from 2 to 1000")
        if self.format not in ("discussion", "debate", "interview"):
            raise ValueError("Unknown program format")

    def segment(self, turn):
        if turn < 0:
            raise ValueError("Turn must be nonnegative")
        segment = turn // self.turns_per_topic
        return segment, self.topics[segment % len(self.topics)], turn % self.turns_per_topic

    def to_json(self):
        return json.dumps(asdict(self), ensure_ascii=True)

    @classmethod
    def from_json(cls, source):
        try:
            data = json.loads(source)
            if not isinstance(data, dict) or not isinstance(data.get("hosts"), list):
                raise ValueError("Expected a program object and host list")
            data["hosts"] = tuple(Host(**host) for host in data["hosts"])
            return cls(**data)
        except (TypeError, KeyError, ValueError) as exc:
            raise ValueError(f"Invalid program configuration: {exc}") from exc
