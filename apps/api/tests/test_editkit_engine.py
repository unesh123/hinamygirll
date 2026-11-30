"""Regression tests for hardened EditKit engine, EditKit tools, and code animation portrait/duration fixes."""
from __future__ import annotations

import asyncio
import math
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from hinaa_api.errors import HinaaError
from hinaa_api.motion_studio.editkit_engine import (
    build_ass,
    compile_timeline,
    count_graphemes,
    probe_media,
    qc_video,
    render_timeline,
    resolve_workspace_media,
    validate_timeline,
)
from hinaa_api.tools.code_animation_tool import (
    RenderCodeAnimationParams,
    WorkspaceVerifyHtmlParams,
    WorkspaceVerifyUrlParams,
    _extract_html_declared_duration,
    render_code_animation_handler,
)
from hinaa_api.tools.editkit_tools import (
    EditKitMediaParams,
    EditKitQcParams,
    EditKitRenderParams,
    EditKitValidateParams,
    editkit_probe_handler,
    editkit_qc_handler,
    editkit_render_handler,
    editkit_validate_timeline_handler,
)


def _ffmpeg_available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _make_sample_video(path: Path, *, pattern: str = "testsrc2", duration: float = 2.0, width: int = 540, height: int = 960) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", f"{pattern}=size={width}x{height}:rate=24:duration={duration}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            str(path),
        ],
        check=True,
    )


def _make_sample_wav(path: Path, *, duration: float = 5.0) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", f"aevalsrc='0.4*sin(2*PI*220*t)+0.3*sin(2*PI*880*t)*exp(-30*mod(t,0.5))':s=48000:d={duration}",
            "-c:a", "pcm_s16le",
            str(path),
        ],
        check=True,
    )


def _make_sample_png(path: Path, width: int = 540, height: int = 960) -> None:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), (18, 28, 52))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 120, width - 40, height - 120], outline=(56, 189, 248), width=8)
    img.save(path)


def test_code_animation_duration_ceiling_and_portrait_viewports() -> None:
    p = RenderCodeAnimationParams(title="Long Reel", duration_seconds=60.0)
    assert p.duration_seconds == 60.0

    v_html = WorkspaceVerifyHtmlParams(file_path="index.html", width=1080, height=1920)
    assert v_html.height == 1920

    v_url = WorkspaceVerifyUrlParams(url="http://127.0.0.1:5173/", width=1080, height=1920)
    assert v_url.height == 1920

    html = "<script>const DURATION = 13.5; window.setAnimationTime = (t) => {};</script>"
    assert _extract_html_declared_duration(html) == pytest.approx(13.5)


def test_render_code_animation_handler_uses_html_declared_duration(tmp_path: Path) -> None:
    captured: dict[str, float] = {}

    def _fake_render_html_sync(*, html_code: str, width: int, height: int, fps: int, duration_seconds: float, **kwargs):
        captured["duration_seconds"] = duration_seconds
        fake_mp4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 128
        return fake_mp4, {
            "width": width,
            "height": height,
            "fps": fps,
            "duration_sec": duration_seconds,
            "video_codec": "h264",
            "size_bytes": len(fake_mp4),
            "frame_count": int(duration_seconds * fps),
        }

    html_doc = "<!doctype html><html><body><script>const DURATION = 13.5;</script></body></html>"
    params = RenderCodeAnimationParams(title="Devanagari Reel", width=1080, height=1920, html_code=html_doc)
    with patch("hinaa_api.tools.code_animation_tool._render_html_sync", side_effect=_fake_render_html_sync):
        with patch("hinaa_api.tools.code_animation_tool.creative_asset_manager.store_asset") as mock_store:
            mock_meta = type("Meta", (), {
                "asset_id": "asset-test135",
                "filename": "reel.mp4",
                "file_size_bytes": 152,
                "duration_seconds": 13.5,
                "width": 1080,
                "height": 1920,
                "fps": 30.0,
                "codec": "h264",
                "sha256_hash": "a" * 64,
            })()
            mock_store.return_value = mock_meta
            with patch("hinaa_api.tools.code_animation_tool.creative_asset_manager.get_asset_path", return_value=None):
                res = asyncio.run(render_code_animation_handler(params))

    assert captured["duration_seconds"] == pytest.approx(13.5)
    assert res["output"]["duration_sec"] == pytest.approx(13.5)


