from __future__ import annotations
import json
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.schema import CreateTable
from hinaa_api.memory.migrations import upgrade_memory
from hinaa_api.persistence.orm import User, ExplicitMemory
from hinaa_api.models import ToolRequest


def turn(client, text, conversation="memory-test"):
    response = client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": conversation,
            "text": text,
            "providerMode": "mock",
            "responseMode": "conversation",
        },
    )
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines() if line]


def test_owner_isolation_for_facts_edits_delete_export_and_undo(client):
    events = turn(client, "My name is Amethyst.")
    notice = next(event for event in events if event["type"] == "memory.created")
    memory_id = notice["id"]
    event_id = notice["eventId"]
    other = {"X-HINAA-Dev-User": "other-memory-owner"}
    assert client.get("/v1/privacy/memories", headers=other).json()["memories"] == []
    assert (
        client.put(
            "/v1/privacy/memories/" + memory_id,
            headers=other,
            json={"content": "Foreign overwrite"},
        ).status_code
        == 404
    )
    assert client.delete("/v1/privacy/memories/" + memory_id, headers=other).status_code == 404
    assert (
        client.post("/v1/privacy/memory-receipts/" + event_id + "/undo", headers=other).status_code
        == 404
    )
    assert "Amethyst" not in json.dumps(client.get("/v1/privacy/export", headers=other).json())
    assert client.get("/v1/privacy/memory-receipts/" + event_id, headers=other).json() == {
        "active": False
    }


def test_dedupe_receipt_and_undo_restores_prior_fact(client):
    first = turn(client, "I live in Willowford.", "one")
    second = turn(client, "I live in Brookmere.", "two")
    notices = [event for event in second if event["type"] == "memory.created"]
    assert len(notices) == 1
    duplicate = turn(client, "I live in Brookmere.", "three")
    assert not [event for event in duplicate if event["type"] == "memory.created"]
    receipt = notices[0]
    assert (
        client.post("/v1/privacy/memory-receipts/" + receipt["eventId"] + "/undo").status_code
        == 200
    )
    rows = client.get("/v1/privacy/memories").json()["memories"]
    assert any("Willowford" in row["content"] for row in rows)
    assert not any("Brookmere" in row["content"] for row in rows)


def test_hybrid_components_budget_and_casual_skip(client, monkeypatch):
    turn(client, "I live in Willowford.")
    system = client.app.state.memory_service
    owner = client.get("/v1/workspace/identity").json()["userId"]
    result = system.retrieve(owner, "Where do I live in Willowford?", token_budget=200)
    assert result["results"] and result["tokensUsed"] <= 200
    assert all(key in result["results"][0] for key in ("embedding", "keyword", "recency"))
    assert system.retrieve(owner, "Where do I live?", token_budget=1)["blocks"] == []
    monkeypatch.setattr(
        system, "_rows", lambda *args, **kwargs: pytest.fail("Casual retrieval touched SQL")
    )
    assert system.retrieve(owner, "How is your afternoon going today?")["skipped"] is True


def test_disabled_memory_and_sensitive_text_are_not_saved(client):
    # Use the facade toggle to avoid assumptions about old route aliases.
    system = client.app.state.memory_service
    owner = client.get("/v1/workspace/identity").json()["userId"]
    system.set_memory_enabled(owner, False)
    turn(client, "My name is Amethyst.")
    assert system.list_memories(owner) == []
    system.set_memory_enabled(owner, True)
    turn(client, "Remember my password is unsafe-example-value.")
    assert system.list_memories(owner) == []


def test_additive_upgrade_preserves_old_row_and_owner(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "legacy.db"))
    User.__table__.create(engine)
    sql = str(CreateTable(ExplicitMemory.__table__).compile(engine))
    sql = "\n".join(
        line
        for line in sql.splitlines()
        if not any(name in line for name in ("confidence", "fact_key", "embedding_json"))
    )
    with engine.begin() as connection:
        connection.execute(text(sql))
        connection.execute(
            User.__table__.insert().values(id="legacy-user", auth_subject="legacy-owner")
        )
        connection.execute(
            text("""INSERT INTO explicit_memories
            (id,user_id,content,normalized_hash,category,scope,status,consent_state)
            VALUES ('legacy-memory','legacy-user','Keep original fact','original-hash',
                    'fact','user_global','approved','explicit')""")
        )
    upgrade_memory(engine)
    upgrade_memory(engine)
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT id,user_id,content,status,confidence FROM explicit_memories")
        ).one()
        assert tuple(row) == ("legacy-memory", "legacy-user", "Keep original fact", "approved", 1.0)
    engine.dispose()


