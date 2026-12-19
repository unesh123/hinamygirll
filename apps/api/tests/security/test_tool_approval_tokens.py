"""Defect 3: high-risk tool approval is a server-issued token, not a body flag.

Before the fix /v1/tools/execute treated ``confirmed=true, approvalSource="user"``
in the request body as proof that a human approved the call, so any caller
could run high-risk tools by asserting it.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.main import create_app
from hinaa_api.security import tool_approvals
from hinaa_api.security.tool_approvals import ToolApprovalService, requires_server_approval
from hinaa_api.tools.registry import ToolDefinition, registry

HIGH = "sec_test_high_risk_tool"
OTHER_HIGH = "sec_test_other_high_risk_tool"
LOW = "sec_test_low_risk_tool"
ALICE = {"X-HINAA-Dev-User": "alice"}
BOB = {"X-HINAA-Dev-User": "bob"}


def _definition(name: str, **overrides) -> ToolDefinition:
    base = dict(
        name=name,
        display_name=name,
        description="security regression fixture",
        parameters={"target": {"type": "string"}},
        required_parameters=["target"],
    )
    base.update(overrides)
    return ToolDefinition(**base)


@pytest.fixture
def calls(monkeypatch):
    seen: list[tuple[str, str]] = []

    def make(name: str):
        async def handler(params):
            seen.append((name, params.get("target")))
            return {"status": "success", "data": {"target": params.get("target")}}
        return handler

    for name, definition in (
        (HIGH, _definition(HIGH, risk_tier=3, risk_level="high")),
        (OTHER_HIGH, _definition(OTHER_HIGH, risk_tier=4, risk_level="high")),
        (LOW, _definition(LOW, risk_tier=1, risk_level="low", is_read_only=True)),
    ):
        monkeypatch.setitem(registry._tools, name, definition)
        monkeypatch.setitem(registry._handlers, name, make(name))
    # A fresh token store per test.
    # Each API fixture now owns a fresh SQL-backed approval service.
    return seen


@pytest.fixture
def api(tmp_path, calls):
    settings = Settings(
        HINAA_DATABASE_URL=f"sqlite:///{tmp_path / 'approvals.db'}",
        HINAA_AUTH_MODE="dev",
        HINAA_PERSISTENCE_ENABLED=True,
        HINAA_PROVIDER_MODE="mock",
        HINAA_LOCAL_WORKSPACE_DIR=tmp_path / "ws",
        HINAA_VMC_PORT=0,
        _env_file=None,
    )
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8000") as client:
        yield client


def _wait_for(calls, n: int) -> None:
    for _ in range(300):
        if len(calls) >= n:
            return
        time.sleep(0.01)


def _body(tool: str = HIGH, target: str = "box-1", **extra):
    return {"toolName": tool, "parameters": {"target": target}, "confirmed": True, "approvalSource": "user", **extra}


def _challenge(api, headers=ALICE, **kwargs):
    response = api.post("/v1/tools/execute", json=_body(**kwargs), headers=headers)
    assert response.status_code == 409, response.text
    payload = response.json()
    assert payload["status"] == "approval_required"
    assert payload["code"] == "TOOL_APPROVAL_REQUIRED"
    assert payload["approvalToken"]
    return payload


def _approve(api, token, headers=ALICE):
    return api.post("/v1/tools/approvals/confirm", json={"approvalToken": token}, headers=headers)


def test_client_asserted_confirmation_does_not_run_high_risk_tool(api, calls) -> None:
    for source in ("user", "standing-consent", "policy-engine"):
        response = api.post(
            "/v1/tools/execute", json=_body(approvalSource=source, idempotencyKey=f"k-{source}"), headers=ALICE
        )
        assert response.status_code == 409
        assert response.json()["status"] == "approval_required"
    time.sleep(0.2)
    assert calls == []


def test_holding_the_token_is_not_approval(api, calls) -> None:
    token = _challenge(api)["approvalToken"]
    # Redeeming without a separate approval must not run the tool.
    attempt = api.post("/v1/tools/execute", json=_body(approvalToken=token), headers=ALICE)
    assert attempt.status_code == 403
    assert attempt.json()["code"] == "TOOL_APPROVAL_INVALID"
    time.sleep(0.2)
    assert calls == []


def test_server_token_executes_exactly_once(api, calls) -> None:
    token = _challenge(api)["approvalToken"]
    assert _approve(api, token).status_code == 200
    approved = api.post("/v1/tools/execute", json=_body(approvalToken=token), headers=ALICE)
    assert approved.status_code == 200, approved.text
    _wait_for(calls, 1)
    assert calls == [(HIGH, "box-1")]

    replay = api.post("/v1/tools/execute", json=_body(approvalToken=token, idempotencyKey="replay"), headers=ALICE)
    assert replay.status_code == 403
    assert replay.json()["code"] == "TOOL_APPROVAL_INVALID"
    time.sleep(0.2)
    assert calls == [(HIGH, "box-1")]


def test_token_is_bound_to_arguments(api, calls) -> None:
    token = _challenge(api, target="box-1")["approvalToken"]
    assert _approve(api, token).status_code == 200
    tampered = api.post("/v1/tools/execute", json=_body(target="box-2", approvalToken=token), headers=ALICE)
    assert tampered.status_code == 403
    time.sleep(0.2)
    assert calls == []


def test_token_is_bound_to_user(api, calls) -> None:
    token = _challenge(api, headers=ALICE)["approvalToken"]
    # Bob can neither approve nor redeem Alice's token.
    assert _approve(api, token, headers=BOB).status_code == 403
    stolen = api.post("/v1/tools/execute", json=_body(approvalToken=token), headers=BOB)
    assert stolen.status_code == 403
    # Bob's attempts must not have consumed or approved Alice's token.
    assert _approve(api, token, headers=ALICE).status_code == 200
    own = api.post("/v1/tools/execute", json=_body(approvalToken=token), headers=ALICE)
    assert own.status_code == 200
    _wait_for(calls, 1)
    assert calls == [(HIGH, "box-1")]


def test_token_is_bound_to_tool(api, calls) -> None:
    token = _challenge(api, tool=HIGH)["approvalToken"]
    assert _approve(api, token).status_code == 200
    swapped = api.post("/v1/tools/execute", json=_body(tool=OTHER_HIGH, approvalToken=token), headers=ALICE)
    assert swapped.status_code == 403
    time.sleep(0.2)
    assert calls == []


def test_expired_token_is_refused(api, calls, monkeypatch) -> None:
    monkeypatch.setattr(api.app.state.run_approvals, "ttl_seconds", 0.05)
    token = _challenge(api)["approvalToken"]
    time.sleep(0.2)
    assert _approve(api, token).status_code == 403
    late = api.post("/v1/tools/execute", json=_body(approvalToken=token), headers=ALICE)
    assert late.status_code == 403
    time.sleep(0.2)
    assert calls == []


def test_forged_token_is_refused(api, calls) -> None:
    forged = api.post("/v1/tools/execute", json=_body(approvalToken="chl_deadbeefdeadbeefdeadbeef"), headers=ALICE)
    assert forged.status_code == 403
    assert calls == []


def test_low_risk_tool_runs_without_token(api, calls) -> None:
    response = api.post(
        "/v1/tools/execute", json={"toolName": LOW, "parameters": {"target": "read-me"}}, headers=ALICE
    )
    assert response.status_code == 200, response.text
    _wait_for(calls, 1)
    assert calls == [(LOW, "read-me")]


def test_dangerous_tools_are_classified_high_risk() -> None:
    from hinaa_api.tools import load_all_tools

    load_all_tools()
    assert registry.get_tool("full_pc_control") is None
    full_pc = registry.get_tool("full_pc_control", include_disabled=True)
    assert full_pc is not None and requires_server_approval(full_pc)
    # hacker_agent is only registered with HINAA_ENABLE_OFFENSIVE_TOOLS=1; its
    # registered definition (tools/__init__.py) is tier 3 / high, and the name
    # is also pinned so no registry edit can drop it below the bar.
    hacker = _definition("hacker_agent", risk_tier=3, risk_level="high")
    assert requires_server_approval(hacker)
    assert requires_server_approval(_definition("hacker_agent", risk_tier=1, risk_level="low", is_read_only=True))
    assert requires_server_approval(
        _definition("anything_mutating", requires_confirmation=True, is_read_only=False, risk_level="medium")
    )
    assert not requires_server_approval(
        _definition("read_only_lookup", requires_confirmation=True, is_read_only=True, risk_level="low")
    )


def test_full_pc_control_endpoint_demands_token(api, monkeypatch) -> None:
    from hinaa_api.tools import load_all_tools

    load_all_tools()
    ran: list[dict] = []

    async def handler(params):
        ran.append(params)
        return {"status": "success"}

    monkeypatch.setitem(registry._handlers, "full_pc_control", handler)
    # Default-off is stronger than approval. Opt this fixture's authenticated
    # owner in explicitly so the test still exercises the approval boundary.
    body = {
        "toolName": "full_pc_control",
        "parameters": {"action": "shell", "command": "whoami"},
        "confirmed": True,
        "approvalSource": "user",
    }
    denied = api.post("/v1/tools/execute", json=body, headers=ALICE)
    assert denied.status_code == 403 and denied.json()["code"] == "TOOL_DISABLED"
    owner = api.get("/v1/workspace/identity", headers=ALICE).json()["userId"]
    api.app.state.settings.risky_tools_enabled = True
    api.app.state.settings.risky_tool_owner_id = owner
    response = api.post("/v1/tools/execute", json=body, headers=ALICE)
    assert response.status_code == 409, response.text
    assert response.json()["status"] == "approval_required"
    time.sleep(0.2)
    assert ran == []
    spoofed = api.post(
        "/v1/tools/execute", json={**body, "userId": owner}, headers=BOB
    )
    assert spoofed.status_code == 403 and spoofed.json()["code"] == "TOOL_OWNER_REQUIRED"
    token = response.json()["approvalToken"]
    assert _approve(api, token).status_code == 200
    accepted = api.post(
        "/v1/tools/execute", json={**body, "approvalToken": token}, headers=ALICE
    )
    assert accepted.status_code == 200, accepted.text
    _wait_for(ran, 1)
    assert len(ran) == 1  # Only the controlled fixture handler; never PC access.


def test_approval_is_bound_to_attachment_ids(api, calls) -> None:
    """Approving one set of server-merged fields must not run another."""
    payload = _challenge(api, attachmentIds=["att-approved"], conversationId="conv-a")
    token = payload["approvalToken"]
    assert _approve(api, token).status_code == 200

    swapped = api.post(
        "/v1/tools/execute",
        json=_body(attachmentIds=["att-swapped"], conversationId="conv-a", approvalToken=token),
        headers=ALICE,
    )
    assert swapped.status_code == 403
    time.sleep(0.2)
    assert calls == []


def test_approval_rejects_a_swapped_conversation(api, calls) -> None:
    payload = _challenge(api, conversationId="conv-a")
    token = payload["approvalToken"]
    assert _approve(api, token).status_code == 200
    swapped = api.post(
        "/v1/tools/execute",
        json=_body(conversationId="conv-b", approvalToken=token),
        headers=ALICE,
    )
    assert swapped.status_code == 403
    time.sleep(0.2)
    assert calls == []


def test_legacy_approve_route_is_gone(api) -> None:
    response = api.post("/v1/tools/approve", json={"approval_id": "x", "approved": True}, headers=ALICE)
    assert response.status_code in (404, 405)


@pytest.mark.parametrize(
    ("approved", "swapped"),
    [
        ({"referenceImages": ["ref-a"]}, {"referenceImages": ["ref-b"]}),
        ({"attachments": [{"id": "a1", "name": "a.pdf"}]}, {"attachments": [{"id": "a2", "name": "b.pdf"}]}),
        ({"imageUrl": "https://example.com/a.png"}, {"imageUrl": "https://example.com/b.png"}),
    ],
)
def test_approval_is_bound_to_every_merged_field(api, calls, approved, swapped) -> None:
    token = _challenge(api, **approved)["approvalToken"]
    assert _approve(api, token).status_code == 200
    response = api.post("/v1/tools/execute", json=_body(approvalToken=token, **swapped), headers=ALICE)
    assert response.status_code == 403
    time.sleep(0.2)
    assert calls == []


def test_approval_is_bound_to_the_conversation_header(api, calls) -> None:
    response = api.post(
        "/v1/tools/execute", json=_body(), headers={**ALICE, "X-Conversation-ID": "conv-a"}
    )
    assert response.status_code == 409
    token = response.json()["approvalToken"]
    assert _approve(api, token).status_code == 200
    swapped = api.post(
        "/v1/tools/execute",
        json=_body(approvalToken=token),
        headers={**ALICE, "X-Conversation-ID": "conv-b"},
    )
    assert swapped.status_code == 403
    time.sleep(0.2)
    assert calls == []


def test_same_fields_and_header_still_run(api, calls) -> None:
    headers = {**ALICE, "X-Conversation-ID": "conv-a"}
    first = api.post("/v1/tools/execute", json=_body(referenceImages=["ref-a"]), headers=headers)
    token = first.json()["approvalToken"]
    assert _approve(api, token).status_code == 200
    ok = api.post(
        "/v1/tools/execute", json=_body(referenceImages=["ref-a"], approvalToken=token), headers=headers
    )
    assert ok.status_code == 200, ok.text
    _wait_for(calls, 1)
    assert calls == [(HIGH, "box-1")]
