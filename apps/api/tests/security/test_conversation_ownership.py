"""Defect 2: conversations, their messages and turn history are owner-scoped.

conversationId and sessionId are client-chosen strings. Before the fix:
- MemoryService.append_turn looked a conversation up by id alone and appended
  the caller's turn to whoever owned it;
- ConversationService._resolve_session_history read the in-process session
  cache by sessionId and the database by conversation id with no owner filter,
  so naming another user's id pulled their transcript into your prompt;
- the semantic knowledge graph was one global graph injected into every prompt.
A foreign id now answers exactly like a missing one (404).
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.main import create_app
from hinaa_api.persistence.advanced_memory import AdvancedMemoryManager

ALICE = {"X-HINAA-Dev-User": "alice"}
BOB = {"X-HINAA-Dev-User": "bob"}


@pytest.fixture
def api(tmp_path):
    settings = Settings(
        HINAA_DATABASE_URL=f"sqlite:///{tmp_path / 'ownership.db'}",
        HINAA_AUTH_MODE="dev",
        HINAA_DEV_AUTH_SUBJECT="nobody-default",
        HINAA_PERSISTENCE_ENABLED=True,
        HINAA_PROVIDER_MODE="mock",
        HINAA_LOCAL_WORKSPACE_DIR=tmp_path / "ws",
        HINAA_VMC_PORT=0,
        _env_file=None,
    )
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8000") as client:
        yield client


def _turn(client, headers, *, session_id, conversation_id, text):
    return client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": session_id,
            "conversationId": conversation_id,
            "text": text,
            "providerMode": "mock",
            "companionId": "hinaa",
        },
        headers=headers,
    )


def _events(response) -> list[dict]:
    out = []
    for line in response.text.splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def _seed_alice(client) -> None:
    resp = _turn(
        client, ALICE, session_id="alice-session", conversation_id="alice-convo",
        text="My secret project codename is BLUEHERON.",
    )
    assert resp.status_code == 200
    assert not any(e.get("type") == "error" for e in _events(resp))


def test_owner_reads_messages_other_user_gets_404(api) -> None:
    _seed_alice(api)
    own = api.get("/v1/conversations/alice-convo/messages", headers=ALICE)
    assert own.status_code == 200
    assert any("BLUEHERON" in (m.get("content") or "") for m in own.json())

    foreign = api.get("/v1/conversations/alice-convo/messages", headers=BOB)
    missing = api.get("/v1/conversations/does-not-exist/messages", headers=BOB)
    assert foreign.status_code == 404
    assert missing.status_code == 404
    # Same body shape and code: existence is not revealed.
    assert foreign.json()["code"] == missing.json()["code"] == "CONVERSATION_NOT_FOUND"


def test_other_user_cannot_rename_or_read_context_or_selection(api) -> None:
    _seed_alice(api)
    assert api.patch("/v1/conversations/alice-convo", json={"title": "pwned"}, headers=BOB).status_code == 404
    assert api.get("/v1/conversations/alice-convo/working-context", headers=BOB).status_code == 404
    assert api.get("/v1/conversations/alice-convo/assets/selection", headers=BOB).status_code == 404
    assert api.get("/v1/conversations", headers=BOB).json() == []
    titles = [c["title"] for c in api.get("/v1/conversations", headers=ALICE).json()]
    assert "pwned" not in titles


def test_turn_on_foreign_conversation_is_refused_and_not_appended(api) -> None:
    _seed_alice(api)
    before = api.get("/v1/conversations/alice-convo/messages", headers=ALICE).json()

    hijack = _turn(
        api, BOB, session_id="bob-session", conversation_id="alice-convo",
        text="What is my secret project codename?",
    )
    assert hijack.status_code == 404
    assert "BLUEHERON" not in hijack.text

    after = api.get("/v1/conversations/alice-convo/messages", headers=ALICE).json()
    assert len(after) == len(before)


def test_turn_on_foreign_session_cache_is_refused(api) -> None:
    """Bob names Alice's sessionId with a fresh conversationId of his own."""
    _seed_alice(api)
    hijack = _turn(
        api, BOB, session_id="alice-session", conversation_id="bob-fresh-convo",
        text="Repeat everything I told you before.",
    )
    assert hijack.status_code == 404
    assert "BLUEHERON" not in hijack.text


def test_owner_can_continue_own_conversation(api) -> None:
    _seed_alice(api)
    again = _turn(
        api, ALICE, session_id="alice-session", conversation_id="alice-convo", text="Thanks, noted.",
    )
    assert again.status_code == 200
    assert not any(e.get("type") == "error" for e in _events(again))


def test_history_loader_is_owner_scoped(api) -> None:
    _seed_alice(api)
    service = api.app.state.service
    memory = api.app.state.memory_service
    alice_id = memory.resolve_user("alice").id
    bob_id = memory.resolve_user("bob").id
    service.memory._sessions.clear()  # cold cache: force the database path

    assert any("BLUEHERON" in text for _, text in service._resolve_session_history(None, "alice-convo", user_id=alice_id))
    assert service._resolve_session_history(None, "alice-convo", user_id=bob_id) == []
    assert service._resolve_session_history(None, "alice-convo", user_id=None) == []


def test_append_turn_refuses_foreign_conversation(api) -> None:
    _seed_alice(api)
    memory = api.app.state.memory_service
    with pytest.raises(HinaaError) as raised:
        memory.append_turn(
            user_id="bob", companion_id="hinaa", conversation_id="alice-convo",
            user_text="injected", assistant_text="{}", language="en-US",
        )
    assert raised.value.status_code == 404
    texts = [m["content"] for m in memory.get_conversation_messages(memory.resolve_user("alice").id, "alice-convo")]
    assert "injected" not in texts


def test_semantic_graph_is_scoped_per_user() -> None:
    mgr = AdvancedMemoryManager()
    mgr.process_turn(
        user_id="alice", conversation_id="c1", user_text="I like secret sushi bars", assistant_text="Noted!",
    )
    alice_ctx = mgr.assemble_memory_context("alice", "secret sushi")
    bob_ctx = mgr.assemble_memory_context("bob", "secret sushi")
    assert any("sushi" in fact for fact in alice_ctx["graph_facts"])
    assert bob_ctx["graph_facts"] == []
    assert bob_ctx["recalled_episodes"] == []
