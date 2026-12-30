"""Focused integration tests for Phase A closeout (A1-A5).

A1: Durable conversations sync/list/messages/restart + temporary exclusion.
A2: Progressive 6-stage skill lifecycle (DISCOVERED -> LOADED -> VERIFIED/FAILED),
    section selection, context budgets, dependencies, conflicts, version pinning.
A3: Rich Office XML (.docx tables, .xlsx formulas, .pptx slides), stdlib PDF scan,
    section citations, and cross-document comparison.
A4: Configurable quotas (HTTP 507), duplicate SHA-256 detection, safe temp-render
    cleanup, and resumable chunked uploads.
A5: Stateful multi-tab sandboxed terminals (cd, export, escape guard, WebSocket).
"""
from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hinaa_api.computer import PersistentComputerService
from hinaa_api.resources import UniversalResourceLibrary
from hinaa_api.routers.computer_router import router as computer_router
from hinaa_api.routers.conversations_sync_router import DurableConversationStore, router as conv_router
from hinaa_api.routers.resources_router import router as resources_router


def _build_app(root: Path, *, default_quota_bytes: int = 500 * 1024 * 1024) -> TestClient:
    app = FastAPI()
    app.state.resource_library = UniversalResourceLibrary(
        storage_root=root / "lib",
        default_quota_bytes=default_quota_bytes,
    )
    app.state.computer_service = PersistentComputerService(storage_root=root / "comp")
    app.state.conversation_store = DurableConversationStore(storage_root=root / "convs")
    app.include_router(resources_router)
    app.include_router(computer_router)
    app.include_router(conv_router)
    return TestClient(app)


def test_a1_durable_conversations_and_restart(tmp_path: Path) -> None:
    headers = {"X-Tenant-ID": "org_a", "X-User-ID": "unesh"}
    c1 = _build_app(tmp_path)

    # Normal conversation persists with resource ID association
    s = c1.post(
        "/api/v1/conversations/conv-persist-1/sync",
        headers=headers,
        json={
            "title": "Architecture Chat",
            "projectId": "proj-alpha",
            "messages": [
                {
                    "id": "m1",
                    "role": "user",
                    "content": "Review README",
                    "attachments": [{"id": "a1", "backendAssetId": "res-abc123", "name": "README.md"}],
                },
                {"id": "m2", "role": "assistant", "content": "Reviewed README."},
            ],
        },
    )
    assert s.status_code == 200
    assert s.json()["resource_ids"] == ["res-abc123"]

    # Temporary conversation is NEVER written to disk
    tmp_r = c1.post(
        "/api/v1/conversations/conv-temp/sync",
        headers=headers,
        json={"title": "Ephemeral", "temporary": True, "messages": [{"id": "t1", "role": "user", "content": "secret"}]},
    )
    assert tmp_r.status_code == 200
    assert tmp_r.json()["persisted"] is False

    # Restart isolated backend
    del c1
    c2 = _build_app(tmp_path)
    listed = c2.get("/api/v1/conversations", headers=headers).json()
    assert [r["id"] for r in listed] == ["conv-persist-1"]
    assert listed[0]["resource_ids"] == ["res-abc123"]

    msgs = c2.get("/api/v1/conversations/conv-persist-1/messages", headers=headers).json()
    assert len(msgs) == 2
    assert msgs[1]["content"] == "Reviewed README."

    assert c2.patch("/api/v1/conversations/conv-persist-1", headers=headers, json={"title": "Renamed"}).status_code == 200
    assert c2.get("/api/v1/conversations", headers=headers).json()[0]["title"] == "Renamed"
    assert c2.delete("/api/v1/conversations/conv-persist-1", headers=headers).status_code == 200
    assert c2.get("/api/v1/conversations", headers=headers).json() == []


