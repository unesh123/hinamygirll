"""Bounded catalog probes: isolated data, mock unavailable upstreams, no real account actions."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# These probes verify refusal/approval only. Their handlers must never run.
GUARDED = {
    "browser_navigate",
    "browser_extract",
    "browser_click",
    "browser_type",
    "browser_scroll",
    "browser_press_key",
    "app_launch",
    "clipboard_get",
    "clipboard_set",
    "screenshot",
    "browser_execute_task",
    "terminal_hands",
    "browser_cloud_agent",
    "computer_operator",
    "ui_control",
    "build_with_ide",
    "whatsapp_send",
    "whatsapp_status",
    "mobile_run_task",
    "mobile_diagnose",
    "mobile_get_device_state",
    "pty_session_run",
    "pty_session_interact",
    "vision_canvas_inspect",
    "vision_canvas_interact",
    "vision_pty_cross_interact",
    "phone_call_user",
    "send_email",
    "social_publish",
    "github_write_file",
    "github_create_branch",
    "github_create_pull_request",
    "github_create_issue",
    "coding_agent",
    "subagent_fork",
    "swarm_orchestrate",
    "clean_room_loop",
    "parallel_executor",
    "auto_goal_decomposer",
    "agent_reach",
    "workspace",
    "github_set_active_repos",
    "tinyfish_agent",
    "exa_agent_run",
}
SAFE_LOCAL = {
    "file_read",
    "file_write",
    "workspace_list_files",
    "system_info",
    "pdf_generate",
    "document_generate",
    "render_html_video",
    "html_anime_generate",
    "create_lyric_video",
    "create_motion_video",
    "sales_summary",
    "list_projects",
    "list_content_week",
    "news_latest",
    "user_preference_get",
    "user_preferences_list",
    "github_set_active_repos",
    "money_guard",
    "workspace",
    "artifact_lookup",
    "agent_tool_search",
}


def inputs(tool, root):
    values = {
        "file_path": str(root / "workspace" / "source.txt"),
        "content": "Capability audit artifact.",
        "html": "<style>body{background:#102030;color:white;font:60px sans-serif}</style><h1>Hina audit</h1>",
        "duration_seconds": 1,
        "lines": ["Synthetic local audit caption."],
        "scenes": [{"title": "Capability audit", "duration": 1, "layout": "orbit"}],
        "topics": "Python",
        "urls": ["https://example.com"],
        "at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "fps": 24,
        "draft": True,
        "aspect": "16:9",
        "query": "Python official documentation",
        "url": "https://example.com",
        "title": "Capability audit",
        "prompt": "A simple capability audit fixture.",
        "text": "Capability audit text.",
        "message": "Capability audit reminder",
        "body": "# Capability audit\nThis is a synthetic local test.",
        "format": "pdf",
        "action": "status",
        "category": "audit",
        "key": "audit_key",
        "value": "audit_value",
        "name": "Capability audit",
        "userId": "capability-audit",
        "user_id": "capability-audit",
        "description": "Synthetic audit fixture",
        "goal": "Describe current capability status only.",
        "repo": "example/fixture",
        "path": "README.md",
        "delay_minutes": 30,
        "remind_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        "amount": 1,
        "amount_cents": 100,
        "priceCents": 100,
        "quantity": 1,
    }
    if tool.name == "workspace_list_files":
        values["file_path"] = str(root / "workspace")
    if tool.name == "workspace":
        values["action"] = "list"
    if tool.name == "money_guard":
        values["action"] = "balance"
    if tool.name == "github_set_active_repos":
        values["repos"] = []
    if tool.name == "pdf_generate":
        values.update(content="Synthetic capability audit document.", filename="audit.pdf")
    if tool.name == "document_generate":
        values.update(content="# Audit\nSynthetic fixture.", doc_type="pdf")
    result = {}
    for key, spec in tool.parameters.items():
        if key in values:
            enum = spec.get("enum")
            result[key] = enum[0] if enum and values[key] not in enum else values[key]
        elif key in tool.required_parameters:
            kind = spec.get("type", "string")
            enum = spec.get("enum")
            result[key] = (
                enum[0]
                if enum
                else []
                if kind == "array"
                else {}
                if kind == "object"
                else 1
                if kind in ("number", "integer")
                else False
                if kind == "boolean"
                else "audit"
            )
    return result


def scrub(value, root):
    if isinstance(value, dict):
        return {key: scrub(item, root) for key, item in value.items()}
    if isinstance(value, list):
        return [scrub(item, root) for item in value]
    if isinstance(value, str):
        for path, label in ((root, "<AUDIT_STATE>"), (Path.home(), "<HOME>")):
            for spelling in (str(path), path.as_posix(), json.dumps(str(path))[1:-1]):
                value = value.replace(spelling, label)
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--markdown", required=True)
    args = parser.parse_args()
    root = Path(tempfile.mkdtemp(prefix="hina-tool-audit-"))
    (root / "workspace").mkdir()
    (root / "workspace/source.txt").write_text("Known audit fixture content.", encoding="utf8")
    for key in list(os.environ):
        if "API_KEY" in key.upper() or "API_KEYS" in key.upper():
            os.environ.pop(key, None)
    os.environ.update(
        HINAA_AUTH_MODE="dev",
        HINAA_PROVIDER_MODE="mock",
        HINAA_PERSISTENCE_ENABLED="true",
        HINAA_DATABASE_URL="sqlite+pysqlite:///" + (root / "audit.db").as_posix(),
        HINAA_DATA_DIR=str(root / "data"),
        HINAA_LOCAL_WORKSPACE_DIR=str(root / "workspace"),
        HINAA_IDENTITY_PATH=str(root / "identity.json"),
        HINAA_APPROVAL_SIGNING_KEY="42" * 32,
        HINAA_VMC_PORT="0",
        HINAA_ENABLE_OFFENSIVE_TOOLS="false",
        HINAA_ENABLE_RISKY_TOOLS="false",
        HINAA_MEMORY_EMBEDDING_PROVIDER="hash",
        HINAA_MEMORY_LLM_EXTRACTION_ENABLED="false",
        HINAA_AUTOPILOT_SCHEDULER_ENABLED="false",
        HINAA_REMINDER_SCHEDULER_ENABLED="false",
        HINAA_NEWS_SCHEDULER_ENABLED="false",
    )
    import socket
    import urllib.request
    from unittest.mock import patch

    import httpx
    import requests

    blocked = []

    async def unavailable(client, request, *a, **kw):
        blocked.append("httpx")
        return httpx.Response(
            503,
            json={
                "error": "External provider is unavailable in the isolated audit; no external request sent."
            },
            request=request,
        )

    def no_external(*a, **kw):
        blocked.append("external")
        raise RuntimeError("External network disabled in isolated audit")

    connect_original = socket.socket.connect

    def local_only(sock, address):
        if isinstance(address, tuple) and address[0] not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError("External network disabled in isolated audit")
        return connect_original(sock, address)

    from hinaa_api.agency import get_agency_runtime
    from hinaa_api.config import Settings
    from hinaa_api.intelligence.heartbeat import heartbeat_daemon
    from hinaa_api.main import create_app

    get_agency_runtime().start = lambda: None
    heartbeat_daemon.start = lambda: None
    from fastapi.testclient import TestClient

    from hinaa_api.agent.tool_execution import PAID_TOOLS
    from hinaa_api.tool_audit import classify_probe, fingerprint
    from hinaa_api.tools import load_all_tools
    from hinaa_api.tools.access import RISKY_TOOLS
    from hinaa_api.tools.registry import registry

    settings = Settings(_env_file=None)
    rows = []
    with (
        patch.object(httpx.AsyncClient, "send", unavailable),
        patch.object(requests.Session, "request", no_external),
        patch.object(urllib.request, "urlopen", no_external),
        patch.object(socket.socket, "connect", local_only),
    ):
        with TestClient(
            create_app(settings),
            base_url="http://127.0.0.1",
            headers={"X-HINAA-Dev-User": "capability-audit"},
        ) as client:
            load_all_tools()
            tools = list(registry.get_all_tools(settings=settings, include_disabled=True))
            for tool in sorted(tools, key=lambda t: t.name):
                original_timeout = tool.timeout_seconds
                original_handler = registry._handlers.get(tool.name)
                intercepted = []
                digest = fingerprint(tool, registry._handlers.get(tool.name))
                guarded = (
                    tool.name in GUARDED | RISKY_TOOLS | PAID_TOOLS
                    or tool.risk_tier >= 3
                    or tool.is_destructive
                )
                params = inputs(tool, root)
                started = time.perf_counter()
                blocked_before = len(blocked)
                evidence = {
                    "mode": "approval/refusal probe" if guarded else "mock-provider/local probe",
                    "handlerExecuted": False,
                    "externalRequests": 0,
                }
                classification = "broken"
                reason = "Probe did not complete."
                if guarded:

                    async def block_guarded_dispatch(*args, **kwargs):
                        intercepted.append(True)
                        from hinaa_api.errors import HinaaError

                        raise HinaaError(
                            "AUDIT_DISPATCH_INTERCEPTED",
                            "Audit intercepted sensitive dispatch; original handler was not invoked.",
                            403,
                        )

                    registry._handlers[tool.name] = block_guarded_dispatch
                try:
                    tool.timeout_seconds = 20 if tool.name in SAFE_LOCAL else 3
                    if guarded:
                        # Non-loopback host additionally rejects machine/external-account effects.
                        response = client.post(
                            "/v1/tools/execute",
                            headers={"Host": "capability-audit.invalid"},
                            json={
                                "toolName": tool.name,
                                "parameters": params,
                                "id": uuid.uuid4().hex,
                            },
                        )
                    else:
                        request_body = {
                            "toolName": tool.name,
                            "parameters": params,
                            "id": uuid.uuid4().hex,
                            "confirmed": True,
                            "approvalSource": "user",
                        }
                        response = client.post("/v1/tools/execute", json=request_body)
                        if tool.name in {"file_read", "file_write"} and response.status_code == 409:
                            target = Path(params["file_path"]).resolve()
                            assert target.is_relative_to((root / "workspace").resolve())
                            token = response.json().get("approvalToken")
                            if token:
                                approved = client.post(
                                    "/v1/tools/approvals/confirm", json={"approvalToken": token}
                                )
                                assert approved.status_code == 200
                                response = client.post(
                                    "/v1/tools/execute",
                                    json={**request_body, "approvalToken": token},
                                )
                                evidence["approvalRoundTrip"] = True
                    evidence["httpStatus"] = response.status_code
                    try:
                        body = response.json()
                    except ValueError:
                        body = {"message": response.text[:500]}
                    serialized = json.dumps(scrub(body, root), ensure_ascii=False, default=str)
                    evidence["receipt"] = serialized[:3000]
                    blocked_count = len(blocked) - blocked_before
                    classification, reason = classify_probe(
                        body,
                        response.status_code,
                        guarded=guarded,
                        blocked_requests=blocked_count,
                        tool_name=tool.name,
                    )
                    evidence["guardIntercepted"] = bool(intercepted)
                    if intercepted:
                        classification = "risky"
                        reason = "Sensitive dispatch reached the audit interceptor. The original handler was not invoked; review route-specific approval policy before enabling."
                    evidence["blockedRequests"] = blocked_count
                    evidence["handlerExecuted"] = (
                        False
                        if guarded
                        else bool(body.get("runtimeRunId"))
                        if isinstance(body, dict)
                        else None
                    )
                    evidence["elapsedSeconds"] = round(time.perf_counter() - started, 3)
                except Exception as error:
                    evidence["error"] = (
                        type(error).__name__
                        + ": "
                        + str(error).replace(str(root), "<AUDIT_STATE>")[:500]
                    )
                    reason = "Probe raised an error in the isolated configuration."
                finally:
                    tool.timeout_seconds = original_timeout
                    registry._handlers[tool.name] = original_handler
                rows.append(
                    {
                        "name": tool.name,
                        "classification": classification,
                        "reason": reason,
                        "fingerprint": digest,
                        "evidence": evidence,
                    }
                )
                print(json.dumps({"tool": tool.name, "classification": classification}), flush=True)

    report = {
        "auditVersion": "p2a-v1",
        "generatedAt": datetime.now(UTC).isoformat(),
        "total": len(rows),
        "counts": {
            kind: sum(r["classification"] == kind for r in rows)
            for kind in ("real", "stub", "broken", "risky")
        },
        "tools": rows,
        "scope": "Real means a successful local/mock-provider contract receipt, not a live upstream quality claim. Broken includes unavailable configuration or unverified execution, with exact diagnostic. Risky handlers are never invoked. No paid/account calls.",
        "missingRegisteredRiskNames": sorted(RISKY_TOOLS - {t.name for t in tools}),
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    lines = [
        "# Capability audit",
        "",
        report["scope"],
        "",
        "Every registered tool received one bounded API probe. Guarded probes test refusal/approval, not the risky handler.",
        "Sensitive dispatch is also intercepted before the original handler. Intercepted probes remain risky/unverified; route-specific approval inconsistencies are not a certificate of safe execution.",
        "Unavailable configured services are not described as working. A successful receipt is not a claim that a real external provider produced an artifact.",
        "",
        "| Tool | Classification | Probe | HTTP | Evidence |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for row in rows:
        e = row["evidence"]
        brief = (
            (row["reason"] + " " + (e.get("error") or e.get("receipt") or ""))
            .replace("|", "/")
            .replace("\n", " ")[:250]
        )
        lines.append(
            "| "
            + row["name"]
            + " | "
            + row["classification"]
            + " | "
            + e["mode"]
            + " | "
            + str(e.get("httpStatus", ""))
            + " | "
            + brief
            + " |"
        )
    lines += [
        "",
        "Counts: " + json.dumps(report["counts"]),
        "",
        "Risk names without a registered tool: "
        + ", ".join(report["missingRegisteredRiskNames"])
        + ". These are also denied by the default risk policy.",
        "",
        "Additional default-off tools: proxy_manager (proxy/account routing), full_pc_control (unrestricted PC mutation), self_improver (self-modification), continuous_loop/lead_follower (unbounded autonomous activity).",
        "",
        "Opt-in requires HINAA_ENABLE_RISKY_TOOLS=true AND HINAA_RISKY_TOOL_OWNER_ID set to the canonical authenticated ID from /v1/workspace/identity. Each call is still checked for that owner and normal policy/approvals.",
        "",
        "Mocked upstream unavailability never proves provider health. Music/voice require their configured approved providers; live media quality remains unverified here.",
    ]
    Path(args.markdown).write_text("\n".join(lines) + "\n", encoding="utf8")
    print(json.dumps({"total": len(rows), "counts": report["counts"]}), flush=True)


if __name__ == "__main__":
    main()
