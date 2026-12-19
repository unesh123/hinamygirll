"""Long videos render on several browsers at once, and every video hands over a subtitle file."""

from __future__ import annotations

import asyncio
import json
import subprocess

import pytest

from hinaa_api.creative import html_video
from hinaa_api.creative.html_video import HtmlVideoSpec, render_html_video, render_workers, split_frames


def test_frames_are_split_into_contiguous_runs_that_cover_each_frame_once():
    for total, workers in [(48, 2), (91, 4), (100, 3), (7, 4)]:
        runs = split_frames(total, workers)
        assert runs[0][0] == 0 and runs[-1][1] == total
        assert all(a[1] == b[0] for a, b in zip(runs, runs[1:]))
        assert max(b - a for a, b in runs) - min(b - a for a, b in runs) <= 1


def test_worker_count_follows_the_env_and_stays_single_for_short_clips(monkeypatch):
    monkeypatch.delenv("HINAA_RENDER_WORKERS", raising=False)
    assert render_workers(60) == 1
    monkeypatch.setattr(html_video.os, "cpu_count", lambda: 16)
    assert render_workers(900) == 4
    monkeypatch.setenv("HINAA_RENDER_WORKERS", "3")
    assert render_workers(48) == 3
    assert render_workers(20) == 1  # at least 12 frames per browser
    monkeypatch.setenv("HINAA_RENDER_WORKERS", "nope")
    assert render_workers(900) == 1


def test_subtitles_get_their_own_download_id(tmp_path, monkeypatch):
    from hinaa_api.tools import html_video_tool as hv

    monkeypatch.setattr(hv, "DOCS_DIR", tmp_path)
    pages = [{"start": 0.5, "end": 2.0, "words": [{"w": "Hello"}, {"w": "Hina"}]}]
    out = hv.write_subtitles(pages, "my_video", "u1")
    sub_id = out["subtitlesDocId"]
    assert out["subtitlesUrl"] == f"/api/v1/generated-docs/{sub_id}"
    srt = next(tmp_path.glob(f"{sub_id}_*.srt"))
    assert srt.read_text().startswith("1\n00:00:00,500 --> 00:00:02,000\nHello Hina")
    assert json.loads((tmp_path / f"{sub_id}.metadata.json").read_text())["filename"] == "my_video.srt"


def test_silent_lines_become_short_cues_spread_over_their_scene():
    pages = hv_text_pages([(0.0, 4.0, "one two three four five six seven eight nine ten"), (4.0, 5.0, "")])
    assert len(pages) == 2
    assert pages[0]["start"] == 0.0 and pages[0]["end"] == 2.0 and len(pages[0]["words"]) == 8
    assert pages[1]["end"] == 4.0


def hv_text_pages(lines):
    from hinaa_api.tools import html_video_tool as hv

    return hv.text_pages(lines)


def _chromium_ready() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:
        return False


# A hand-stepped rAF loop with state and no hinaSeek: the second browser must pre-roll it.
STATEFUL = """
<style>body{background:#101820}</style><canvas id=c width=1920 height=1080></canvas>
<script>const g=document.getElementById('c').getContext('2d');let x=0;
function step(){x+=30;g.fillStyle='#101820';g.fillRect(0,0,1920,1080);g.fillStyle='#ffcc33';
g.fillRect(x%1800,400,200,200);requestAnimationFrame(step)}requestAnimationFrame(step)</script>
"""


def _frames(video, times):
    out = []
    for t in times:
        out.append(subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                                   "-vf", "scale=64:36", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                                  capture_output=True, check=True).stdout)
    return out


@pytest.mark.skipif(not _chromium_ready(), reason="needs Chromium and ffmpeg")
def test_parallel_render_matches_a_single_browser_frame_for_frame(tmp_path):
    single = tmp_path / "one.mp4"
    split = tmp_path / "two.mp4"
    r1 = render_html_video(HtmlVideoSpec(html=STATEFUL, duration=2, fps=24, draft=True), single, workers=1)
    r2 = render_html_video(HtmlVideoSpec(html=STATEFUL, duration=2, fps=24, draft=True), split, workers=2)
    assert (r1["workers"], r2["workers"]) == (1, 2)
    probe = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_read_frames", "-of", "csv=p=0", str(split)], capture_output=True, text=True)
    assert probe.stdout.strip().strip(",") == "48"
    times = [0.2, 0.9, 1.1, 1.8]  # both sides of the hand-over at frame 24
    for a, b in zip(_frames(single, times), _frames(split, times)):
        assert sum(abs(x - y) for x, y in zip(a, b)) / len(a) < 3
    assert len(set(_frames(split, times))) == len(times)  # it moved


@pytest.mark.skipif(not _chromium_ready(), reason="needs Chromium and ffmpeg")
def test_a_silent_video_still_comes_with_subtitles(tmp_path, monkeypatch):
    from hinaa_api.creative import video_voice
    from hinaa_api.tools import html_video_tool as hv
    from hinaa_api.tools import make_video_tool as mv

    for mod in (hv, mv):
        monkeypatch.setattr(mod, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(hv, "POSTER_DIR", tmp_path / "posters")
    monkeypatch.setattr(hv, "SUBTITLE_DIR", tmp_path / "subtitles")
    monkeypatch.setattr(video_voice, "_key", lambda: "")
    monkeypatch.setattr(video_voice, "_fish_key", lambda: "")
    monkeypatch.setattr(video_voice, "_deepgram_key", lambda: "")
    params = mv.MakeVideoParams(title="Quiet", fps=24, draft=True, sound_effects=False,
                                plan={"scenes": [{"type": "kinetic", "say": "Hina makes videos with no voice key."}]})
    result = asyncio.run(mv.make_video_handler(params))
    assert result["status"] == "success", result
    srt = next(tmp_path.glob(result["subtitlesDocId"] + "_*.srt")).read_text()
    assert "Hina makes videos" in srt
    assert result["subtitlesDocId"] != result["docId"]