def test_a2_progressive_skills_budget_conflicts_and_verification(tmp_path: Path) -> None:
    c = _build_app(tmp_path)
    # Skill A declares dependency, conflict, required_markers, forbidden_markers
    sk_a = (
        "---\n"
        "name: strict-voice\n"
        "description: Enforce warm voice style\n"
        "version: 1.0.0\n"
        "depends_on: [base-style]\n"
        "conflicts_with: [terse-mode]\n"
        "required_markers: [VERIFIED-SIGN-OFF]\n"
        "forbidden_markers: [FORBIDDEN-SLOP]\n"
        "---\n"
        "# Intro\n" + ("Filler intro line.\n" * 60) +
        "\n# Deployment Checklist\nAlways include VERIFIED-SIGN-OFF and target staging.\n"
    ).encode("utf-8")
    id_a = c.post("/v1/resources/upload", files={"file": ("SKILL.md", sk_a, "text/markdown")}).json()["resource_id"]
    c.post(f"/v1/resources/{id_a}/skill/activate", json={"scope": "library"})

    # Skill B is the dependency
    sk_b = b"---\nname: base-style\ndescription: Base rules\n---\n# Base\nUse clear markdown.\n"
    id_b = c.post("/v1/resources/upload", files={"file": ("SKILL.md", sk_b, "text/markdown")}).json()["resource_id"]
    c.post(f"/v1/resources/{id_b}/skill/activate", json={"scope": "library"})

    # Skill C triggers declared conflict
    sk_c = b"---\nname: terse-mode\ndescription: Ultra terse\n---\n# Terse\nDeployment terse.\n"
    id_c = c.post("/v1/resources/upload", files={"file": ("SKILL.md", sk_c, "text/markdown")}).json()["resource_id"]
    c.post(f"/v1/resources/{id_c}/skill/activate", json={"scope": "library"})

    # Stage 1 discovery returns lightweight metadata only
    disc = c.get("/v1/resources/skills/discover", params={"query": "deployment"}).json()
    assert disc["count"] >= 2
    assert "instructions" not in disc["skills"][0]
    assert any(cf["type"] == "declared_conflict" for cf in disc["conflicts"])

    # Stage 2 progressive load with tight budget selects the matching section (# Deployment Checklist)
    loaded = c.get("/v1/resources/skills/active", params={"query": "deployment", "context_budget_chars": 1200}).json()
    a_loaded = next(s for s in loaded["skills"] if s["resource_id"] == id_a)
    assert "Deployment Checklist" in a_loaded["selected_sections"]
    assert "VERIFIED-SIGN-OFF" in a_loaded["instructions"]

    # Observable verification: passing vs failing output
    v_pass = c.post(
        "/v1/resources/skills/verify-outcome",
        json={"resource_id": id_a, "output_text": "All done. VERIFIED-SIGN-OFF"},
    ).json()
    assert v_pass["stage"] == "VERIFIED"
    assert v_pass["verified"] is True

    v_fail = c.post(
        "/v1/resources/skills/verify-outcome",
        json={"resource_id": id_a, "output_text": "Contains FORBIDDEN-SLOP and missing marker"},
    ).json()
    assert v_fail["stage"] == "FAILED"
    assert v_fail["verified"] is False

    hist = c.get("/v1/resources/skills/history").json()
    stages = {h["stage"] for h in hist["history"]}
    assert {"DISCOVERED", "LOADED", "VERIFIED", "FAILED"}.issubset(stages)


