"""End-to-end Real FFmpeg & API Tests for Native TrendClip Studio (Phases 59-92)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app
from hinaa_api.security.action_approvals import ActionApprovalGate, ToolRiskLevel
from hinaa_api.tools import load_all_tools, registry
from hinaa_api.tools.ugc_trend_extractor import ugc_trend_extract_handler
from hinaa_api.trendclip import (
    BatchSliceConfig,
    score_and_select_moments,
    slice_clips_batch,
    transcribe_media,
    trendclip_doctor,
)
from hinaa_api.trendclip.discovery import _ffmpeg_executable, parse_ytdlp_search_entries
from hinaa_api.trendclip.downloader import sanitize_project_slug, validate_media_url
from hinaa_api.trendclip.packager import package_clip_folder
from hinaa_api.trendclip.slicer import _probe_stream_info


def _make_sample_video(dest: Path, duration_s: int = 16) -> Path:
    ffmpeg = _ffmpeg_executable()
    assert ffmpeg, "ffmpeg must be available on PATH for TrendClip verification"
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=1280x720:rate=25:duration={duration_s}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={duration_s}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(dest),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert dest.is_file() and dest.stat().st_size > 1000
    return dest


def test_trendclip_tools_registered_and_doctor():
    load_all_tools()
    assert registry.get_tool("trendclip_discover") is not None
    assert registry.get_tool("trendclip_batch_slice") is not None

    gate = ActionApprovalGate()
    assert gate.classify_risk("trendclip_batch_slice", {}) == ToolRiskLevel.CONFIRM
    assert gate.classify_risk("trendclip_discover", {}) == ToolRiskLevel.CONFIRM

    doc = trendclip_doctor()
    assert doc["ok"] is True
    assert doc["checks"]["ffmpeg"]["available"] is True
    assert doc["checks"]["ffprobe"]["available"] is True
    assert doc["checks"]["yt_dlp"]["available"] is True


def test_observable_youtube_scoring_and_zero_fake_metrics():
    entries = [
        {
            "id": "vid_gta6_1",
            "title": "GTA 6 Official Trailer Breakdown",
            "webpage_url": "https://www.youtube.com/watch?v=vid_gta6_1",
            "uploader": "RockstarFans",
            "view_count": 2500000,
            "duration": 240,
            "upload_date": "20261120",
        },
        {
            "id": "vid_low_2",
            "title": "Small clip",
            "webpage_url": "https://www.youtube.com/watch?v=vid_low_2",
            "uploader": "IndyCreator",
            "view_count": 1200,
            "duration": 25,
            "upload_date": "20240101",
        },
    ]
    parsed = parse_ytdlp_search_entries(entries)
    assert len(parsed) == 2
    assert parsed[0].video_id == "vid_gta6_1"
    assert parsed[0].observable_score > parsed[1].observable_score
    assert parsed[0].score_breakdown["views_observed"] == 2500000

    with pytest.raises(ValueError):
        validate_media_url("http://127.0.0.1:8000/secret.mp4")
    with pytest.raises(ValueError):
        validate_media_url("https://user:pass@youtube.com/watch?v=1")


@pytest.mark.asyncio
async def test_ugc_trend_extractor_no_hardcoded_fake_views(monkeypatch):
    async def _empty_disc(query, max_results=5):
        return {"ok": True, "stories": []}

    async def _empty_ddg(vertical):
        # Simulate network offline and mocked discover returning empty
        return []

    monkeypatch.setattr("hinaa_api.tools.ugc_trend_extractor._pull_trends_native", _empty_ddg)
    res = await ugc_trend_extract_handler({"product": "Hina OS", "vertical": "AI DevTools"}, {})
    assert res["success"] is True
    assert "420000" not in json.dumps(res)


@pytest.mark.asyncio
async def test_real_ffmpeg_batch_slicing_16_9_and_9_16_with_captions(tmp_path):
    src = _make_sample_video(tmp_path / "source" / "gojo_source.mp4", duration_s=18)

    srt = tmp_path / "source" / "gojo_source.srt"
    srt.write_text(
        "1\n00:00:00,500 --> 00:00:05,000\n"
        "Wait look at that crazy Infinite Void domain expansion!\n\n"
        "2\n00:00:06,000 --> 00:00:12,000\n"
        "Watch Hollow Purple carve straight through the forest!\n",
        encoding="utf-8",
    )

    tr = transcribe_media(src, subtitle_files=[str(srt)])
    assert tr["ok"] is True
    assert tr["engine"] == "subtitle_track"
    assert len(tr["segments"]) == 2

    moments = score_and_select_moments(
        src,
        segments=tr["segments"],
        clip_duration_s=5.0,
        target_clips=3,
        duration_seconds=tr["duration_seconds"],
    )
    assert len(moments) == 3

    # 16:9 1080p export
    out_16_9 = tmp_path / "clips_16_9"
    res_wide = await slice_clips_batch(
        src,
        out_16_9,
        moments,
        config=BatchSliceConfig(aspect_ratio="16:9", burn_captions=False, normalize_audio=True),
        segments=tr["segments"],
        clip_prefix="gojo",
    )
    assert res_wide["ok"] is True
    assert res_wide["rendered_count"] == 3
    first_meta = _probe_stream_info(Path(res_wide["clips"][0]["path"]))
    assert first_meta["width"] == 1920
    assert first_meta["height"] == 1080

    # 9:16 vertical Shorts with burned captions
    out_9_16 = tmp_path / "clips_9_16"
    res_vert = await slice_clips_batch(
        src,
        out_9_16,
        moments[:2],
        config=BatchSliceConfig(aspect_ratio="9:16", reframe_mode="pillarbox", burn_captions=True, normalize_audio=True),
        segments=tr["segments"],
        clip_prefix="shorts",
    )
    assert res_vert["ok"] is True
    assert res_vert["rendered_count"] == 2
    vert_meta = _probe_stream_info(Path(res_vert["clips"][0]["path"]))
    assert vert_meta["width"] == 1080
    assert vert_meta["height"] == 1920

    pkg = package_clip_folder(
        output_dir=out_9_16,
        project_name="Gojo_Shorts_Test",
        query="Gojo",
        source_path=src,
        clips=res_vert["clips"],
        workspace_root=tmp_path,
        session_id="sess_clip",
    )
    assert Path(pkg["index_path"]).is_file()
    assert Path(pkg["manifest_path"]).is_file()
    manifest_data = json.loads(Path(pkg["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest_data["source_video"] == str(src.resolve())
    assert manifest_data["clip_count"] == 2
    assert manifest_data["clips"][0]["verified_exists"] is True
    assert len(manifest_data["clips"][0]["sha256"]) == 64


def test_trendclip_api_endpoints(tmp_path):
    src = _make_sample_video(tmp_path / "raw.mp4", duration_s=12)
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=str(tmp_path),
    )
    app = create_app(settings)
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    assert client.get("/v1/trendclip/doctor").status_code == 401

    res_doc = client.get("/v1/trendclip/doctor", headers=headers)
    assert res_doc.status_code == 200
    assert res_doc.json()["ok"] is True

    res_slice = client.post(
        "/v1/trendclip/batch-slice",
        headers=headers,
        json={
            "source_path": "raw.mp4",
            "project_name": "gta6_test",
            "query": "GTA 6",
            "clip_count": 2,
            "clip_duration_s": 5.0,
            "aspect_ratio": "16:9",
            "async_job": False,
        },
    )
    assert res_slice.status_code == 200
    body = res_slice.json()
    assert body["ok"] is True
    assert body["rendered_count"] == 2

    res_projs = client.get("/v1/trendclip/projects", headers=headers)
    assert res_projs.status_code == 200
    assert len(res_projs.json()["projects"]) == 1

    fname = body["clips"][0]["filename"]
    res_dl = client.get(f"/v1/trendclip/projects/{sanitize_project_slug('gta6_test')}/clip/{fname}", headers=headers)
    assert res_dl.status_code == 200
    assert len(res_dl.content) > 1000