def test_editkit_path_containment_blocks_escape(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "secret.mp4"
    outside.write_bytes(b"secret")

    with pytest.raises(HinaaError) as exc:
        resolve_workspace_media("../secret.mp4", ws, allowed_exts=(".mp4",))
    assert exc.value.code == "WORKSPACE_ESCAPE"


def test_editkit_graphemes_devanagari_and_ass_formatting(tmp_path: Path) -> None:
    word = "नमस्ते"
    # न + म + स्ते (स + ् + त + े) => conjunct syllable clustering avoids dotted-circle overcount
    assert count_graphemes(word) <= 3

    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"stub")
    tl = compile_timeline(
        {
            "meta": {"width": 1080, "height": 1920, "fps": 24},
            "clips": [
                {"id": "c0", "src": "c.mp4", "in": 0.0, "out": 0.8},
                {"id": "c1", "src": "c.mp4", "in": 0.2, "out": 1.6},
            ],
            "text": [
                {
                    "id": "t0",
                    "text": "नमस्ते दुनिया",
                    "start": 0.1,
                    "end": 1.8,
                    "preset": "subtitle",
                    "x": 0.5,
                    "y": 0.80,
                    "align": "left",
                    "color": "#38BDF8",
                    "accent": "#F59E0B",
                }
            ],
        },
        tmp_path,
    )
    ass = build_ass(tl.texts, tl.width, tl.height)
    assert "\\an4" in ass
    assert "\\fsp0" in ass
    assert ",0.0,0,1," in ass
    assert "\\1c&H00F8BD38&" in ass
    assert "\\3c&H000B9EF5&" in ass
    assert "Nirmala UI" in ass or "Noto Sans Devanagari" in ass


def test_editkit_rejects_nan_and_metronomic_cuts(tmp_path: Path) -> None:
    c = tmp_path / "clip.mp4"
    c.write_bytes(b"stub")
    errors_nan = validate_timeline(
        {
            "meta": {"width": 1080, "height": 1920, "fps": 24},
            "clips": [{"id": "c0", "src": "clip.mp4", "in": 0.0, "out": float("nan")}],
        },
        tmp_path,
    )
    assert errors_nan

    errors_metro = validate_timeline(
        {
            "meta": {"width": 1080, "height": 1920, "fps": 24},
            "clips": [
                {"id": "c0", "src": "clip.mp4", "in": 0.0, "out": 1.5},
                {"id": "c1", "src": "clip.mp4", "in": 0.0, "out": 1.5},
                {"id": "c2", "src": "clip.mp4", "in": 0.0, "out": 1.5},
            ],
        },
        tmp_path,
    )
    assert any("metronomic" in e for e in errors_metro)


@pytest.mark.skipif(not _ffmpeg_available(), reason="ffmpeg/ffprobe required for real render & QC tests")
def test_editkit_real_multishot_render_cache_and_qc(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    clip_a = ws / "clip_a.mp4"
    clip_b = ws / "clip_b.mp4"
    still = ws / "still.png"
    music = ws / "music.wav"
    _make_sample_video(clip_a, pattern="testsrc2", duration=2.5, width=540, height=960)
    _make_sample_video(clip_b, pattern="smptebars", duration=2.5, width=540, height=960)
    _make_sample_png(still, width=540, height=960)
    _make_sample_wav(music, duration=5.0)

    timeline = {
        "meta": {"title": "Hardened EditKit Smoke", "width": 540, "height": 960, "fps": 24, "duration": 3.5},
        "look": {"contrast": 1.06, "saturation": 1.08, "grain": 0.0},
        "clips": [
            {"id": "c0", "src": "clip_a.mp4", "in": 0.0, "out": 0.75, "motion": {"type": "zoom", "from": 1.0, "to": 1.15}},
            {"id": "c1", "src": "clip_b.mp4", "in": 0.0, "out": 1.25, "motion": {"type": "pan", "dir": "lr", "amount": 0.12}},
            {"id": "c2", "src": "still.png", "in": 0.0, "out": 1.50, "motion": {"type": "zoom", "from": 1.0, "to": 1.10}},
        ],
        "text": [
            {"id": "t0", "text": "SIGNAL LOCKED", "start": 0.2, "end": 1.4, "preset": "title", "x": 0.5, "y": 0.72, "color": "#38BDF8"},
            {"id": "t1", "text": "CRAFT IN CODE", "start": 1.6, "end": 3.2, "preset": "callout", "x": 0.5, "y": 0.30, "color": "#FFFFFF"},
        ],
        "audio": {
            "music": [{"src": "music.wav", "in": 0.0, "start": 0.0, "out": 3.5, "gain_db": -6.0, "fade_out": 0.4}],
        },
    }

    val_res = asyncio.run(
        editkit_validate_timeline_handler(EditKitValidateParams(timeline_json=timeline, workspace_root=str(ws)))
    )
    assert val_res["valid"] is True

    out_rel = "renders/test_reel.mp4"
    r1 = asyncio.run(
        editkit_render_handler(
            EditKitRenderParams(
                timeline_json=timeline,
                output_rel_path=out_rel,
                require_non_silent_audio=True,
                workspace_root=str(ws),
            )
        )
    )
    assert r1["status"] == "success"
    assert r1["qc"]["pass"] is True, r1["qc"]
    assert r1["qc"]["probe"]["has_audio"] is True
    assert r1["receipt"]["rendered"] is True
    assert r1["segment_cache_hits"] == 0

    # Second run reuses content-hashed cache
    r2 = asyncio.run(
        editkit_render_handler(
            EditKitRenderParams(
                timeline_json=timeline,
                output_rel_path="renders/test_reel_cached.mp4",
                require_non_silent_audio=True,
                workspace_root=str(ws),
            )
        )
    )
    assert r2["segment_cache_hits"] == 3

    probe_res = asyncio.run(editkit_probe_handler(EditKitMediaParams(media_ref=out_rel, workspace_root=str(ws))))
    assert math.isclose(probe_res["probe"]["duration"], 3.5, abs_tol=0.2)

    qc_res = asyncio.run(
        editkit_qc_handler(
            EditKitQcParams(
                video_ref=out_rel,
                timeline_json=timeline,
                require_non_silent_audio=True,
                workspace_root=str(ws),
            )
        )
    )
    assert qc_res["pass"] is True

    # Frozen solid frame clip + silent track must fail closed in independent QC
    frozen = ws / "frozen.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", "color=c=black:s=540x960:r=24:d=2.5",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(frozen),
        ],
        check=True,
    )
    qc_frozen = qc_video(frozen, require_non_silent_audio=True)
    assert qc_frozen["pass"] is False
    assert "no_long_black" in qc_frozen["hard_failures"]
    assert "no_long_freeze" in qc_frozen["hard_failures"]
    assert "audio_audible" in qc_frozen["hard_failures"]


