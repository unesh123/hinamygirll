"""Hina recalls what the owner said by meaning, under the same consent as facts."""

from __future__ import annotations

import re

from hinaa_api.memory.embeddings import Embeddings
from hinaa_api.memory.sentences import split_sentences

TOPICS = [
    {"exam", "final", "finals", "test", "physics", "study", "studying"},
    {"momo", "momos", "eat", "food", "dinner", "hungry"},
    {"trip", "travel", "pokhara", "flight", "visit"},
]


class TopicEncoder:
    """A tiny semantic space: paraphrases about one topic land together."""

    identity = "unit-topic:v1"

    def __init__(self):
        self.calls = 0

    def encode(self, text, *, query=False):
        self.calls += 1
        words = set(re.findall(r"\w+", text.lower()))
        return [float(len(words & topic)) for topic in TOPICS] + [0.05]


def _owner(memory, name):
    memory.embeddings = Embeddings(TopicEncoder())
    return memory.ensure_user(name).id


def test_only_substantive_sentences_are_kept():
    text = "Hi! My physics final is on the 28th. ok\nI really want momo for dinner tonight."
    assert split_sentences(text) == ["My physics final is on the 28th.", "I really want momo for dinner tonight."]


def test_a_paraphrase_finds_what_was_said(client):
    memory = client.app.state.memory_service
    owner = _owner(memory, "sentence-recall")
    assert memory.sentences.capture(owner, "My physics final is on the 28th. I love momo for dinner.", "t1") == 2
    assert memory.sentences.capture(owner, "My physics final is on the 28th.", "t2") == 0  # already kept
    blocks = memory.retrieve(owner, "When is my exam happening?")["blocks"]
    said = [b for b in blocks if b.startswith("said:")]
    assert len(said) == 1 and "physics final" in said[0]
    food = [b for b in memory.retrieve(owner, "What should I eat?")["blocks"] if b.startswith("said:")]
    assert len(food) == 1 and "momo" in food[0]


def test_opt_out_and_private_input_are_never_kept(client):
    memory = client.app.state.memory_service
    owner = _owner(memory, "sentence-optout")
    assert memory.sentences.capture(owner, "Don't remember this: my physics final is on Friday.", "t") == 0
    assert memory.sentences.capture(owner, "My api key is private and it starts with sk test.", "t") == 0
    assert memory.sentences.count(owner) == 0


def test_disabled_owner_is_never_encoded(client):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("sentence-disabled").id
    memory.set_memory_enabled(owner, False)

    class Forbidden:
        def encode(self, *args, **kwargs):
            raise AssertionError("disabled owner reached the encoder")

    memory.embeddings = Forbidden()
    assert memory.sentences.capture(owner, "My physics final is on the 28th of December.", "t") == 0
    assert memory.retrieve(owner, "When is my exam happening?")["blocks"] == []


def test_forgetting_a_fact_and_deleting_all_remove_sentences(client):
    memory = client.app.state.memory_service
    owner = _owner(memory, "sentence-forget")
    memory.sentences.capture(owner, "My trip to Pokhara is next week with friends. My physics final is on the 28th.", "t")
    fact = memory.remember(owner, "Trip: Pokhara next week", explicit=True)
    memory.forget(owner, fact["id"])
    texts = [v["text"] for _, v in memory.layers.items(owner, "sentence")]
    assert texts == ["My physics final is on the 28th."]
    memory.delete_all_memories(owner)
    assert memory.sentences.count(owner) == 0


def test_older_vectors_are_reencoded_not_compared(client):
    memory = client.app.state.memory_service
    owner = _owner(memory, "sentence-reindex")
    memory.sentences.capture(owner, "My physics final is on the 28th.", "t")
    newer = TopicEncoder()
    newer.identity = "unit-topic:v2"
    memory.embeddings = Embeddings(newer)
    said = [b for b in memory.retrieve(owner, "When is my exam happening?")["blocks"] if b.startswith("said:")]
    assert len(said) == 1
    (_, value), = memory.layers.items(owner, "sentence")
    assert value["embedding"]["model"] == "unit-topic:v2"


def test_a_real_turn_is_remembered_by_meaning(client):
    memory = client.app.state.memory_service
    memory.embeddings = Embeddings(TopicEncoder())
    response = client.post("/v1/conversations/turns:stream", headers={"X-HINAA-Dev-User": "sentence-turn"},
                           json={"sessionId": "s1", "text": "Heads up, my physics final is on the 28th.",
                                 "providerMode": "mock"})
    assert response.status_code == 200
    owner = memory.ensure_user("sentence-turn").id
    blocks = memory.retrieve(owner, "When is my exam happening?")["blocks"]
    assert any(b.startswith("said:") and "physics final" in b for b in blocks), blocks
