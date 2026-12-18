"""Protocol, consent, retrieval versioning and post-response guarantees (offline)."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from hinaa_api.memory.embeddings import Embeddings, HashEmbedding, LocalEmbedding, HASH_ID
from hinaa_api.memory.model_extraction import parse_candidates, permitted
from hinaa_api.memory.reindex import backfill
from hinaa_api.models import TurnRequest
from hinaa_api.persistence.orm import ExplicitMemory
from hinaa_api.providers.mock import MockLLMProvider


TEXT = "मेरो बसाइ वीरगञ्जमा छ।"


def proposal(**changes):
    fact = {"key": "profile:location", "value": "वीरगञ्ज", "category": "fact",
            "confidence": 0.95, "evidence": TEXT}
    fact.update(changes)
    return json.dumps({"facts": [fact]}, ensure_ascii=False)


def test_grounded_multilingual_json():
    result = parse_candidates(proposal(), TEXT)
    assert result[0].key == "profile:location"
    assert result[0].value == "वीरगञ्ज"
    assert result[0].evidence == TEXT


@pytest.mark.parametrize("change", [
    {"value": "Kathmandu"}, {"evidence": "assistant said this"},
    {"confidence": "0.99"}, {"confidence": 1.2}, {"category": "command"},
    {"key": "../admin"}, {"extra": "ignored?"},
])
def test_invalid_or_ungrounded_model_facts_rejected(change):
    with pytest.raises(ValueError):
        parse_candidates(proposal(**change), TEXT)


@pytest.mark.parametrize("raw", ['{"facts":[],"facts":[]}', '{"facts":[NaN]}', '```json\n{"facts":[]}\n```'])
def test_strict_json_rejects_duplicates_nonfinite_and_markdown(raw):
    with pytest.raises(ValueError):
        parse_candidates(raw, TEXT)


def test_low_confidence_is_not_auto_saved():
    assert parse_candidates(proposal(confidence=0.7), TEXT) == []


@pytest.mark.parametrize("text", [
    "Don't remember this: I live in Bruges.",
    "Do not store my name, please.",
    "यो कुरा याद नराख, मेरो घर धरान हो।",
    "इसे याद मत रखना, मैं दिल्ली में रहता हूँ।",
    "hello", "my api key is private",
])
def test_opt_out_sensitive_and_casual_skip(text):
    assert not permitted(text)


def test_fallback_warns_and_never_mislabels_hash_vectors(tmp_path, caplog):
    service = Embeddings(LocalEmbedding(tmp_path / "missing"))
    first = service.encode("a fact")
    second = service.encode("a question", query=True)
    assert first["model"] == second["model"] == HASH_ID
    assert first["dimensions"] == 128 and service.degraded
    assert sum("MEMORY_EMBEDDING_FALLBACK" in r.message for r in caplog.records) == 1


class FixedEncoder:
    identity = "unit-semantic:v1"
    def __init__(self):
        self.calls = 0
    def encode(self, text, *, query=False):
        self.calls += 1
        return [0.8, 0.6]


def test_backfill_preserves_ids_content_and_owner_boundaries(client):
    memory = client.app.state.memory_service
    a, b = memory.ensure_user("index-a").id, memory.ensure_user("index-b").id
    first = memory.remember(a, "A specific saved fact", explicit=True)
    other = memory.remember(b, "Another owner's fact", explicit=True)
    disabled = memory.ensure_user("index-disabled").id
    disabled_fact = memory.remember(disabled, "Disabled owner fact", explicit=True)
    memory.set_memory_enabled(disabled, False)
    memory.embeddings = Embeddings(FixedEncoder())
    report = backfill(memory, owner=a)
    assert report["indexed"] == 1
    with memory._factory() as session:
        row = session.get(ExplicitMemory, first["id"])
        assert row.content == first["content"] and row.user_id == a
        assert json.loads(row.embedding_json)["model"] == "unit-semantic:v1"
        assert isinstance(json.loads(session.get(ExplicitMemory, other["id"]).embedding_json), dict)
        assert memory.embeddings.read(session.get(ExplicitMemory, other["id"]).embedding_json)["model"] == HASH_ID
        assert memory.embeddings.read(session.get(ExplicitMemory, disabled_fact["id"]).embedding_json)["model"] == HASH_ID
    assert backfill(memory, owner=a)["indexed"] == 0


def test_different_vector_spaces_are_reindexed_even_at_equal_dimension(client):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("spaces").id
    memory.embeddings = Embeddings(FixedEncoder())
    row = memory.remember(owner, "A saved fact", explicit=True)
    newer = FixedEncoder()
    newer.identity = "unit-semantic:v2"
    memory.embeddings = Embeddings(newer)
    assert memory.retrieve(owner, "a query")["results"][0]["id"] == row["id"]
    assert newer.calls == 2  # query plus re-indexed document
    with memory._factory() as session:
        assert json.loads(session.get(ExplicitMemory, row["id"]).embedding_json)["model"] == newer.identity


class ExtractionModel(MockLLMProvider):
    def __init__(self):
        self.memory_calls = 0
    async def extract_memory_json(self, system, user_message):
        self.memory_calls += 1
        assert user_message == TEXT
        assert "USER_MESSAGE only" in system
        return proposal()


def test_selected_mock_raw_protocol_saves_deferred_receipt_with_owner_isolation(client):
    model = ExtractionModel()
    client.app.state.service.router.mock_llm = model
    headers = {"X-HINAA-Dev-User": "deferred-a"}
    response = client.post("/v1/conversations/turns:stream", headers=headers, json={
        "sessionId": "deferred-one", "text": TEXT, "providerMode": "mock", "clientRequestId": "deferred-one"})
    assert response.status_code == 200
    events = [json.loads(line) for line in response.text.splitlines() if line]
    plan = next(e["plan"] for e in events if e["type"] == "plan")
    assert plan["memorySource"] and not plan["memoryChanges"]
    assert model.memory_calls == 1
    path = "/v1/privacy/memory-jobs/" + plan["memorySource"]
    result = client.get(path, headers=headers).json()
    assert result["status"] == "completed" and result["extraction"] == "selected_model"
    assert "वीरगञ्ज" in result["receipts"][0]["content"]
    assert client.get(path, headers={"X-HINAA-Dev-User": "deferred-b"}).status_code == 404
    receipt = result["receipts"][0]
    assert client.post("/v1/privacy/memory-receipts/" + receipt["eventId"] + "/undo", headers=headers).status_code == 200
    assert client.get(path, headers=headers).json()["receipts"] == []


def test_consent_disabled_while_model_runs_discards_result(client):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("consent-race").id
    class Model(ExtractionModel):
        async def extract_memory_json(self, system, text):
            memory.set_memory_enabled(owner, False)
            memory.set_memory_enabled(owner, True)
            return proposal()
    router = SimpleNamespace(llm=lambda *args: Model())
    request = TurnRequest(sessionId="consent-race", text=TEXT, providerMode="mock")
    token = memory.post_reply.prepare(owner, request)
    asyncio.run(memory.post_reply.process(owner, request, router))
    assert memory.list_memories(owner) == []
    assert memory.layers.get(owner, "memory_job", token) is None


def test_prepared_job_recovers_once_and_drops_raw_input_after_completion(client):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("recover-memory").id
    model = ExtractionModel()
    router = SimpleNamespace(llm=lambda *args: model)
    request = TurnRequest(sessionId="recover-memory", text=TEXT, providerMode="mock")
    token = memory.post_reply.prepare(owner, request)
    async def recover():
        await memory.post_reply.restore(router)
        if memory.post_reply.tasks:
            await asyncio.gather(*tuple(memory.post_reply.tasks))
        await memory.post_reply.process(owner, request, router)
    asyncio.run(recover())
    assert model.memory_calls == 1
    assert len(memory.list_memories(owner)) == 1
    saved = memory.layers.get(owner, "memory_job", token)
    assert saved["status"] == "completed" and "request" not in saved


def test_casual_turn_does_not_invoke_extract_or_encode(client):
    model = ExtractionModel()
    memory = client.app.state.memory_service
    class Forbidden:
        def encode(self, *args, **kwargs):
            raise AssertionError("Casual turn reached embedding provider")
    memory.embeddings = Forbidden()
    client.app.state.service.router.mock_llm = model
    response = client.post("/v1/conversations/turns:stream", headers={"X-HINAA-Dev-User": "casual-owner"},
                           json={"sessionId": "casual", "text": "How is your afternoon going today?", "providerMode": "mock"})
    assert response.status_code == 200 and model.memory_calls == 0


def test_openai_extraction_pins_model_and_caps_tokens(monkeypatch):
    import httpx
    from contextlib import asynccontextmanager
    from hinaa_api.providers import openai_llm
    requests = []
    class Client:
        async def post(self, url, **kwargs):
            requests.append(kwargs["json"])
            return httpx.Response(200, json={"choices": [{"message": {"content": proposal()}}]},
                                  request=httpx.Request("POST", url))
    @asynccontextmanager
    async def pooled():
        yield Client()
    monkeypatch.setattr(openai_llm, "_pooled_client", pooled)
    model = openai_llm.OpenAILLMProvider("unit-test-token", "explicit-owner-choice", base_url="https://example.invalid/v1", provider_id="xkiro")
    assert asyncio.run(model.extract_memory_json("Only user facts", TEXT)) == proposal()
    assert len(requests) == 1 and requests[0]["model"] == "explicit-owner-choice"
    assert requests[0]["max_tokens"] == 1024 and "tools" not in requests[0]
    assert len(requests[0]["messages"]) == 2

def test_deleted_fact_during_encoding_is_not_recalled(client):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("delete-during-encode").id
    old = memory.remember(owner, "This fact must disappear", explicit=True)
    class DeleteEncoder(FixedEncoder):
        def encode(self, text, *, query=False):
            if not query:
                memory.forget(owner, old["id"])
            return super().encode(text, query=query)
    memory.embeddings = Embeddings(DeleteEncoder())
    assert memory.retrieve(owner, "recall this fact")["blocks"] == []


def test_live_worker_lease_is_not_stolen_by_recovery(client):
    import time
    memory = client.app.state.memory_service
    owner = memory.ensure_user("live-lease").id
    request = TurnRequest(sessionId="live-lease", text=TEXT, providerMode="mock")
    token = memory.post_reply.prepare(owner, request)
    value = memory.layers.get(owner, "memory_job", token)
    value.update(status="running", leaseUntil=time.time()+30)
    memory.layers.put(owner, "memory_job", token, value)
    model = ExtractionModel()
    async def try_recovery():
        await memory.post_reply.restore(SimpleNamespace(llm=lambda *args:model))
        await asyncio.sleep(0.01)
        assert model.memory_calls == 0
        await memory.post_reply.close()
    asyncio.run(try_recovery())


def test_extraction_starts_only_after_response_body_finishes(client):
    app = client.app
    state = {"bodyFinished": False, "modelAfterBody": False}
    class Model(ExtractionModel):
        async def extract_memory_json(self, system, text):
            state["modelAfterBody"] = state["bodyFinished"]
            return await super().extract_memory_json(system, text)
    app.state.service.router.mock_llm = Model()
    payload = json.dumps({"sessionId":"after-body","clientRequestId":"after-body",
                          "text":TEXT,"providerMode":"mock"}).encode()
    async def invoke():
        sent = False
        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type":"http.request","body":payload,"more_body":False}
            await asyncio.Future()
        async def send(message):
            if message["type"]=="http.response.body" and not message.get("more_body",False):
                state["bodyFinished"] = True
        await app({
            "type":"http","asgi":{"version":"3.0","spec_version":"2.4"},
            "http_version":"1.1","scheme":"http","method":"POST",
            "path":"/v1/conversations/turns:stream","raw_path":b"/v1/conversations/turns:stream",
            "query_string":b"","root_path":"",
            "headers":[(b"host",b"testserver"),(b"content-type",b"application/json"),
                       (b"x-hinaa-dev-user",b"after-body-owner")],
            "server":("testserver",80),"client":("127.0.0.1",1000),
        }, receive, send)
    asyncio.run(invoke())
    assert state["bodyFinished"] and state["modelAfterBody"]


def test_completed_job_cannot_resurrect_cancelled_job(client):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("finish-cancelled").id
    request = TurnRequest(sessionId="finish-cancelled", text=TEXT, providerMode="mock")
    token = memory.post_reply.prepare(owner, request)
    memory.post_reply.cancel(owner)
    memory.post_reply._finish(owner, token, "completed", "selected_model", [])
    assert memory.layers.get(owner, "memory_job", token) is None


def test_expired_worker_lease_recovers_and_uses_only_current_user_text(client):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("expired-worker").id
    request = TurnRequest(sessionId="expired-worker", text=TEXT, providerMode="mock")
    token = memory.post_reply.prepare(owner, request)
    value = memory.layers.get(owner, "memory_job", token)
    value.update(status="running", leaseUntil=0)
    memory.layers.put(owner, "memory_job", token, value)
    class Model(ExtractionModel):
        async def extract_memory_json(self, system, text):
            assert text == TEXT
            assert "assistant-secret" not in system + text
            return await super().extract_memory_json(system, text)
    model = Model()
    async def recover():
        await memory.post_reply.restore(SimpleNamespace(llm=lambda *args:model))
        await asyncio.gather(*tuple(memory.post_reply.tasks))
    asyncio.run(recover())
    assert model.memory_calls == 1
    assert memory.post_reply.status(owner, token)["status"] == "completed"


def test_late_old_extraction_does_not_overwrite_newer_user_assertion(client):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("out-of-order").id
    old = TurnRequest(sessionId="older", text="I live in Oldport.", providerMode="mock")
    new = TurnRequest(sessionId="newer", text="I live in Newport.", providerMode="mock")
    memory.post_reply.prepare(owner, old)
    memory.post_reply.prepare(owner, new)
    router = SimpleNamespace(llm=lambda *args: SimpleNamespace())
    async def finish_backwards():
        await memory.post_reply.process(owner, new, router, allow_model=False)
        await memory.post_reply.process(owner, old, router, allow_model=False)
    asyncio.run(finish_backwards())
    assert [row["content"] for row in memory.list_memories(owner)] == ["User lives in: Newport"]


def test_native_provider_extraction_uses_empty_context(settings):
    from hinaa_api.memory.model_extraction import extract_selected_model
    from hinaa_api.providers.base import ProviderResult
    from hinaa_api.prompts import build_plan_from_text
    calls = []
    class Native:
        async def create_plan(self, text, companion, language, history, prompt):
            calls.append(prompt)
            assert text == TEXT and history == ()
            assert prompt.recent_turns == () and prompt.attachments == [] and prompt.layers == []
            assert json.loads(prompt.user_contents) == {"USER_MESSAGE": TEXT}
            plan = build_plan_from_text(text=proposal(), companion_id=companion, language=language, depth="minimal")
            return ProviderResult(value=plan, provider="native", latency_ms=1)
    result = asyncio.run(extract_selected_model(Native(), TurnRequest(sessionId="native", text=TEXT), settings))
    assert len(result) == 1 and result[0].evidence in TEXT
    assert len(calls) == 1


def test_invalid_selected_model_json_falls_back_to_regex_once(client):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("invalid-extraction-json").id
    class BadModel:
        calls = 0
        async def extract_memory_json(self, system, text):
            self.calls += 1
            return "not valid json"
    model = BadModel()
    request = TurnRequest(sessionId="invalid-json", text="I live in Riverstone.", providerMode="mock")
    router = SimpleNamespace(llm=lambda *args: model)
    asyncio.run(memory.post_reply.process(owner, request, router))
    token = memory.post_reply.prepare(owner, request)
    assert model.calls == 1
    assert memory.post_reply.status(owner, token)["extraction"] == "regex_fallback"
    assert [r["content"] for r in memory.list_memories(owner)] == ["User lives in: Riverstone"]


def test_hosted_embeddings_are_opt_in_model_pinned_and_fail_closed(monkeypatch):
    import httpx
    from hinaa_api.memory.embeddings import HostedEmbedding
    with pytest.raises(ValueError):
        HostedEmbedding("http://untrusted.invalid/v1", "test-token", "selected-embedding")
    calls = []
    transport = httpx.MockTransport(lambda req: (
        calls.append((str(req.url), json.loads(req.content))),
        httpx.Response(200, json={"data":[{"embedding":[3,4]}]})
    )[1])
    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=transport, **kwargs))
    encoder = HostedEmbedding("https://embedding.invalid/v1", "test-token", "selected-embedding")
    assert encoder.encode("a user fact") == [0.6, 0.8]
    assert calls == [("https://embedding.invalid/v1/embeddings", {"model":"selected-embedding","input":"a user fact"})]
    assert Embeddings(HostedEmbedding("https://embedding.invalid/v1", "", "" )).encode("a fact")["model"] == HASH_ID


@pytest.mark.parametrize("text", [
    "Don't remember this: Projectnova project uses SQLite.",
    "यो कुरा याद नराख: Projectnova project uses SQLite.",
])
def test_opt_out_also_blocks_legacy_continuity_promotions(client, text):
    memory = client.app.state.memory_service
    owner = memory.ensure_user("no-project-promotion").id
    service = client.app.state.service
    class Forbidden:
        def __getattr__(self, name):
            raise AssertionError("Opted-out facts reached continuity promotion")
    service.cross_session_retriever = Forbidden()
    service.promotion_service = Forbidden()
    service._handle_continuity_promotions(owner, "no-project", text)
    assert memory.list_memories(owner) == []


@pytest.mark.parametrize("text", [
    "मेरो पासवर्ड 1234 हो।", "मेरी गुप्त कुंजी निजी है।",
    "My private_key should never be a saved preference.",
])
def test_multilingual_credentials_are_not_extraction_input(text):
    assert not permitted(text)


def test_credential_property_is_not_accepted_even_with_literal_evidence():
    assert parse_candidates(proposal(key="profile:access_token"), TEXT) == []


def test_disabled_unknown_and_empty_owners_never_send_embedding_queries(client):
    memory = client.app.state.memory_service
    disabled = memory.ensure_user("disabled-embedding").id
    memory.remember(disabled, "An existing private fact", explicit=True)
    memory.set_memory_enabled(disabled, False)
    empty = memory.ensure_user("empty-embedding").id
    class Forbidden:
        def encode(self, *args, **kwargs):
            raise AssertionError("Consent/empty-store check must precede embedding query")
    memory.embeddings = Forbidden()
    for owner in (disabled, empty, "unknown-owner"):
        assert memory.retrieve(owner, "A substantive query with personal context")["blocks"] == []
