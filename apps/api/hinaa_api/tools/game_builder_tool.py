"""Agent tool: build a playable browser game and play-test it before handing it over.

Either a spec (genre, theme, characters, rules) becomes a polished single-file
game from the kit in creative/game_kit.py, or the model's own HTML (custom_html,
for 3D with three.js or anything the kit doesn't cover) is saved as is. Both are
opened in a headless browser, played for a few seconds and checked for script
errors and a blank screen, so a broken game is reported instead of shipped.
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from ..creative.game_kit import CONTROLS, GENRES, THEMES, GameSpec, build_game_html
from .pdf_generate import DOCS_DIR, _sanitize_slug
from .registry import ToolDefinition, registry

MAX_CUSTOM_HTML = 400_000
PLAY_SECONDS = 4.0


class GameParams(GameSpec):
    custom_html: Optional[str] = Field(default=None, max_length=MAX_CUSTOM_HTML,
                                       description="A complete HTML game written by the model; replaces the kit")
    playtest: bool = True
    userId: str = "default_user"


def playtest(html: str, *, kit: bool) -> dict:
    """Open the game headless, play it, and report errors, a blank screen and the end state."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:  # noqa: BLE001
        return {"ran": False, "reason": "playwright is not installed"}
    from ..creative.html_video import _frame_is_blank, request_allowed

    report: dict = {"ran": True, "errors": []}
    with tempfile.TemporaryDirectory(prefix="hina_game_") as tmp:
        page_file = Path(tmp) / "index.html"
        page_file.write_text(html, encoding="utf-8")
        url = page_file.as_uri()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(args=["--disable-gpu", "--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"],
                                             executable_path=os.environ.get("HINAA_RENDER_CHROMIUM_PATH") or None)
                try:
                    for name, viewport in (("landscape", {"width": 1280, "height": 720}), ("portrait", {"width": 390, "height": 844})):
                        page = browser.new_page(viewport=viewport)
                        page.on("pageerror", lambda exc: report["errors"].append(str(exc)[:300]))
                        page.route("**/*", lambda route: route.continue_()
                                   if request_allowed(route.request.url, url) else route.abort())
                        page.goto(url, wait_until="load", timeout=30000)
                        if kit:
                            report[name] = page.evaluate("""async (seconds) => {
                                const G = window.HINA_GAME; G.manual(); G.start();
                                const keys = ['action', 'right', 'up', 'left', 'down'];
                                const steps = Math.round(seconds * 60);
                                for (let i = 0; i < steps; i++) {
                                  if (i % 20 === 0) { const k = keys[(i / 20) % keys.length]; G.press(k); }
                                  if (i % 20 === 6) keys.forEach(k => G.release(k));
                                  G.step(1 / 60);
                                }
                                return {...G.state, errors: window.__gameErrors || []};
                            }""", PLAY_SECONDS)
                            report["errors"] += report[name].pop("errors")
                        else:
                            page.mouse.click(viewport["width"] / 2, viewport["height"] / 2)
                            page.keyboard.press("Space")
                            page.wait_for_timeout(1500)
                        shot = page.screenshot(type="jpeg", quality=70)
                        if _frame_is_blank(shot):
                            report["errors"].append(f"The {name} screen is a single flat colour.")
                        page.close()
                finally:
                    browser.close()
        except Exception as exc:  # noqa: BLE001 - no browser means an unchecked game, not a lost one
            return {"ran": False, "reason": f"{type(exc).__name__}: {str(exc)[:200]}"}
    report["errors"] = list(dict.fromkeys(report["errors"]))[:10]
    report["ok"] = not report["errors"]
    return report


async def build_game_handler(params: GameParams):
    kit = not params.custom_html
    if kit:
        html = build_game_html(params)
    else:
        html = params.custom_html
        if "<" not in html:
            return {"status": "error", "error": "custom_html must be an HTML document."}
    doc_id = str(uuid.uuid4())
    slug = _sanitize_slug(params.title) or "hina_game"
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    path = DOCS_DIR / f"{doc_id}_{slug}.html"
    path.write_text(html, encoding="utf-8")
    meta = {"filename": f"{slug}.html", "title": params.title, "ownerId": params.userId, "kind": "game",
            "genre": params.genre if kit else "custom"}
    (DOCS_DIR / f"{doc_id}.metadata.json").write_text(json.dumps(meta), encoding="utf-8")

    check = await asyncio.to_thread(playtest, html, kit=kit) if params.playtest else {"ran": False, "reason": "skipped"}
    warnings = []
    if check.get("ran") and not check.get("ok"):
        warnings.append("Play-test found problems: " + " | ".join(check["errors"]) + " Fix them and build again.")
    elif not check.get("ran"):
        warnings.append(f"Not play-tested ({check.get('reason')}).")
    return {
        "status": "success",
        "format": "html",
        "docId": doc_id,
        "title": params.title,
        "genre": meta["genre"],
        "filename": meta["filename"],
        "previewUrl": f"/api/v1/generated-docs/{doc_id}/preview",
        "downloadUrl": f"/api/v1/generated-docs/{doc_id}",
        "controls": CONTROLS[params.genre] if kit else "As written in the game.",
        "fileSizeKb": round(path.stat().st_size / 1024, 1),
        "playtest": check,
        "warnings": warnings,
    }


registry.register(ToolDefinition(
    name="build_game",
    display_name="Build a Game",
    description=(
        "Build a playable browser game (one HTML file, keyboard + touch, works on phones) and play-test it. "
        "Genres: " + ", ".join(GENRES) + " (runner = endless jumper, platformer = bounce upward, shooter = space "
        "shooter, catcher = catch falling items, memory = card pairs). Themes: " + ", ".join(THEMES) + ". Set "
        "player/enemy/collectible to emoji, goal (title-screen line), difficulty easy|normal|hard, lives, "
        "time_limit seconds, symbols for memory cards, colors {bg1,bg2,fg,accent,accent2,ground} as #hex. "
        "The kit adds score + saved best, lives, timer, particles, shake, sound, title/pause/game-over screens. "
        "For anything else (3D with three.js from a https CDN, puzzles, board games) write the whole game in "
        "custom_html. Return previewUrl so the user can play it; if playtest reports errors, fix and rebuild."
    ),
    parameters={
        "title": {"type": "string", "description": "Game title"},
        "genre": {"type": "string", "enum": list(GENRES)},
        "theme": {"type": "string", "enum": list(THEMES)},
        "goal": {"type": "string", "description": "One line on the title screen"},
        "player": {"type": "string", "description": "Emoji for the player"},
        "enemy": {"type": "string", "description": "Emoji for obstacles/enemies"},
        "collectible": {"type": "string", "description": "Emoji for coins/food"},
        "symbols": {"type": "array", "items": {"type": "string"}, "description": "memory: card faces"},
        "difficulty": {"type": "string", "enum": ["easy", "normal", "hard"]},
        "lives": {"type": "integer", "description": "1-9"},
        "time_limit": {"type": "integer", "description": "Seconds, 0 = none"},
        "colors": {"type": "object", "description": "Theme colour overrides as #hex"},
        "custom_html": {"type": "string", "description": "Full HTML game instead of the kit"},
    },
    required_parameters=[],
    requires_confirmation=False,
    risk_level="low",
    risk_tier=1,
    is_long_running=True,
    is_concurrency_safe=True,
    timeout_seconds=120,
    audit_category="media",
    voice_aliases=["make a game", "build a game", "create a game", "snake game", "game for me"],
), build_game_handler)
