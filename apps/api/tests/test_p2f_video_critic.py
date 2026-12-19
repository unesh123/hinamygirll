"""make_video's quality checks and measured text fitting."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from hinaa_api.creative import video_critic as vc
from hinaa_api.creative.scenes import VideoPlan, compile_plan, schedule


def test_silent_scenes_get_time_to_be_read_but_voiced_ones_follow_the_voice():
    plan = VideoPlan(scenes=[
        {"type": "list", "title": "Four things", "items": ["one two three", "four five six", "seven eight", "nine ten"], "seconds": 1},
        {"type": "kinetic", "say": "This line is voiced", "seconds": 1},
        {"type": "stat", "value": 9, "seconds": 1}])
    fixed, review = vc.prepare(plan)
    assert fixed.scenes[0].seconds == pytest.approx(round(12 / vc.READ_WPS + 0.6, 1))
    assert fixed.scenes[1].seconds == 1
    assert fixed.scenes[2].seconds == 2.4
    assert len(review.fixes) == 2 and plan.scenes[0].seconds == 1  # the original plan is untouched


def test_unreadable_custom_colours_are_repaired_and_long_hooks_flagged():
    plan = VideoPlan(colors={"fg": "#1d1236", "a": "#1d1237"}, scenes=[
        {"type": "title", "say": " ".join(["word"] * 20), "title": "Hi"},
        {"type": "list", "items": [str(i) for i in range(8)]},
        {"type": "chart"}])
    fixed, review = vc.prepare(plan)
    assert fixed.colors["fg"] == "#ffffff" and fixed.colors["a"] == "#ffffff"
    codes = {i["code"] for i in review.issues}
    assert {"hook", "crowded", "empty"} <= codes
    assert review.score == 100 - 8 - 4 - 10


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_the_frame_check_finds_blank_and_frozen_video(tmp_path):
    flat = tmp_path / "flat.mp4"
    moving = tmp_path / "moving.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x180:d=3", str(flat)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=3", str(moving)], check=True)
    bad = vc.inspect_video(flat, "ffmpeg", vc.Review())
    good = vc.inspect_video(moving, "ffmpeg", vc.Review())
    assert {i["code"] for i in bad.issues} == {"blank", "static"}
    assert good.issues == [] and good.score == 100


def _chromium():
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _chromium(), reason="needs Chromium")
def test_a_long_word_shrinks_until_it_fits_its_box(tmp_path):
    from playwright.sync_api import sync_playwright

    plan = VideoPlan(scenes=[{"type": "title", "title": "Supercalifragilisticexpialidocious Kathmandu", "seconds": 2},
                             {"type": "quote", "text": " ".join(["Momo"] * 60), "seconds": 2}])
    timing, _ = schedule(plan, [])
    page_file = tmp_path / "p.html"
    page_file.write_text(compile_plan(plan, timing, (1080, 1920), captions=False), encoding="utf8")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.goto(page_file.as_uri())
        page.wait_for_timeout(800)
        page.evaluate("window.hinaSeek(1.0)")
        title = page.evaluate("(() => { const e = document.querySelector('#sc0 .h1'); return [e.scrollWidth, e.clientWidth]; })()")
        page.evaluate("window.hinaSeek(3.0)")
        quote = page.evaluate("(() => { const e = document.querySelector('#sc1 .quote'); return [e.offsetHeight, innerHeight]; })()")
        browser.close()
    assert title[0] <= title[1] + 1
    assert quote[0] <= quote[1] * 0.5 + 2
