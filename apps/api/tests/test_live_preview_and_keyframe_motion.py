from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_workspace_preview_endpoint_serves_html_and_blocks_escape(tmp_path, monkeypatch) -> None:
    from hinaa_api.main import app

    (tmp_path / "demo_site.html").write_text("<html><body><h1>LBEF Live Preview</h1></body></html>", encoding="utf-8")
    (tmp_path / ".env.local").write_text("SECRET_KEY=do_not_leak", encoding="utf-8")
    monkeypatch.setenv("HINAA_LOCAL_WORKSPACE_DIR", str(tmp_path))

    client = TestClient(app)
    res = client.get("/api/v1/workspace/preview/demo_site.html")
    assert res.status_code == 200
    assert "LBEF Live Preview" in res.text
    assert "no-store" in res.headers.get("cache-control", "")
    assert "frame-ancestors" in res.headers.get("content-security-policy", "")

    res_q = client.get("/api/v1/workspace/preview", params={"file": "demo_site.html"})
    assert res_q.status_code == 200
    assert "LBEF Live Preview" in res_q.text

    # Rejects traversal & secrets/dotfiles & forbidden extensions
    assert client.get("/api/v1/workspace/preview/.env.local").status_code in (400, 403, 404)
    assert client.get("/api/v1/workspace/preview", params={"file": "../../secret.html"}).status_code in (400, 403, 404)
    assert client.get("/api/v1/workspace/preview", params={"file": ".env.local"}).status_code in (400, 403, 404)


def test_animate_keyframe_motion_validates_presets_and_renders_mp4(tmp_path, monkeypatch) -> None:
    from PIL import Image
    from hinaa_api.tools.motion_video_tool import AnimateKeyframeMotionParams, animate_keyframe_motion_handler

    # Reject unknown preset cleanly
    with pytest.raises(ValueError, match="Unknown preset"):
        AnimateKeyframeMotionParams(image_path="hero.png", presets=["nonexistent_preset"])

    img_file = tmp_path / "hero.png"
    Image.new("RGB", (320, 320), (24, 56, 128)).save(img_file, format="PNG")
    monkeypatch.setenv("HINAA_LOCAL_WORKSPACE_DIR", str(tmp_path))

    params = AnimateKeyframeMotionParams(
        title="Studio Test Motion",
        image_path="hero.png",
        presets=["dolly_in", "aura_farming"],
        duration_seconds=1.2,
        fps=12,
        width=320,
        height=320,
        audio_preset="none",
        normalize_audio=False,
    )
    import asyncio
    result = asyncio.run(animate_keyframe_motion_handler(params))
    assert result["status"] == "success"
    assert result["renderer"] == "local_keyframe_fx"
    assert result["external_video_api_calls"] == 0
    assert result["download_url"].startswith("/v1/creative/assets/")
    assert result["output"]["size_bytes"] > 1024
    assert result["presets_applied"] == ["dolly_in", "aura_farming"]


@pytest.mark.asyncio
async def test_editorial_chromium_pdf_generation_and_inline_preview(tmp_path, monkeypatch) -> None:
    from hinaa_api.tools import pdf_generate
    from hinaa_api.main import app

    monkeypatch.setattr(pdf_generate, "DOCS_DIR", tmp_path)
    long_markdown = """# Executive Overview
This briefing evaluates neural architectures, local inference pipelines, and scalable engineering patterns in production AI studios.

> [!IMPORTANT] Local Chromium print typography preserves Unicode, math clarity, structured tables, and inline vector SVG metrics cleanly.

## Benchmark Comparison Matrix
| Pipeline Engine | Cold Latency | Output Quality | Portability |
| Chromium Editorial Studio | 1.4s | Publication Grade | Full UTF-8 & SVG |
| Legacy Helvetica Baseline | 0.4s | Basic Flow | Latin-1 Only |

## Key Engineering Recommendations
- Modularize vertical slices cleanly across backend storage and frontend live preview.
- Keep verification automated with unit tests and real headless browser rendering.
"""
    res = await pdf_generate.pdf_generate_handler(
        pdf_generate.GeneratePDFParams(
            title="HINA Frontier Architecture Guide",
            category="Technical Whitepaper",
            theme="editorial_magazine",
            style="editorial",
            content=long_markdown,
            include_cover=True,
        )
    )
    assert res["status"] == "success"
    assert res["format"] == "pdf"
    assert res["pageCount"] >= 2
    assert res["downloadUrl"].startswith("/api/v1/generated-docs/")
    assert res["previewUrl"] == f"{res['downloadUrl']}?inline=1"
    doc_id = res["docId"]

    # Confirm artifact inline preview serves application/pdf cleanly
    import hinaa_api.artifacts.inventory as inv
    monkeypatch.setattr(inv, "document_roots", lambda: [tmp_path])
    client = TestClient(app)
    r_inline = client.get(res["previewUrl"])
    assert r_inline.status_code == 200
    assert r_inline.headers.get("content-type", "").startswith("application/pdf")
    assert "inline" in r_inline.headers.get("content-disposition", "").lower()


@pytest.mark.asyncio
async def test_multifile_attachment_resolution_preserves_extracted_text_and_images() -> None:
    from hinaa_api.config import Settings
    from hinaa_api.models import TurnRequest
    from hinaa_api.services import ConversationService
    from hinaa_api.media.asset_store import get_asset_store
    from hinaa_api.media.models import AssetSource

    store = get_asset_store()
    doc_asset = store.store_bytes(
        raw_bytes=b"Quarterly revenue rose 24% across Enterprise tier.",
        filename="q4_notes.txt",
        mime_type="text/plain",
        source=AssetSource.UPLOAD,
    )
    svc = ConversationService(Settings(HINAA_PROVIDER_MODE="mock", _env_file=None))
    req = TurnRequest(
        sessionId="multi-file-test",
        text="Analyze all attached files together",
        providerMode="mock",
        attachments=[
            {
                "kind": "document",
                "asset_id": doc_asset.id,
                "filename": "q4_notes.txt",
            },
            {
                "kind": "image",
                "role": "style_reference",
                "url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=",
            },
            {
                "kind": "video",
                "filename": "clip.mp4",
                "textExcerpt": "Video 00:00-00:06: 6 keyframes inspected.",
                "url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
            },
        ],
    )
    resolved = await svc._resolve_turn_media(req)
    texts = [getattr(r, "extracted_text", None) for r in resolved if getattr(r, "extracted_text", None)]
    mimes = [str(getattr(r, "mime_type", "")) for r in resolved]
    assert any("Quarterly revenue rose 24%" in str(t) for t in texts)
    assert sum(1 for m in mimes if m.startswith("image/")) >= 2