def test_a3_rich_office_sections_and_comparison(tmp_path: Path) -> None:
    c = _build_app(tmp_path)

    # Synthetic .docx with Heading1 + Table
    docx_buf = io.BytesIO()
    with zipfile.ZipFile(docx_buf, "w") as zf:
        zf.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Budget Plan</w:t></w:r></w:p>'
            '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Item</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Cost</w:t></w:r></w:p></w:tc></w:tr>'
            '<w:tr><w:tc><w:p><w:r><w:t>Hosting</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>100</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
            '</w:body></w:document>',
        )
    r_docx = c.post("/v1/resources/upload", files={"file": ("plan.docx", docx_buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}).json()
    assert r_docx["status"] == "READY"
    assert r_docx["doc_meta"]["tables"] == 1
    assert "| Item | Cost |" in c.get(f"/v1/resources/{r_docx['resource_id']}/content").json()["content"]

    # Synthetic .xlsx with Sheet name + formula
    xlsx_buf = io.BytesIO()
    with zipfile.ZipFile(xlsx_buf, "w") as zf:
        zf.writestr("xl/workbook.xml", '<workbook><sheets><sheet name="Revenue"/></sheets></workbook>')
        zf.writestr("xl/sharedStrings.xml", '<sst><si><t>Total</t></si></sst>')
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet><sheetData><row r="1">'
            '<c r="A1" t="s"><v>0</v></c>'
            '<c r="B1"><f>SUM(B2:B5)</f><v>420</v></c>'
            '</row></sheetData></worksheet>',
        )
    r_xlsx = c.post("/v1/resources/upload", files={"file": ("rev.xlsx", xlsx_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}).json()
    assert r_xlsx["status"] == "READY"
    assert r_xlsx["doc_meta"]["formulas"] == 1
    assert "SUM(B2:B5)" in c.get(f"/v1/resources/{r_xlsx['resource_id']}/content").json()["content"]

    # Cross-document comparison + sections
    d1 = c.post("/v1/resources/upload", files={"file": ("a.md", b"# Overview\nalpha shared token\n# OnlyA\nuniqueA\n", "text/markdown")}).json()["resource_id"]
    d2 = c.post("/v1/resources/upload", files={"file": ("b.md", b"# Overview\nbeta shared token\n# OnlyB\nuniqueB\n", "text/markdown")}).json()["resource_id"]
    secs = c.get(f"/v1/resources/{d1}/sections").json()
    assert secs["count"] == 2
    assert "§ Overview" in secs["sections"][0]["citation"]
    cmp = c.post("/v1/resources/compare", json={"resource_ids": [d1, d2]}).json()
    assert cmp["shared_headings"] == ["Overview"]
    assert cmp["unique_headings_by_resource"][d1] == ["OnlyA"]
    assert cmp["lexical_jaccard_similarity"] > 0


def test_a4_quotas_duplicates_cleanup_and_resumable_upload(tmp_path: Path) -> None:
    c = _build_app(tmp_path, default_quota_bytes=2048)

    # First upload succeeds; identical duplicate is detected
    payload = b"hello world " * 40  # 480 bytes
    r1 = c.post("/v1/resources/upload", files={"file": ("one.txt", payload, "text/plain")}).json()
    r2 = c.post("/v1/resources/upload", files={"file": ("two.txt", payload, "text/plain")}).json()
    assert r2["duplicate_of"] == r1["resource_id"]

    # Exceeding quota returns HTTP 507 gracefully without deleting existing resources
    big = b"X" * 2000
    over = c.post("/v1/resources/upload", files={"file": ("too_big.txt", big, "text/plain")})
    assert over.status_code == 507
    assert c.get(f"/v1/resources/{r1['resource_id']}").status_code == 200

    # Temp render cleanup removes ONLY _temp_renders files
    temp_file = tmp_path / "lib" / "_temp_renders" / "scratch.tmp"
    temp_file.write_bytes(b"temp1234")
    cl = c.post("/v1/resources/storage/cleanup-temp").json()
    assert cl["removed_files"] == 1
    assert c.get(f"/v1/resources/{r1['resource_id']}").status_code == 200

    # Resumable chunked upload with SHA-256 verification
    c.patch("/v1/resources/storage/quota", json={"quota_bytes": 100_000})
    full = b"CHUNKED-PART-1|" + b"CHUNKED-PART-2|" + b"CHUNKED-END"
    sha = hashlib.sha256(full).hexdigest()
    init = c.post("/v1/resources/uploads/init", json={"filename": "streamed.txt", "total_bytes": len(full), "expected_sha256": sha}).json()
    uid = init["upload_id"]
    p1 = c.patch(f"/v1/resources/uploads/{uid}?offset=0", content=full[:15])
    assert p1.status_code == 200
    # Out-of-order offset rejected with 409
    assert c.patch(f"/v1/resources/uploads/{uid}?offset=0", content=full[15:]).status_code == 409
    p2 = c.patch(f"/v1/resources/uploads/{uid}?offset=15", content=full[15:])
    assert p2.status_code == 200
    done = c.post(f"/v1/resources/uploads/{uid}/complete")
    assert done.status_code == 200
    rid = done.json()["resource"]["resource_id"]
    assert c.get(f"/v1/resources/{rid}/content").json()["content"] == full.decode("utf-8")


def test_a5_stateful_terminal_tabs_and_websocket(tmp_path: Path) -> None:
    c = _build_app(tmp_path)
    c.post("/v1/computer/projects/proj-term/mkdir", json={"path": "sub"})
    c.put("/v1/computer/projects/proj-term/file", json={"path": "sub/hello.txt", "content": "ok"})

    tabs = c.get("/v1/computer/projects/proj-term/terminals").json()["terminals"]
    assert len(tabs) == 1
    t1 = tabs[0]["tab_id"]

    # Create second independent tab
    t2 = c.post("/v1/computer/projects/proj-term/terminals", json={"title": "Logs"}).json()["terminal"]["tab_id"]
    assert t2 != t1

    # Escape attempt rejected cleanly
    esc = c.post(f"/v1/computer/projects/proj-term/terminals/{t1}/exec", json={"command": "cd ../../etc"}).json()["entry"]
    assert esc["exit_code"] == 126
    assert "WORKSPACE_ESCAPE_REJECTED" in esc["stderr"]

    # WebSocket stateful cd + export + ready handshake
    with c.websocket_connect(f"/v1/computer/projects/proj-term/terminals/{t1}/ws") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_json({"command": "cd sub"})
        assert ws.receive_json()["type"] == "running"
        out_cd = ws.receive_json()
        assert out_cd["type"] == "output"
        assert out_cd["entry"]["cwd"] == "sub"
        ws.send_json({"command": "export FOO=bar"})
        assert ws.receive_json()["type"] == "running"
        out_exp = ws.receive_json()
        assert out_exp["entry"]["exit_code"] == 0

    # Verify t1 persisted cwd='sub' while t2 stayed at '.'
    refreshed = {t["tab_id"]: t for t in c.get("/v1/computer/projects/proj-term/terminals").json()["terminals"]}
    assert refreshed[t1]["cwd"] == "sub"
    assert refreshed[t1]["env"]["FOO"] == "bar"
    assert refreshed[t2]["cwd"] == "."


def test_website_builder_and_anti_forge_guardrails(monkeypatch, tmp_path: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hinaa_api.agent.live_agentic_service import build_agentic_system_prompt
    from hinaa_api.config import get_settings
    from hinaa_api.routers.motion_code_router import _DIRECTOR_SYSTEM
    from hinaa_api.routers.web_v2_storage_router import create_web_v2_storage_router
    import hinaa_api.routers.web_v2_storage_router as w2_mod
    import hinaa_api.services as svc_mod

    assert "build_page" in _DIRECTOR_SYSTEM
    assert "/forge" in _DIRECTOR_SYSTEM and "NEVER" in _DIRECTOR_SYSTEM
    assert "/forge" in build_agentic_system_prompt("build website", native_tools=False)
    assert "/forge" in build_agentic_system_prompt("build website", native_tools=True)

    captured: dict[str, object] = {}

    class _FakeLLM:
        model = "gpt-6.2-sol"

        async def complete_raw_agentic(self, *, system_prompt: str, user_prompt: str, max_tokens: int = 8000):
            captured["system_prompt"] = system_prompt
            captured["user_prompt"] = user_prompt
            captured["max_tokens"] = max_tokens
            return (
                '{"thought":"Build 6-page prototype","plan":[{"title":"Build SPA routes","done":true}],'
                '"summary":"Built 6-page LBEF prototype","files":[{"path":"index.html","content":"<!doctype html><html><head><title>LBEF Prototype</title></head><body><nav><a href=\\"#programmes\\">Explore Programmes</a></nav></body></html>"}],"done":true}'
            )

    monkeypatch.setattr(
        w2_mod,
        "resolve_user_facing_primary",
        lambda *_a, **_kw: ("openai-responses", "gpt-6.2-sol", False),
    )
    monkeypatch.setattr(
        svc_mod.ProviderRouter,
        "llm",
        lambda self, mode, model: _FakeLLM(),
    )

    app = FastAPI()
    app.include_router(create_web_v2_storage_router(settings=get_settings()))
    tc = TestClient(app)
    resp = tc.post(
        "/api/v1/build/agent-step",
        json={"goal": "Build a 6-page LBEF College website prototype", "files": [], "plan": [], "log": [], "console": [], "step": 1, "maxSteps": 2},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["result"]["files"][0]["path"] == "index.html"
    assert "Explore Programmes" in body["result"]["files"][0]["content"]
    assert captured["max_tokens"] == 16000
    assert "#programmes" in str(captured["system_prompt"])
    assert "prefers-reduced-motion" in str(captured["system_prompt"])


def test_3d_2d_motion_engine_and_director_memory_integration() -> None:
    from hinaa_api.routers.motion_code_router import (
        DirectorStepIn,
        _DIRECTOR_SYSTEM,
        _MOTION_CODE_SYSTEM,
        build_director_user_prompt,
    )

    for token in (
        "cam3d",
        "world3d",
        "w.prism",
        "w.torus",
        "w.cube",
        "w.ribbon",
        "w.card",
        "grid3d",
        "starfield3d",
        "orbitRings3d",
        "layers(",
        "mountains(",
        "cityline(",
        "character2d(",
        "glassCard(",
        "textBlock(",
    ):
        assert token in _MOTION_CODE_SYSTEM, f"Missing {token} in _MOTION_CODE_SYSTEM"

    for tool_name in ("save_memory", "recall_memory", "schedule_autopilot"):
        assert tool_name in _DIRECTOR_SYSTEM, f"Missing {tool_name} in _DIRECTOR_SYSTEM"

    prompt = build_director_user_prompt(
        DirectorStepIn(
            conversation=[{"role": "user", "content": "Animate a 3D orbital crystal scene"}],
            activeMemories=[
                {"scope": "user", "memory_type": "preference", "content": "Prefer 60fps 3D orbital cores over text-only slides"},
                {"scope": "project", "memory_type": "instruction", "content": "Use obsidian #070914 background"},
            ],
            step=1,
            maxSteps=10,
        )
    )
    assert "RECALLED USER & PROJECT MEMORIES" in prompt
    assert "Prefer 60fps 3D orbital cores" in prompt
    assert "[PROJECT/INSTRUCTION] Use obsidian #070914 background" in prompt