def test_editkit_resolves_uploaded_asset_store_media(tmp_path: Path) -> None:
    from hinaa_api.media.asset_store import AssetStore

    ws = tmp_path / "ws"
    ws.mkdir()
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    sample_png = tmp_path / "sample.png"
    _make_sample_png(sample_png, width=320, height=320)
    raw = sample_png.read_bytes()

    store = AssetStore(base_dir=uploads)
    ref = store.store_bytes(raw, filename="upload.png", mime_type="image/png")

    (tmp_path / "secret.png").write_bytes(raw)

    with patch("hinaa_api.media.asset_store.get_asset_store", return_value=store):
        resolved = resolve_workspace_media(f"asset://{ref.id}", ws, allowed_exts=(".png",))
        assert resolved == (uploads / f"{ref.id}.png").resolve()
        with pytest.raises(HinaaError) as exc_info:
            resolve_workspace_media("asset://../secret", ws, allowed_exts=(".png",))
        assert exc_info.value.status_code in (403, 404)


def test_creative_asset_download_inline_and_http_range(tmp_path: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from hinaa_api.creative.assets.manager import CreativeAssetManager
    from hinaa_api.creative.models import CreativeOperation
    from hinaa_api.routers.creative_router import build_creative_router

    sample_png = tmp_path / "sample.png"
    _make_sample_png(sample_png, width=320, height=320)
    payload = sample_png.read_bytes()

    mgr = CreativeAssetManager(storage_root=tmp_path / "creative_assets")
    meta = mgr.store_asset(
        data=payload,
        filename="frame_preview.png",
        operation=CreativeOperation.TEXT_TO_IMAGE,
        provider="test",
        model_version="v1",
    )

    app = FastAPI()
    app.include_router(build_creative_router(creative_jobs=None))

    with patch("hinaa_api.creative.creative_asset_manager", mgr):
        client = TestClient(app)

        res_inline = client.get(f"/v1/creative/assets/{meta.asset_id}/download")
        assert res_inline.status_code == 200
        assert res_inline.headers["content-disposition"].startswith("inline;")
        assert res_inline.headers["accept-ranges"] == "bytes"
        assert res_inline.content == payload

        res_range = client.get(
            f"/v1/creative/assets/{meta.asset_id}/download",
            headers={"Range": "bytes=0-15"},
        )
        assert res_range.status_code == 206
        assert res_range.headers["content-range"] == f"bytes 0-15/{len(payload)}"
        assert res_range.headers["content-length"] == "16"
        assert res_range.content == payload[:16]

        res_dl = client.get(f"/v1/creative/assets/{meta.asset_id}/download?download=1")
        assert res_dl.status_code == 200
        assert res_dl.headers["content-disposition"].startswith("attachment;")
