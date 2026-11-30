"""Tests for P26 Render -> Look -> Fix critique loop (contrast, overflow, clipping, blank frames, attempt cap)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from hinaa_api.harness.render_critique import (
    Critique,
    contrast_ratio,
    critique_action_outcome,
    critique_and_fix_html,
    inspect_html_render_sync,
    inspect_image_blankness,
    inspect_video_render_sync,
)


def _chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            return Path(pw.chromium.executable_path).exists()
    except Exception:
        return False


def test_wcag_contrast_ratio_and_blank_frame_detector(tmp_path: Path) -> None:
    assert contrast_ratio("#777777", "#555555") < 4.5
    assert contrast_ratio("#f8fafc", "#0f172a") >= 12.0

    blank_png = tmp_path / "blank.png"
    Image.new("RGB", (200, 200), "#0a0a0a").save(blank_png)
    finding = inspect_image_blankness(blank_png)
    assert finding is not None
    assert finding.defect == "blank_frame"

    rich_png = tmp_path / "rich.png"
    im = Image.new("RGB", (200, 200), "#0a0a0a")
    for x in range(40, 160):
        for y in range(40, 160):
            im.putpixel((x, y), (56, 189, 248))
    im.save(rich_png)
    assert inspect_image_blankness(rich_png) is None


@pytest.mark.asyncio
@pytest.mark.skipif(not _chromium_available(), reason="Chromium unavailable")
async def test_critique_catches_contrast_overflow_clipping_and_fixes_in_one_pass(tmp_path: Path) -> None:
    broken_html = tmp_path / "broken_page.html"
    broken_html.write_text(
        """<!doctype html>
<html>
<head><meta charset="utf-8"><style>
  body { background: #555555; color: #777777; margin: 0; font-family: sans-serif; }
  .hero { width: 2400px; padding: 24px; background: #555555; color: #777777; }
  .clipped { width: 80px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; color: #777777; }
</style></head>
<body>
  <div class="hero">
    <h1>Low Contrast Overflow Hero</h1>
    <p class="clipped">Very long headline clipped horizontally inside tiny container</p>
  </div>
</body>
</html>""",
        encoding="utf-8",
    )

    result = await critique_and_fix_html(broken_html, width=1280, height=800, max_attempts=2)
    assert result.initial_critique.passed is False
    initial_defects = {f.defect for f in result.initial_critique.findings}
    assert "overflow" in initial_defects
    assert "contrast" in initial_defects
    assert "text_clipped" in initial_defects

    # Auto-fixed and passed on attempt 2 (max 2 attempts total)
    assert result.attempts == 2
    assert result.fixed is True
    assert result.passed is True
    assert result.final_critique.passed is True


@pytest.mark.asyncio
@pytest.mark.skipif(not _chromium_available(), reason="Chromium unavailable")
async def test_critique_never_loops_beyond_two_attempts_on_unfixable_page(tmp_path: Path) -> None:
    unfixable_html = tmp_path / "still_broken.html"
    unfixable_html.write_text(
        """<!doctype html>
<html><body style="background:#333;color:#444;"><div style="width:2500px;">Still broken</div></body></html>""",
        encoding="utf-8",
    )

    fix_calls = 0

    def noop_fixer(_critique: Critique) -> bool:
        nonlocal fix_calls
        fix_calls += 1
        return False

    result = await critique_and_fix_html(unfixable_html, width=1280, height=800, max_attempts=5, fixer=noop_fixer)
    assert result.attempts == 2
    assert fix_calls == 1
    assert result.passed is False
    assert result.final_critique.severity == "critical"


@pytest.mark.asyncio
@pytest.mark.skipif(not _chromium_available(), reason="Chromium unavailable")
async def test_critique_action_outcome_hook_triggers_on_build_website(tmp_path: Path) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir(parents=True, exist_ok=True)
    index_html = site_dir / "index.html"
    index_html.write_text(
        "<!doctype html><html><body style='background:#555;color:#777;'><h1 style='width:2200px'>Broken</h1></body></html>",
        encoding="utf-8",
    )

    res = await critique_action_outcome({"type": "build_website", "path": "site"}, "Built site/index.html", tmp_path)
    assert res is not None
    assert res.attempts == 2
    assert res.passed is True

    ignored = await critique_action_outcome({"type": "read_file", "path": "site/index.html"}, "ok", tmp_path)
    assert ignored is None


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg/ffprobe unavailable")
def test_video_critique_catches_duration_mismatch(tmp_path: Path) -> None:
    mp4 = tmp_path / "short.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=2.0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4),
        ],
        check=True,
        timeout=30,
    )
    critique = inspect_video_render_sync(mp4, expected_duration=6.0, tolerance_seconds=0.5)
    assert critique.passed is False
    assert any(f.defect == "duration_mismatch" for f in critique.findings)