def test_legacy_catalog_ignores_spoofed_owner_headers_and_body(client):
    created = client.post(
        "/api/memory/items",
        headers={"X-Tenant-ID": "victim", "X-User-ID": "victim"},
        json={"content": "Private owner canary", "tenant_id": "victim", "user_id": "victim"},
    )
    assert created.status_code == 201, created.text
    item = created.json()
    other = {"X-HINAA-Dev-User": "catalog-other", "X-Tenant-ID": item["tenant_id"]}
    assert client.get("/api/memory/items", headers=other).json()["items"] == []
    assert client.get("/api/memory/items/" + item["id"], headers=other).status_code == 404


def test_free_search_executes_without_approval_and_never_calls_paid_provider(client, monkeypatch):
    from hinaa_api.tools import browser
    from tests.test_p1e_chat_loop import OneToolModel, run_chat

    calls = []

    async def free(query, count=20):
        calls.append(query)
        return {"provider": "free-fixture", "sources": []}

    async def paid(*args, **kwargs):
        pytest.fail("Free provider mode called a paid provider")

    monkeypatch.setattr(browser, "_legacy_search", free)
    monkeypatch.setattr(browser, "search_bright_data_serp", paid)
    monkeypatch.setattr(client.app.state.settings, "web_search_provider", "free")
    monkeypatch.setattr(
        client.app.state.service.router,
        "mock_llm",
        OneToolModel("web_search", {"query": "memory architecture"}),
    )
    run_id, events = run_chat(client, text="/agent search the web for memory architecture")
    assert client.get("/v1/runs/" + run_id).json()["status"] == "succeeded", [
        event.get("event", {}).get("payload")
        for event in events
        if event.get("event", {}).get("type") == "error"
    ]
    assert len(calls) == 1
    assert not [
        event for event in events if event.get("event", {}).get("type") == "approval.requested"
    ]


@pytest.mark.parametrize("provider", ["bright_data", "exa", "youcom"])
def test_paid_search_stays_behind_approval(settings, provider):
    from hinaa_api.agent.tool_execution import classify
    from hinaa_api.runs.approvals import requires_server_approval
    from hinaa_api.tools.registry import registry

    settings.web_search_provider = provider
    assert classify("web_search", {"query": "test"}, settings)[0] == "paid"
    assert requires_server_approval(registry.get_tool("web_search"), settings) is True


def test_agent_prefix_keeps_negated_search_blocked(client, monkeypatch):
    from tests.test_p1e_chat_loop import OneToolModel, run_chat
    from hinaa_api.tools import browser

    async def forbidden(*args, **kwargs):
        pytest.fail("Negated search executed")

    monkeypatch.setattr(browser, "_legacy_search", forbidden)
    monkeypatch.setattr(client.app.state.settings, "web_search_provider", "free")
    monkeypatch.setattr(
        client.app.state.service.router,
        "mock_llm",
        OneToolModel("web_search", {"query": "memory architecture"}),
    )
    run_id, events = run_chat(client, text="/agent do not search the web for memory architecture")
    assert client.get("/v1/runs/" + run_id).json()["status"] == "failed"
    assert any(event.get("event", {}).get("type") == "error" for event in events)


def test_auth_subject_cannot_alias_another_users_primary_key(client):
    system = client.app.state.memory_service
    first = system.ensure_user("first-owner")
    second = system.ensure_user(first.id)
    assert first.id != second.id
    system.remember(first.id, "Private first-owner fact")
    system.remember(second.id, "Private second-owner fact")
    system.layers.put(first.id, "project", "same-key", {"canary": "first"})
    system.layers.put(second.id, "project", "same-key", {"canary": "second"})
    assert system.layers.get(first.id, "project", "same-key") == {"canary": "first"}
    assert system.layers.get(second.id, "project", "same-key") == {"canary": "second"}
    assert [row.content for row in system._rows(first.id)] == ["Private first-owner fact"]
    assert [row.content for row in system._rows(second.id)] == ["Private second-owner fact"]


def test_forgetting_removes_linked_episodes_from_memory_export(client):
    turn(client, "I live in Willowford.")
    memory = next(
        row
        for row in client.get("/v1/privacy/memories").json()["memories"]
        if "Willowford" in row["content"]
    )
    assert client.delete("/v1/privacy/memories/" + memory["id"]).status_code == 200
    assert "Willowford" not in json.dumps(client.get("/v1/privacy/export").json())


