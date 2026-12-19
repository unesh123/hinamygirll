"""Sentence memory: what the owner said, recalled by meaning.

Fact extraction keeps a few shapes ("my name is", "I live in"); most of what
people tell Hina fits none of them. Each substantive sentence from the owner's
own turns is kept with its embedding in the "sentence" memory layer, under the
same consent as facts: the memory switch, opt-out phrases ("don't remember
this"), private input such as keys and passwords, and delete-all. On recall the
query is compared with every kept sentence, so "when is my exam?" finds "My
physics final is on the 28th" without sharing a word with it.

Vectors from different models are never compared; a sentence stored under an
older model is re-encoded (a few per turn) and saved under the current one.
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import UTC, datetime

from sqlalchemy import func, select

from .embeddings import HASH_ID, Embeddings
from .extraction import SENSITIVE
from .identity import lookup_user
from .model_extraction import permitted

LAYER = "sentence"
MAX_SENTENCES = 800
MAX_PER_TURN = 8
MAX_REENCODE = 24
# Cosine needed to count as "about the same thing". Neural models put unrelated
# text around 0.7, the word-hash fallback around 0.
THRESHOLDS = {HASH_ID: 0.42}
DEFAULT_THRESHOLD = 0.82
_SPLIT = re.compile(r"(?<=[.!?।])\s+|\n+")
_WORD = re.compile(r"[\w\u0900-\u097F]+", re.UNICODE)


def split_sentences(text: str) -> list[str]:
    """Substantive sentences only: 4 to 60 words, no duplicates."""
    out: list[str] = []
    for part in _SPLIT.split(text or ""):
        sentence = " ".join(part.split()).strip(" -•*")
        words = _WORD.findall(sentence)
        if 4 <= len(words) <= 60 and len(sentence) <= 400 and sentence not in out:
            out.append(sentence)
    return out[:MAX_PER_TURN]


def sentence_key(sentence: str) -> str:
    norm = " ".join(_WORD.findall(sentence.casefold()))
    return "s_" + hashlib.sha256(norm.encode("utf-8")).hexdigest()[:32]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class SentenceMemory:
    def __init__(self, system):
        # The system, not its encoder: callers swap system.embeddings at runtime.
        self.system = system

    def _enabled_owner(self, user_id):
        with self.system._factory() as session:
            user = lookup_user(session, user_id)
            return user.id if user is not None and user.memory_enabled else None

    def count(self, user_id) -> int:
        from ..persistence.orm import MemoryLayerRecord

        with self.system._factory() as session:
            user = lookup_user(session, user_id)
            if user is None or not user.memory_enabled:
                return 0
            return session.scalar(select(func.count()).select_from(MemoryLayerRecord).where(
                MemoryLayerRecord.user_id == user.id, MemoryLayerRecord.layer == LAYER,
                MemoryLayerRecord.deleted_at.is_(None))) or 0

    def capture(self, user_id, text: str, source: str = "") -> int:
        """Keep the owner's substantive sentences. Returns how many were new."""
        if not user_id or not permitted(text) or SENSITIVE.search(text):
            return 0
        sentences = split_sentences(text)
        if not sentences or self._enabled_owner(user_id) is None:
            return 0  # no encoding for a disabled or unknown owner
        existing = {key for key, _ in self.system.layers.items(user_id, LAYER)}
        stored = 0
        for sentence in sentences:
            key = sentence_key(sentence)
            if key in existing:
                continue
            record = self.system.embeddings.encode(sentence)
            value = {"text": sentence, "at": datetime.now(UTC).isoformat(), "source": (source or "")[:80],
                     "embedding": record}
            if self.system.layers.put(user_id, LAYER, key, value) is not None:
                stored += 1
                existing.add(key)
        if len(existing) > MAX_SENTENCES:
            self.prune(user_id)
        return stored

    def prune(self, user_id, keep: int = MAX_SENTENCES) -> int:
        items = self.system.layers.items(user_id, LAYER)  # oldest first
        extra = items[: max(0, len(items) - keep)]
        for key, _ in extra:
            self.system.layers.delete(user_id, LAYER, key)
        return len(extra)

    def recall(self, user_id, query: str, query_record: dict, limit: int = 3) -> list[tuple[float, str, dict]]:
        """(similarity, key, value) for sentences about the same thing as the query, best first."""
        items = self.system.layers.items(user_id, LAYER)
        if not items:
            return []
        model = query_record["model"]
        threshold = THRESHOLDS.get(model, DEFAULT_THRESHOLD)
        said_now = {sentence_key(s) for s in split_sentences(query)} | {sentence_key(query)}
        hits = []
        reencoded = 0
        for key, value in reversed(items):  # newest first, so re-encoding favours recent speech
            if key in said_now or not isinstance(value, dict) or not value.get("text"):
                continue
            record = Embeddings.read(value.get("embedding"))
            if record is None or record["model"] != model:
                if reencoded >= MAX_REENCODE:
                    continue
                reencoded += 1
                record = self.system.embeddings.encode(value["text"])
                if record["model"] != model:
                    continue
                if model != HASH_ID:
                    self.system.layers.put(user_id, LAYER, key, {**value, "embedding": record})
            similarity = _cosine(query_record["vector"], record["vector"])
            if similarity >= threshold:
                hits.append((similarity, key, value))
        hits.sort(key=lambda hit: hit[0], reverse=True)
        return hits[:limit]

    def forget_matching(self, user_id, content: str) -> int:
        """When a fact is forgotten, the sentences that stated it go too."""
        _, sep, tail = (content or "").partition(":")
        basis = tail if sep and tail.strip() else (content or "")  # "User's name: Hemika" -> "Hemika"
        words = set(_WORD.findall(basis.casefold()))
        if not words:
            return 0
        removed = 0
        for key, value in self.system.layers.items(user_id, LAYER):
            said = set(_WORD.findall(str(value.get("text", "")).casefold()))
            if said and len(words & said) / len(words) >= 0.6:
                self.system.layers.delete(user_id, LAYER, key)
                removed += 1
        return removed
