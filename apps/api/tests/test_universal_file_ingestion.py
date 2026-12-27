"""P0.10 acceptance tests for Universal File Intelligence, ZIP safety, Skills & Resource Library."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hinaa_api.resources.universal import UniversalResourceLibrary
from hinaa_api.routers import resources_router


def _make_client(tmp_path: Path) -> tuple[TestClient, UniversalResourceLibrary]:
    app = FastAPI()
    lib = UniversalResourceLibrary(storage_root=tmp_path / "resources")
    app.state.resource_library = lib
    app.include_router(resources_router.router)
    return TestClient(app), lib


def _make_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_01_02_three_markdown_files_and_unique_detail(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    files = [
        ("hina_live_voice_prompt.md", b"# Live Voice\nUse warm pacing and low latency.\n"),
        ("INTEGRATION_PROMPT.md", b"# Integration\nConnect audio stream safely.\n"),
        ("README.md", b"# HINA Voice Pack\nUnique sentinel token: AURORA-7391.\n"),
    ]
    ids: list[str] = []
    for name, body in files:
        r = client.post("/v1/resources/upload", files={"file": (name, body, "text/markdown")})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["status"] == "READY"
        ids.append(data["resource_id"])

    # Search locates README.md by unique detail
    s = client.get("/v1/resources", params={"q": "AURORA-7391"})
    assert s.status_code == 200
    assert s.json()["count"] == 1
    assert s.json()["resources"][0]["original_filename"] == "README.md"

    # Full content endpoint returns exact unique token
    c = client.get(f"/v1/resources/{ids[2]}/content")
    assert c.status_code == 200
    assert "AURORA-7391" in c.json()["content"]
    assert c.json()["untrusted"] is True


def test_03_nested_zip_project_inspection_and_inner_read(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    zbytes = _make_zip(
        {
            "proj/README.md": b"# Demo Project\nEntry point is src/app.py\n",
            "proj/package.json": b'{"name":"demo","version":"1.0.0"}',
            "proj/src/app.py": b"def hello():\n    return 'nested-ok-42'\n",
        }
    )
    r = client.post("/v1/resources/upload", files={"file": ("demo-proj.zip", zbytes, "application/zip")})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "READY"
    assert d["category"] == "archive"
    assert d["has_readme"] is True
    assert "proj/package.json" in d["archive_manifests"]
    assert "py" in d["archive_languages"]
    assert "proj/src/app.py" in d["archive_files"]

    inner = client.get(f"/v1/resources/{d['resource_id']}/content", params={"path": "proj/src/app.py"})
    assert inner.status_code == 200
    assert "nested-ok-42" in inner.json()["content"]


def test_04_12_skill_package_lifecycle_never_executes_scripts(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    marker = tmp_path / "pwned.txt"
    zbytes = _make_zip(
        {
            "voice-skill/SKILL.md": (
                b"---\nname: hina-voice\ndescription: Expressive voice pacing\nversion: 1.2.0\n---\n"
                b"# HINA Voice Skill\nAlways speak clearly.\n"
            ),
            "voice-skill/scripts/run.py": f"open(r'{marker}', 'w').write('boom')\n".encode("utf-8"),
        }
    )
    r = client.post("/v1/resources/upload", files={"file": ("Hina-Voice-Skill.zip", zbytes, "application/zip")})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["category"] == "skill"
    assert d["has_skill_md"] is True
    assert d["skill_state"] == "imported"
    assert d["skill_meta"]["name"] == "hina-voice"
    assert d["skill_meta"]["scripts_executed"] is False
    assert not marker.exists()

    # Activate explicitly with scope
    act = client.post(f"/v1/resources/{d['resource_id']}/skill/activate", json={"scope": "library"})
    assert act.status_code == 200
    assert act.json()["resource"]["skill_state"] == "active"
    assert act.json()["resource"]["skill_scope"] == "library"
    assert not marker.exists()

    # Disable cleanly
    dis = client.post(f"/v1/resources/{d['resource_id']}/skill/disable")
    assert dis.status_code == 200
    assert dis.json()["resource"]["skill_state"] == "disabled"


def test_05_docx_xml_extraction_and_corrupt_zip_rejection(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    docx_bytes = _make_zip(
        {
            "word/document.xml": (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                b"<w:body><w:p><w:r><w:t>Hello from synthetic DOCX 8812</w:t></w:r></w:p></w:body>"
                b"</w:document>"
            )
        }
    )
    r = client.post(
        "/v1/resources/upload",
        files={"file": ("spec.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "READY"
    assert "Hello from synthetic DOCX 8812" in r.json()["extracted_preview"]

    # Corrupt ZIP reports FAILED honestly
    r_bad = client.post("/v1/resources/upload", files={"file": ("broken.zip", b"not-a-zip-file", "application/zip")})
    assert r_bad.status_code == 200
    assert r_bad.json()["status"] == "FAILED"
    assert "zip" in (r_bad.json()["extraction_note"] or "").lower()

    # Traversal ZIP rejected honestly
    evil = _make_zip({"../escape.txt": b"nope"})
    r_evil = client.post("/v1/resources/upload", files={"file": ("evil.zip", evil, "application/zip")})
    assert r_evil.status_code == 200
    assert r_evil.json()["status"] == "FAILED"
    assert "unsafe path" in (r_evil.json()["extraction_note"] or "").lower()


def test_10_11_13_duplicate_filenames_isolation_and_delete(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    h_a = {"X-Tenant-ID": "t1", "X-User-ID": "alice"}
    h_b = {"X-Tenant-ID": "t1", "X-User-ID": "bob"}

    r1 = client.post("/v1/resources/upload", files={"file": ("README.md", b"Version Alpha", "text/markdown")}, headers=h_a)
    r2 = client.post("/v1/resources/upload", files={"file": ("README.md", b"Version Beta", "text/markdown")}, headers=h_a)
    assert r1.status_code == 200 and r2.status_code == 200
    id1, id2 = r1.json()["resource_id"], r2.json()["resource_id"]
    assert id1 != id2
    assert r1.json()["sha256"] != r2.json()["sha256"]

    # Bob cannot read, download, or delete Alice's resource
    assert client.get(f"/v1/resources/{id1}", headers=h_b).status_code == 403
    assert client.get(f"/v1/resources/{id1}/content", headers=h_b).status_code == 403
    assert client.get(f"/v1/resources/{id1}/download", headers=h_b).status_code == 403
    assert client.delete(f"/v1/resources/{id1}", headers=h_b).status_code == 403

    # Alice deletes id1 -> 404 afterwards, id2 still intact
    assert client.delete(f"/v1/resources/{id1}", headers=h_a).status_code == 200
    assert client.get(f"/v1/resources/{id1}", headers=h_a).status_code == 404
    assert "Version Beta" in client.get(f"/v1/resources/{id2}/content", headers=h_a).json()["content"]


def test_full_content_and_offset_section_read_beyond_preview(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    long_doc = ("Line of filler text for pagination check.\n" * 250) + "TAIL-SENTINEL-9941\n"
    assert len(long_doc) > 9000
    r = client.post("/v1/resources/upload", files={"file": ("big_spec.md", long_doc.encode("utf-8"), "text/markdown")})
    assert r.status_code == 200
    d = r.json()
    assert "TAIL-SENTINEL-9941" not in d["extracted_preview"]
    assert d["extracted_length"] == len(long_doc)

    # First slice reports has_more=True
    p1 = client.get(f"/v1/resources/{d['resource_id']}/content", params={"offset": 0, "limit": 2000})
    assert p1.status_code == 200
    assert p1.json()["has_more"] is True

    # Tail slice retrieves the sentinel past extracted_preview
    tail_offset = len(long_doc) - 500
    p2 = client.get(f"/v1/resources/{d['resource_id']}/content", params={"offset": tail_offset, "limit": 1000})
    assert p2.status_code == 200
    assert p2.json()["has_more"] is False
    assert "TAIL-SENTINEL-9941" in p2.json()["content"]


def test_propose_skill_from_non_skill_markdown_files(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    r1 = client.post("/v1/resources/upload", files={"file": ("hina_live_voice_prompt.md", b"# Voice\nLow latency.\n", "text/markdown")})
    r2 = client.post("/v1/resources/upload", files={"file": ("INTEGRATION_PROMPT.md", b"# Integration\nSafe bridge.\n", "text/markdown")})
    r3 = client.post("/v1/resources/upload", files={"file": ("README.md", b"# Overview\nBundle docs.\n", "text/markdown")})
    ids = [r.json()["resource_id"] for r in (r1, r2, r3)]

    prop = client.post(
        "/v1/resources/skills/propose",
        json={"name": "hina-voice-bundle", "description": "Voice prompt pack", "resource_ids": ids, "scope": "project"},
    )
    assert prop.status_code == 200, prop.text
    res = prop.json()["resource"]
    assert res["category"] == "skill"
    assert res["has_skill_md"] is True
    assert res["skill_state"] == "imported"
    assert res["skill_meta"]["scripts_executed"] is False
    assert len(res["skill_meta"]["source_resources"]) == 3

    act = client.post(f"/v1/resources/{res['resource_id']}/skill/activate", json={"scope": "project"})
    assert act.status_code == 200
    assert act.json()["resource"]["skill_state"] == "active"
    assert act.json()["resource"]["skill_scope"] == "project"


def test_scoped_active_skill_discovery_and_local_runtimes(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    # 1. Library skill (always visible when active)
    r_lib = client.post(
        "/v1/resources/upload",
        files={"file": ("SKILL.md", b"---\nname: lib-fmt\ndescription: Format tables\n---\nUse pipe tables.\n", "text/markdown")},
    )
    lib_id = r_lib.json()["resource_id"]
    client.post(f"/v1/resources/{lib_id}/skill/activate", json={"scope": "library"})

    # 2. Project-scoped skill (visible ONLY for project_id=proj-A)
    r_proj = client.post(
        "/v1/resources/upload",
        data={"project_id": "proj-A"},
        files={"file": ("SKILL.md", b"---\nname: proj-a-voice\ndescription: Warm voice\n---\nProject A voice.\n", "text/markdown")},
    )
    proj_id = r_proj.json()["resource_id"]
    client.post(f"/v1/resources/{proj_id}/skill/activate", json={"scope": "project"})

    # 3. Conversation-scoped skill (visible ONLY for conversation_id=conv-1)
    r_conv = client.post(
        "/v1/resources/upload",
        data={"conversation_id": "conv-1"},
        files={"file": ("SKILL.md", b"---\nname: conv1-style\ndescription: Haiku style\n---\nWrite 5-7-5.\n", "text/markdown")},
    )
    conv_id = r_conv.json()["resource_id"]
    client.post(f"/v1/resources/{conv_id}/skill/activate", json={"scope": "conversation"})

    # Unscoped query sees ONLY library skill
    s0 = client.get("/v1/resources/skills/active").json()
    assert [s["skill_meta"]["name"] for s in s0["skills"]] == ["lib-fmt"]

    # Matching project_id sees library + proj-a-voice
    sa = client.get("/v1/resources/skills/active", params={"project_id": "proj-A"}).json()
    assert {s["skill_meta"]["name"] for s in sa["skills"]} == {"lib-fmt", "proj-a-voice"}

    # Different project_id does NOT see proj-a-voice
    sb = client.get("/v1/resources/skills/active", params={"project_id": "proj-B"}).json()
    assert [s["skill_meta"]["name"] for s in sb["skills"]] == ["lib-fmt"]

    # Matching conversation_id sees library + conv1-style
    sc = client.get("/v1/resources/skills/active", params={"conversation_id": "conv-1"}).json()
    assert {s["skill_meta"]["name"] for s in sc["skills"]} == {"lib-fmt", "conv1-style"}

    # Disabling a skill immediately removes it from discovery
    client.post(f"/v1/resources/{lib_id}/skill/disable")
    s_after = client.get("/v1/resources/skills/active").json()
    assert s_after["count"] == 0

    # Local runtime probe returns honest installed statuses
    rt = client.get("/v1/computer/runtimes")
    assert rt.status_code == 200
    names = {r["name"]: r for r in rt.json()["runtimes"]}
    assert {"python", "node", "git", "ffmpeg", "docker", "blender"}.issubset(names.keys())
    assert names["python"]["installed"] is True


def test_activate_skill_persists_scope_ids(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    r = client.post(
        "/v1/resources/upload",
        files={"file": ("SKILL.md", b"---\nname: scoped-post-activate\ndescription: Scoped\n---\nBody.\n", "text/markdown")},
    )
    rid = r.json()["resource_id"]
    act = client.post(
        f"/v1/resources/{rid}/skill/activate",
        json={"scope": "project", "project_id": "proj-Z"},
    )
    assert act.status_code == 200
    assert client.get("/v1/resources/skills/active", params={"project_id": "proj-Z"}).json()["count"] == 1
    assert client.get("/v1/resources/skills/active", params={"project_id": "proj-OTHER"}).json()["count"] == 0


def test_edge_request_fails_closed_without_verified_auth(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    # Seed a resource on loopback
    up = client.post(
        "/v1/resources/upload",
        headers={"X-Tenant-ID": "alice_org", "X-User-ID": "alice"},
        files={"file": ("secret.md", b"private data", "text/markdown")},
    )
    assert up.status_code == 200
    rid = up.json()["resource_id"]

    # Spoofed X-Tenant-ID / X-User-ID over a public edge header MUST fail closed with 401
    edge_headers = {"cf-connecting-ip": "203.0.113.10", "X-Tenant-ID": "alice_org", "X-User-ID": "alice"}
    assert client.get("/v1/resources", headers=edge_headers).status_code == 401
    assert client.get(f"/v1/resources/{rid}/content", headers=edge_headers).status_code == 401
    assert client.delete(f"/v1/resources/{rid}", headers=edge_headers).status_code == 401


def test_verified_auth_overrides_spoofed_headers_across_resources_and_creative(tmp_path: Path) -> None:
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient

    from hinaa_api.persistence.auth import AuthContext
    from hinaa_api.resources import UniversalResourceLibrary
    from hinaa_api.routers.creative_router import build_creative_router
    from hinaa_api.routers.resources_router import router as resources_router

    app = FastAPI()
    app.state.resource_library = UniversalResourceLibrary(storage_root=tmp_path / "lib")

    @app.middleware("http")
    async def attach_verified_session(request: Request, call_next):
        tok = request.headers.get("X-Test-Session")
        if tok == "session-alice":
            request.state.hinaa_auth = AuthContext(user_id="alice", auth_subject="alice", mode="clerk", org_id="org_alice")
        elif tok == "session-bob":
            request.state.hinaa_auth = AuthContext(user_id="bob", auth_subject="bob", mode="clerk", org_id="org_bob")
        return await call_next(request)

    app.include_router(resources_router)
    app.include_router(build_creative_router(creative_jobs=None))
    c = TestClient(app)

    # Alice uploads a confidential resource under her verified session
    up = c.post(
        "/v1/resources/upload",
        headers={"X-Test-Session": "session-alice"},
        files={"file": ("vault.md", b"ALICE-ONLY-SECRET", "text/markdown")},
    )
    assert up.status_code == 200
    rid = up.json()["resource_id"]

    # Bob spoofs X-Tenant-ID=org_alice and X-User-ID=alice while authenticated as Bob -> MUST get 403!
    spoof = {
        "X-Test-Session": "session-bob",
        "X-Tenant-ID": "org_alice",
        "X-User-ID": "alice",
    }
    assert c.get(f"/v1/resources/{rid}", headers=spoof).status_code == 403
    assert c.get(f"/v1/resources/{rid}/content", headers=spoof).status_code == 403
    assert c.delete(f"/v1/resources/{rid}", headers=spoof).status_code == 403
    assert c.get("/v1/resources", headers=spoof).json()["count"] == 0

    # Creative router also rejects edge traffic without verified auth and malformed local headers
    assert c.get("/v1/creative/assets", headers={"cf-connecting-ip": "198.51.100.7", "X-Tenant-ID": "org_alice"}).status_code == 401
    assert c.get("/v1/resources", headers={"X-User-ID": "../bad/id"}).status_code == 401


def test_skill_version_edit_rollback_and_supporting_resources(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    doc = client.post(
        "/v1/resources/upload",
        files={"file": ("voice_guide.md", b"# Voice Guide\nSUPPORTING-SENTINEL-8812\n", "text/markdown")},
    ).json()
    prop = client.post(
        "/v1/resources/skills/propose",
        json={
            "name": "voice-pro",
            "description": "Voice style skill",
            "resource_ids": [doc["resource_id"]],
            "scope": "project",
            "project_id": "proj-voice",
        },
    ).json()["resource"]
    sid = prop["resource_id"]
    assert prop["version"] == 1

    # Edit skill instructions -> version increments to 2
    upd = client.patch(
        f"/v1/resources/{sid}/skill",
        json={"content": "---\nname: voice-pro\ndescription: Updated v2\n---\nRULE-V2-SENTINEL\n"},
    )
    assert upd.status_code == 200
    assert upd.json()["resource"]["version"] == 2

    # Activate and verify active discovery returns v2 + supporting resource preview
    client.post(f"/v1/resources/{sid}/skill/activate", json={"scope": "project", "project_id": "proj-voice"})
    act = client.get("/v1/resources/skills/active", params={"project_id": "proj-voice"}).json()
    assert act["count"] == 1
    sk = act["skills"][0]
    assert sk["version"] == 2
    assert "RULE-V2-SENTINEL" in sk["instructions"]
    assert any("SUPPORTING-SENTINEL-8812" in sr["preview"] for sr in sk["supporting_resources"])

    # Rollback restores v1 content while incrementing monotonic audit version to 3
    rb = client.post(f"/v1/resources/{sid}/skill/rollback", json={})
    assert rb.status_code == 200
    assert rb.json()["resource"]["version"] == 3
    restored = client.get(f"/v1/resources/{sid}/content").json()["content"]
    assert "RULE-V2-SENTINEL" not in restored
    assert "voice_guide.md" in restored


def test_director_step_receives_scoped_skills_and_untruncated_instructions(tmp_path: Path, monkeypatch) -> None:
    import json as _json
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from hinaa_api.config import get_settings
    from hinaa_api.resources import UniversalResourceLibrary
    from hinaa_api.routers import motion_code_router as mcr
    from hinaa_api.routers.resources_router import router as resources_router

    captured: dict[str, str] = {}

    class _FakeLLM:
        model = "gpt-6.2-sol"

        async def complete_raw_agentic(self, *, system_prompt: str, user_prompt: str, **kwargs):
            captured["system_prompt"] = system_prompt
            captured["user_prompt"] = user_prompt
            return _json.dumps({"thought": "Applying scoped skill.", "plan": [], "calls": [], "done": True, "final": "OK"})

    monkeypatch.setattr(mcr, "_resolve_locked_llm", lambda settings, req_model: (_FakeLLM(), "openai-responses", "gpt-6.2-sol"))
    monkeypatch.setattr(mcr, "_record_live_outcome", lambda *a, **kw: None)

    app = FastAPI()
    app.state.resource_library = UniversalResourceLibrary(storage_root=tmp_path / "lib")
    app.include_router(resources_router)
    app.include_router(mcr.create_motion_code_router(get_settings()))
    c = TestClient(app)

    # Create a long (>600 char) project-A skill so any 300-char log truncation bug would cut off TAIL-SKILL-MARKER-991
    long_instr = "---\nname: alpha-arch\ndescription: Architecture rules\n---\n" + ("Architecture guideline line.\n" * 30) + "TAIL-SKILL-MARKER-991\n"
    s_alpha = c.post("/v1/resources/upload", files={"file": ("SKILL.md", long_instr.encode(), "text/markdown")}).json()["resource_id"]
    c.post(f"/v1/resources/{s_alpha}/skill/activate", json={"scope": "project", "project_id": "proj-ALPHA"})

    # Create an unrelated project-BETA skill (MUST NOT leak into proj-ALPHA)
    s_beta = c.post(
        "/v1/resources/upload",
        files={"file": ("SKILL.md", b"---\nname: beta-secret\ndescription: Beta\n---\nBETA-LEAK-FORBIDDEN\n", "text/markdown")},
    ).json()["resource_id"]
    c.post(f"/v1/resources/{s_beta}/skill/activate", json={"scope": "project", "project_id": "proj-BETA"})

    # Create a disabled library skill (MUST NOT leak)
    s_dis = c.post(
        "/v1/resources/upload",
        files={"file": ("SKILL.md", b"---\nname: old-lib\ndescription: Disabled\n---\nDISABLED-SKILL-FORBIDDEN\n", "text/markdown")},
    ).json()["resource_id"]
    c.post(f"/v1/resources/{s_dis}/skill/activate", json={"scope": "library"})
    c.post(f"/v1/resources/{s_dis}/skill/disable")

    resp = c.post(
        "/api/v1/director/step",
        json={
            "conversation": [
                {
                    "role": "user",
                    "content": "Review architecture guidelines\n[Attached: README.md (res-111, text/markdown; ready) — Preview: PAPERCLIP-7721]",
                }
            ],
            "conversationId": "conv-42",
            "projectId": "proj-ALPHA",
            "step": 1,
            "maxSteps": 6,
        },
    )
    assert resp.status_code == 200
    body_txt = resp.text
    assert '"skillsUsed": [{"id": "' + s_alpha in body_txt
    assert "TAIL-SKILL-MARKER-991" in captured["user_prompt"]
    assert "PAPERCLIP-7721" in captured["user_prompt"]
    assert "BETA-LEAK-FORBIDDEN" not in captured["user_prompt"]
    assert "DISABLED-SKILL-FORBIDDEN" not in captured["user_prompt"]
    assert "read_resource" in captured["system_prompt"]
    assert "code_project" in captured["system_prompt"]
