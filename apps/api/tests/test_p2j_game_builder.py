"""Hina builds playable browser games and plays them before handing them over."""

from __future__ import annotations

import asyncio
import json
import subprocess
from types import SimpleNamespace

import pytest

from hinaa_api.creative.game_kit import GENRES, GameSpec, build_game_html


def test_spec_fills_genre_defaults_and_drops_bad_colours():
    spec = GameSpec(genre="snake", theme="retro", colors={"accent": "#ff0000", "bg1": "red; x", "evil": "#000000"})
    cfg = spec.config()
    assert cfg["player"] == "🐍" and cfg["collectible"] == "🍎"
    assert cfg["theme"]["accent"] == "#ff0000" and cfg["theme"]["bg1"] != "red; x" and "evil" not in cfg["theme"]


def test_title_cannot_break_out_of_the_page():
    page = build_game_html(GameSpec(title="</script><script>alert(1)</script>"))
    assert "<script>alert(1)" not in page
    assert page.count("</script>") == 1


def test_game_is_a_local_write_not_an_approval_prompt():
    from hinaa_api.agent.tool_execution import classify
    from hinaa_api.tools import load_all_tools

    load_all_tools()
    tier, _ = classify("build_game", {"genre": "runner"}, SimpleNamespace())
    assert tier == "write_local"


def test_prompt_sends_game_asks_to_build_game():
    from hinaa_api.prompts import safety

    text = " ".join(str(v) for v in vars(safety).values() if isinstance(v, str))
    assert "build_game" in text


def _chromium_ready() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _chromium_ready(), reason="needs Chromium")
@pytest.mark.parametrize("genre", GENRES)
def test_every_genre_plays_in_landscape_and_portrait_without_errors(genre):
    from hinaa_api.tools.game_builder_tool import playtest

    report = playtest(build_game_html(GameSpec(genre=genre, title=genre.title() + " Test", time_limit=0)), kit=True)
    assert report["ran"] and report["ok"], report
    for view in ("landscape", "portrait"):
        assert report[view]["mode"] in ("play", "over"), report
        assert report[view]["genre"] == genre


@pytest.mark.skipif(not _chromium_ready(), reason="needs Chromium")
def test_built_game_is_saved_previewable_and_broken_custom_games_are_reported(tmp_path, monkeypatch):
    from hinaa_api.tools import game_builder_tool as gb

    monkeypatch.setattr(gb, "DOCS_DIR", tmp_path)
    good = asyncio.run(gb.build_game_handler(gb.GameParams(title="Space Cats", genre="shooter", theme="space", player="🐱")))
    assert good["status"] == "success" and good["playtest"]["ok"], good
    assert good["previewUrl"] == f"/api/v1/generated-docs/{good['docId']}/preview"
    page = next(tmp_path.glob(good["docId"] + "_*.html")).read_text()
    assert "🐱" in page
    assert json.loads((tmp_path / f"{good['docId']}.metadata.json").read_text())["kind"] == "game"

    bad = asyncio.run(gb.build_game_handler(gb.GameParams(
        title="Broken", custom_html="<html><body style='background:#000'><script>nope()</script></body></html>")))
    assert bad["status"] == "success" and not bad["playtest"]["ok"]
    assert any("Play-test found problems" in w for w in bad["warnings"])
