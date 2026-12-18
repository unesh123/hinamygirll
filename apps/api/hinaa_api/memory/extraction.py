"""Bounded deterministic candidates from user assertions, never assistant/tool output."""

from __future__ import annotations
import re
from dataclasses import dataclass
from .session_memory import SessionMemory
from .durable import SENSITIVE


@dataclass(frozen=True)
class FactCandidate:
    content: str
    key: str
    category: str
    confidence: float
    value: str = ""
    evidence: str = ""


PATTERNS = (
    (r"\bmy name is\s+([^.!?;,]{2,70})", "identity:name", "User's name", "fact"),
    (r"\bi (?:now )?live in\s+([^.!?;,]{2,90})", "profile:location", "User lives in", "fact"),
    (
        r"\bmy (?:home|current) city is\s+([^.!?;,]{2,90})",
        "profile:location",
        "User lives in",
        "fact",
    ),
    (r"\bi work (?:as|in|on)\s+([^.!?;,]{2,90})", "profile:work", "User works as", "fact"),
    (r"\bi (?:now )?study\s+([^.!?;,]{2,90})", "profile:study", "User studies", "fact"),
    (
        r"\bmy favou?rite color is\s+([^.!?;,]{2,70})",
        "preference:color",
        "User's favorite color",
        "preference",
    ),
    (
        r"\bi prefer (?:the )?(dark|light) (?:mode|theme)\b",
        "preference:theme",
        "User prefers theme",
        "preference",
    ),
    (r"\bmy timezone is\s+([^.!?;,]{2,70})", "profile:timezone", "User's timezone", "fact"),
)
CASUAL = re.compile(
    r"^(?:hey|hi|hello|namaste|thanks?|thank you|ok(?:ay)?|good (?:morning|night)|how (?:are you|is (?:your|the) (?:day|afternoon|evening)(?: going)?(?: today)?)|what(?:'s| is| are you) (?:up|doing))[^a-z]*$",
    re.I,
)


def is_casual(text):
    return len(text) < 160 and bool(CASUAL.fullmatch(text.strip()))


def extract_candidates(text, *, _explicit=True):
    if (
        is_casual(text)
        or SENSITIVE.search(text)
        or re.search(r"(?i)\b(?:do not|don't|never) (?:remember|store|save)\b", text)
    ):
        return []
    candidates = []
    for pattern, key, label, category in PATTERNS:
        match = re.search(pattern, text, re.I)
        if match:
            value = re.sub(
                r"\s+(?:now|instead|from now on)$", "", match.group(1).strip(), flags=re.I
            )
            candidates.append(FactCandidate(label + ": " + value, key, category, 0.97))
    # Explicit 'my X is Y' facts are keyed by X for temporal replacement.
    match = re.search(r"(?i)\b(?:remember (?:that )?)?my ([a-z ]{2,35}) is ([^.!?;]{2,100})", text)
    if match and not candidates:
        candidates.append(
            FactCandidate(
                "User's " + match.group(1).strip() + ": " + match.group(2).strip(),
                "profile:" + match.group(1).strip().lower(),
                "fact",
                0.95,
            )
        )
    project = re.search(
        r"(?i)\b([A-Za-z0-9_]+)\s+project\s+uses\s+([A-Za-z0-9_]+)", text
    ) or re.search(
        r"(?i)\b([A-Za-z0-9_]+)\s+(?:stack|architecture|database|db)\s+(?:is|uses)\s+([A-Za-z0-9_]+)",
        text,
    )
    if project:
        name, stack = project.groups()
        candidates.append(
            FactCandidate(
                name + " project uses " + stack,
                "project:" + name.casefold() + ":stack",
                "project",
                0.95,
            )
        )
    temporary = SessionMemory(session_limit=1, turn_limit=1)
    temporary.learn_from_message("extract", text)
    for fact in temporary.learned_memories("extract"):
        label, _, value = fact.partition(":")
        value = value.strip()
        if not value:
            continue
        if "remember" in label.lower():
            if not _explicit:
                continue
            # Suppress only a duplicate of this clause, not a separate request
            # that happens to accompany another assertion in the same turn.
            clause = extract_candidates(value, _explicit=False)
            if clause and all(
                any(item.key == other.key and item.content == other.content for other in candidates)
                for item in clause
            ):
                continue
        if label.lower() == "user's name":
            key = "identity:name"
        elif "language" in label.lower():
            key = "preference:language"
        elif label.lower() in {"user likes", "user dislikes"}:
            topic = re.sub(r"(?i)\s+(?:now|anymore)$", "", value).strip().lower()
            key = "preference:interest:" + topic[:140]
        elif label.lower() == "user context":
            if any(item.key in {"profile:work", "profile:study"} for item in candidates):
                continue
            key = "profile:work"
        else:
            key = "fact:" + re.sub(r"[^a-z0-9]+", " ", value.lower())[:170]
        if any(item.key == key for item in candidates):
            continue
        category = (
            "preference" if ("like" in label.lower() or "language" in label.lower()) else "fact"
        )
        candidates.append(FactCandidate(fact, key, category, 0.9))
    return candidates[:8]
