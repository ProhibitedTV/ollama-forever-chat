"""Reject scripted multi-speaker output before committing or synthesizing it."""
import re
import unicodedata


class SpeakerViolation(ValueError):
    """Model output does not represent one spoken contribution."""


def names(hosts,slot):
    own=hosts[slot]
    return (own,own.split()[0],f"Host {'AB'[slot]}",f"Agent {'AB'[slot]}",f"Speaker {slot+1}")


def pattern(labels):
    return "|".join(re.escape(x) for x in sorted(set(labels),key=len,reverse=True))


def single_speaker(text,hosts,slot):
    """Allow ordinary direct address, but not role labels or scripted turns.

    Strip at most one explicit own-speaker prefix. Reject the whole response
    if any remaining recognizable label occurs, including inline Markdown.
    This is a deterministic format guard, not semantic speaker attribution.
    """
    if not isinstance(text,str) or not text.strip() or len(text)>12000:
        raise SpeakerViolation("Invalid dialogue")
    normalized=unicodedata.normalize("NFKC",text)
    if any(unicodedata.category(ch).startswith("C") and ch not in "\n\r\t" for ch in normalized):
        raise SpeakerViolation("Control characters in dialogue")
    own=pattern(names(hosts,slot))
    all_names=pattern((*names(hosts,slot),*names(hosts,1-slot),"Narrator","Assistant","User","System","Caller","Host","Co-host"))
    # Handle labels both inside and outside bold/italic markers and brackets.
    marker=r"[*_~\x60]*"
    suffix=r"\s*"+marker+r"\s*[\]\)]?\s*"+marker+r"\s*(?:\([^()\r\n]{1,60}\)\s*)?(?::|[–—]|-(?=\s))"+marker+r"\s*"
    prefix=r"^\s*(?:[-•]\s+)?"+marker+r"[\[\(]?\s*(?:"+own+r")"+suffix
    value=re.sub(prefix,"",normalized,count=1,flags=re.I).strip()
    label=r"(?<![\w])"+marker+r"[\[\(]?\s*(?:"+all_names+r")"+suffix
    # Role tokens and script wrappers are never spoken dialogue.
    if (not value or re.search(label,value,re.I)
            or re.search(r"<\|[^>]{1,80}\|>|</?(?:assistant|user|system|think|dialogue|speaker)\b",value,re.I)
            or re.match(r"^\s*(?:\x60{3}|[\[{])",value)
            or re.search(r"(?im)^\s*[\[\(](?:"+all_names+r")\s*[\]\)]",value)
            or re.search(r"(?im)^\s*"+marker+r"(?:"+all_names+r")"+marker+r"\s*$",value)):
        raise SpeakerViolation("Multiple speakers or scripted dialogue")
    return value


MAX_SPOKEN_WORDS=90
MAX_SPOKEN_CHARS=1200


class DialogueLengthViolation(SpeakerViolation):
    """The response exceeds the station's per-turn speech budget."""


def word_count(text):
    # Also count punctuation-separated words to avoid a whitespace-only bypass.
    return max(len(text.split()),len(re.findall(r"[^\W_]+(?:['’\-][^\W_]+)*",text)))


def bounded_speech(text,hosts,slot):
    value=single_speaker(text,hosts,slot)
    if word_count(value)>MAX_SPOKEN_WORDS or len(value)>MAX_SPOKEN_CHARS:
        raise DialogueLengthViolation("Dialogue exceeds 90 words or 1200 characters")
    return value


def assert_committed(text,hosts,slot):
    """Already committed text must be clean, not silently rewritten."""
    if bounded_speech(text,hosts,slot)!=text.strip():
        raise SpeakerViolation("Committed dialogue contains a speaker prefix")
