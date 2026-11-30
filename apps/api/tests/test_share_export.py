"""Tests for P31 self-contained Share Preview & Export ZIP bundle, manifest ledger, and SSE preview routes."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hinaa_api.harness.loop_events import EVENT_BUS
from hinaa_api.harness.loop_tools import validate_action
from hinaa_api.harness.share_export import build_share_export_bundle, load_export_manifest
from hinaa_api.harness.tool_surface import build_surface
from hinaa_api.routers.loop_router import exports_router, router as loop_router


def test_build_share_export_bundle_self_contained_zip_and_manifest(tmp_path: Path, monkeypatch) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir(parents=True, exist_ok=True)
    html_file = site_dir / "index.html"
    css_file = site_dir / "styles.css"
    js_file = site_dir / "app.js"
    mp4_file = tmp_path / "reel.mp4"
    html_file.write_text(
        '<!doctype html><html><head><link rel="stylesheet" href="styles.css" /></head>'
        '<body><h1>HINA Demo</h1><script src="app.js"></script></body></html>',
        encoding="utf-8",
    )
    css_file.write_text("body { background: #0f172a; color: #f8fafc; }", encoding="utf-8")
    js_file.write_text("console.log('ready');", encoding="utf-8")
    mp4_bytes = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"M" * 512
    mp4_file.write_bytes(mp4_bytes)

    exports_tmp = tmp_path / "exports"
    res = build_share_export_bundle(
        title="HINA Showcase",
        slug="hina_showcase",
        files=[html_file, css_file, js_file, mp4_file],
        task_id="task_p31_demo",
        dest_dir=exports_tmp,
    )

    assert res["status"] == "success"
    zip_path = Path(res["zip_path"])
    assert zip_path.exists()
    assert res["zip_sha256"] == hashlib.sha256(zip_path.read_bytes()).hexdigest()

    # Check manifest.jsonl logged cleanly
    manifest_items = load_export_manifest(exports_tmp)
    assert len(manifest_items) == 1
    assert manifest_items[0]["export_id"] == res["export_id"]

    # Check standalone self-contained ZIP contains inlined CSS/JS, MP4, manifest.json, and share_preview.html
    with zipfile.ZipFile(io.BytesIO(zip_path.read_bytes()), "r") as zf:
        names = set(zf.namelist())
        assert {"index.html", "reel.mp4", "manifest.json", "share_preview.html"} <= names
        inlined_html = zf.read("index.html").decode("utf-8")
        assert "<style>" in inlined_html and "#0f172a" in inlined_html
        assert "<script>" in inlined_html and "console.log('ready')" in inlined_html
        assert zf.read("reel.mp4") == mp4_bytes


def test_loop_export_and_share_preview_routes(tmp_path: Path, monkeypatch) -> None:
    # Point runtime project root / exports cleanly to tmp_path so tests leave zero repo clutter
    from hinaa_api.harness import share_export
    from hinaa_api.routers import loop_router as lr_mod

    ws = tmp_path / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "index.html").write_text("<!doctype html><html><body><h1>Live Preview</h1></body></html>", encoding="utf-8")
    (ws / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42mp42isom" + b"Z" * 128)

    spec_dir = tmp_path / "loop_state"
    spec_dir.mkdir(parents=True, exist_ok=True)
    task_id = "loop_p31_route"
    (spec_dir / f"{task_id}_spec.json").write_text(
        json.dumps({"task_id": task_id, "goal_title": "Demo", "verification_command": ["true"], "workspace_dir": str(ws)}),
        encoding="utf-8",
    )

    class _StubEngine:
        base_dir = spec_dir

    monkeypatch.setattr(lr_mod, "get_loop_engine", lambda: _StubEngine())
    exports_tmp = tmp_path / "exports"
    monkeypatch.setattr(share_export, "exports_dir", lambda dest_dir=None: (exports_tmp.mkdir(parents=True, exist_ok=True) or exports_tmp))

    app = FastAPI()
    app.include_router(loop_router)
    app.include_router(exports_router)
    client = TestClient(app)

    # Preview file confined & path escape blocked
    ok_prev = client.get(f"/api/loop/{task_id}/preview-file?path=index.html")
    assert ok_prev.status_code == 200
    assert "Live Preview" in ok_prev.text

    esc_prev = client.get(f"/api/loop/{task_id}/preview-file?path=../secret.txt")
    assert esc_prev.status_code == 403

    # Export ZIP route -> Share Preview -> Download ZIP
    exp_resp = client.post(f"/api/loop/{task_id}/export-zip", json={"title": "Route Showcase"})
    assert exp_resp.status_code == 200
    exp_data = exp_resp.json()
    eid = exp_data["export_id"]

    share_resp = client.get(f"/api/exports/{eid}/preview")
    assert share_resp.status_code == 200
    assert "Route Showcase" in share_resp.text
    assert "<video" in share_resp.text
    assert "<iframe" in share_resp.text

    dl_resp = client.get(f"/api/exports/{eid}/download")
    assert dl_resp.status_code == 200
    assert dl_resp.headers["content-type"] == "application/zip"
    assert dl_resp.headers["x-hinaa-sha256"] == hashlib.sha256(dl_resp.content).hexdigest()


def test_export_share_bundle_on_runtime_a_surface_and_rejected_when_unwired() -> None:
    surface = {s.name: s for s in build_surface()}
    assert "export_share_bundle" in surface
    ok_spec, _, err = validate_action(
        {"type": "export_share_bundle", "title": "T", "files": ["index.html"], "confirm": True},
        surface=surface,
    )
    assert ok_spec is not None and err is None

    bad_spec, _, bad_err = validate_action(
        {"type": "export_share_bundle", "title": "T", "files": ["index.html"], "confirm": True},
        surface={s.name: s for s in build_surface(enabled={"read_file"})},
    )
    assert bad_spec is None and bad_err and "unknown action type" in bad_err