def test_old_undo_receipt_cannot_remove_a_manually_edited_memory(client):
    event = next(
        event
        for event in turn(client, "I live in Willowford.")
        if event["type"] == "memory.created"
    )
    assert (
        client.put(
            "/v1/privacy/memories/" + event["id"], json={"content": "User lives in: Brookmere"}
        ).status_code
        == 200
    )
    assert client.get("/v1/privacy/memory-receipts/" + event["eventId"]).json() == {"active": False}
    assert (
        client.post("/v1/privacy/memory-receipts/" + event["eventId"] + "/undo").status_code == 409
    )
    assert any(
        "Brookmere" in row["content"]
        for row in client.get("/v1/privacy/memories").json()["memories"]
    )


def test_account_deletion_purges_all_new_layer_rows(client):
    from sqlalchemy import select, func
    from hinaa_api.persistence.orm import MemoryLayerRecord

    turn(client, "My name is Amethyst.")
    system = client.app.state.memory_service
    owner = client.get("/v1/workspace/identity").json()["userId"]
    with system._factory() as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(MemoryLayerRecord)
                .where(MemoryLayerRecord.user_id == owner)
            )
            > 0
        )
    assert client.delete("/v1/privacy/account").status_code == 200
    with system._factory() as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(MemoryLayerRecord)
                .where(MemoryLayerRecord.user_id == owner)
            )
            == 0
        )


def test_owner_saving_an_edited_pending_memory_explicitly_approves_it(client):
    system = client.app.state.memory_service
    owner = client.get("/v1/workspace/identity").json()["userId"]
    pending = system.remember(owner, "User prefers tea", explicit=False)
    assert pending["status"] == "pending"
    response = client.put(
        "/v1/privacy/memories/" + pending["id"], json={"content": "User prefers green tea"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["consentState"] == "explicit"


def test_model_candidates_do_not_create_approved_personal_facts(client, monkeypatch):
    from hinaa_api.providers.mock import MockLLMProvider
    from hinaa_api.providers.base import ProviderResult
    from hinaa_api.models import MemoryCandidate
    from hinaa_api.prompts import build_plan_from_text

    class Model(MockLLMProvider):
        async def create_plan(self, text, companion_id, language, history, prompt=None):
            plan = build_plan_from_text(
                text="Here is a general explanation.",
                companion_id=companion_id,
                language=language,
                depth="conversational",
            )
            plan.memoryCandidates = [
                MemoryCandidate(
                    content="User prefers fabricated canary",
                    category="preference",
                    requiresConfirmation=True,
                )
            ]
            return ProviderResult(plan, self.id, 1)

    monkeypatch.setattr(client.app.state.service.router, "mock_llm", Model())
    events = turn(client, "Explain memory retrieval basics.")
    assert client.get("/v1/privacy/memories").json()["memories"] == []
    assert (
        next(event["plan"] for event in events if event["type"] == "plan")["memoryCandidates"] == []
    )


def test_legacy_deleted_fact_does_not_return_through_new_extraction(client):
    system = client.app.state.memory_service
    owner = client.get("/v1/workspace/identity").json()["userId"]
    old = system.remember(owner, "Asked to remember: I live in Willowford")
    system.forget(owner, old["id"])
    turn(client, "I live in Willowford.", "reprocess-legacy-source")
    assert system.list_memories(owner) == []


def test_explicit_prefix_does_not_leave_shadow_facts_after_update(client):
    turn(client, "Remember that my name is Amethyst.", "initial-name")
    turn(client, "My name is Citrine.", "new-name")
    rows = client.get("/v1/privacy/memories").json()["memories"]
    assert len(rows) == 1, rows
    assert rows[0]["content"] == "User's name: Citrine"


def test_cognitive_automatic_memory_cannot_restore_deleted_facts(client):
    from hinaa_api.memory.working import WorkingContext
    from hinaa_api.errors import HinaaError

    system = client.app.state.memory_service
    owner = client.get("/v1/workspace/identity").json()["userId"]
    row = system.remember(owner, "User prefers tea")
    system.forget(owner, row["id"])
    view = WorkingContext(system, owner)
    with pytest.raises(HinaaError, match="not automatically restored"):
        view.remember(owner, "User prefers tea")


def test_anonymous_turn_never_receives_the_dev_owners_private_memory(client, monkeypatch):
    from scripts.eval_p1f_memory import make_echo_model

    system = client.app.state.memory_service
    default = system.ensure_user(client.app.state.settings.dev_auth_subject)
    system.remember(default.id, "Private dev owner canary")
    model = make_echo_model()
    monkeypatch.setattr(client.app.state.service.router, "mock_llm", model)
    response = client.post(
        "/v1/conversations/turns:stream",
        headers={"Host": "public.example", "CF-Ray": "offline-public-test"},
        json={
            "text": "Explain personal memory in detail.",
            "sessionId": "anonymous-memory",
            "providerMode": "mock",
        },
    )
    assert response.status_code == 200, response.text
    assert "Private dev owner canary" not in model.prompts[-1]


@pytest.mark.parametrize("provider", ["bright_data", "exa", "youcom"])
def test_automatic_prefetch_cannot_bypass_paid_search_approval(client, monkeypatch, provider):
    import asyncio
    from hinaa_api.tools import browser
    from hinaa_api.tools.search_policy import PaidSearchApprovalRequired

    async def forbidden(*args, **kwargs):
        pytest.fail("Automatic grounding spent paid search credits")

    service = client.app.state.service
    monkeypatch.setattr(service.settings, "web_search_provider", provider)
    monkeypatch.setattr(browser, "search_web", forbidden)
    with pytest.raises(PaidSearchApprovalRequired) as failure:
        asyncio.run(service._prefetch_web_search({"query": "current architecture"}))
    assert failure.value.status_code == 409


def test_free_prefetch_uses_the_same_settings_snapshot(client, monkeypatch):
    import asyncio
    from hinaa_api.tools import browser
    from hinaa_api.tools.search_policy import active_tool_settings

    service = client.app.state.service
    monkeypatch.setattr(service.settings, "web_search_provider", "free")

    async def free(query, count=20):
        assert active_tool_settings.get() is service.settings
        return {"sources": [{"title": query}], "provider": "free-fixture"}

    monkeypatch.setattr(browser, "_legacy_search", free)
    result = asyncio.run(service._prefetch_web_search({"query": "architecture"}))
    assert result["provider"] == "free-fixture"
    assert active_tool_settings.get() is None


@pytest.mark.parametrize("provider", ["bright_data", "exa", "youcom"])
def test_ordinary_paid_search_waits_then_executes_once_after_owner_approval(
    client, monkeypatch, provider
):
    from tests.test_p1e_chat_loop import OneToolModel, wait_status
    from hinaa_api.tools.registry import registry

    calls = []

    async def search(arguments):
        calls.append(arguments)
        return {
            "sources": [{"title": "Offline approved search receipt", "url": "https://example.org"}]
        }

    monkeypatch.setattr(client.app.state.settings, "web_search_provider", provider)
    monkeypatch.setattr(client.app.state.settings, "agent_tool_cost_bounds", {"web_search": 0.01})
    monkeypatch.setattr(
        client.app.state.service.router,
        "mock_llm",
        OneToolModel("web_search", {"query": "memory architecture"}),
    )
    monkeypatch.setitem(registry._handlers, "web_search", search)
    response = client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": "ordinary-paid-search",
            "text": "Search the web for memory architecture",
            "providerMode": "mock",
            "responseMode": "conversation",
        },
    )
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.splitlines() if line]
    run_id = next(event["runId"] for event in events if event["type"] == "run.started")
    assert calls == []
    assert client.get("/v1/runs/" + run_id).json()["status"] == "waiting_approval"
    assert any(event.get("event", {}).get("type") == "approval.requested" for event in events)
    pending = client.get("/v1/runs/" + run_id + "/chat").json()["pending"]
    approved = client.post(
        "/v1/runs/" + run_id + "/approve", json={"approvalId": pending["approvalId"]}
    )
    assert approved.status_code == 200, approved.text
    try:
        wait_status(client, run_id, "succeeded")
    except AssertionError:
        owner = client.get("/v1/runs/" + run_id).json()["ownerId"]
        failures = [event.payload for event in client.app.state.run_store.events(owner, run_id, 0)
                    if event.type == "error"]
        pytest.fail(str(failures))
    assert len(calls) == 1


def test_paid_search_on_concise_voice_returns_typed_actionable_error(client, monkeypatch):
    monkeypatch.setattr(client.app.state.settings, "web_search_provider", "exa")
    response = client.post("/v1/conversations/turns:stream", json={
        "sessionId": "voice-paid-search", "text": "Search the web for memory architecture",
        "providerMode": "mock", "responseMode": "concise_voice",
    })
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "APPROVAL_REQUIRED"
    assert response.json()["userActionRequired"] is True


def test_casual_chat_does_not_enter_paid_search_loop(client, monkeypatch):
    monkeypatch.setattr(client.app.state.settings, "web_search_provider", "exa")
    response = client.post("/v1/conversations/turns:stream", json={
        "sessionId": "paid-search-casual", "text": "How is your afternoon going today?",
        "providerMode": "mock", "responseMode": "conversation",
    })
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.splitlines() if line]
    assert not [event for event in events if event["type"] == "run.event"]
    assert any(event["type"] == "plan" for event in events)
