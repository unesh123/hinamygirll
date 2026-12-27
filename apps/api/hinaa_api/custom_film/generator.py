"""Bespoke HTML/CSS/SVG/Canvas short-film generator (NO fixed Katana/Aura text templates)."""

from __future__ import annotations

import asyncio
import inspect
import re
from pathlib import Path
from typing import Any

from ..music.pipeline import generate_music_track
from .renderer import render_html_film_to_mp4

FILM_SYSTEM_PROMPT = """You are a master 2D animation director and creative coder (like Studio Ghibli / Makoto Shinkai meets HTML5 Canvas + SVG).
Your job is to write ONE complete, self-contained HTML file that renders a richly illustrated, atmospheric, multi-shot animated short film — NOT a text-template slide!

STRICT RULES:
1. NO text-only slides! Do NOT make giant words sliced in half, do NOT imitate KatanaSlice/AuraTitle/SpeedLinesHit templates.
2. Draw ACTUAL VISUAL SCENES using HTML5 Canvas 2D and/or layered SVG at cinematic Claude-level art direction:
   - Rich multi-stop sky/atmosphere gradients, sun/moon/clouds, distant mountains/architecture/trees with 3+ parallax depth layers
   - Textured surfaces (subtle procedural grain, bevel/highlights, shadows, contact shadows under feet/objects — NEVER flat solid rectangles)
   - Warm/cool rim lighting on characters and props, volumetric light cones/god rays, soft glowing bloom, atmospheric haze, vignette
   - Expressive character animation with anticipation, squash-and-stretch, arm/leg swing cycles, head bob, blinking, and smooth follow-through
   - Ground-contact & locomotion discipline (CRITICAL for any moving character/animal/object):
     * Define an explicit shared `groundY(x)` terrain curve function and derive BOTH foot/paw/wheel placement AND contact shadows from `groundY(x)` so subjects NEVER float or sink.
     * Contact shadows MUST sit directly on `groundY(x)`, compress/darken on foot contact, and soften/widen proportionally as the body rises off the ground.
     * Use articulated multi-segment limbs (hip/shoulder → knee/elbow → ankle/paw or wheel) with phase-offset sinusoidal gait cycles (`phase = t * cadence * 2 * Math.PI`) and counter-rotating spine pitch, tail/cape drag (delayed phase), head stabilization, and secondary bounce.
     * Keep character proportions, palette, and silhouette details identical across every shot/camera cut.
   - Multi-layer atmospheric depth & composition:
     * Paint at least 4 distinct parallax depth bands (sky/far haze → distant silhouettes → mid-ground environment with repeating landmarks → hero plane with ground texture/foliage → soft blurred/darkened foreground framing elements scrolling faster than hero plane).
     * SEAMLESS INFINITE SCROLLING (no hard edges!): Every scrolling parallax layer (forests, hills, ridges, ground, clouds, fences) MUST wrap seamlessly using modulo tiling (`offset = ((scroll) % tileW + tileW) % tileW`) and draw enough copies to cover `[-tileW, W + tileW]` — NEVER let a finite background strip end at a vertical seam mid-shot.
     * Never place flat unshaded triangles/rectangles on a blank backdrop — add rim highlights, vertical atmospheric fog between layers, subtle seeded surface grain, and directional light rays.
     * Vary shot framing across beats (e.g., establishing wide → tracking medium → close-up/dynamic payoff) while keeping the hero inside the vertical/horizontal safe zone.
   - Foreground framing elements, props, water/puddle reflections, swaying foliage/petals/rain/fireflies/sparks/smoke/steam
   - Continuous smooth camera motion (pan, push-in, handheld micro-drift, impact shake) and at least 3 distinct visual beats with smooth ease-in-out crossfades (never jarring hard snaps or frame-0 wrap bugs).
   - Freeze/hang safety: bound every loop with a small fixed upper limit; NEVER use `while` loops waiting on floating-point increments, and never allocate unbounded arrays or heavy DOM nodes inside `window.__renderFrame`.
3. Typography & grounding rule:
   - Do NOT add titles, captions, labels, or text overlays UNLESS the prompt explicitly asks for them (or provides quoted text). Never invent unrelated jargon or filler copy.
   - If the prompt explicitly requests text, keep it minimal, relevant, and inside the safe area — never let giant text dominate or replace the illustrated scene.
4. ZERO external network requests, CDNs, Google Fonts, or external images. Everything must be 100% self-contained inline HTML/CSS/JS.
5. REQUIRED DETERMINISTIC CONTRACT:
   - Fill the entire viewport (`100vw x 100vh`, `margin: 0; overflow: hidden; background: #05070d`).
   - Size the `<canvas>` to exact `window.innerWidth` x `window.innerHeight` (no CSS blurriness).
   - Define `window.__renderFrame = function(t, duration) { ... };` which deterministically renders the complete animated frame at time `t` seconds (pure function of `t`, ALWAYS start with `t = Math.max(0, Math.min(duration, Number(t) || 0));` so frame 0 strictly renders Shot 1, and use seeded pseudo-random values instead of unseeded `Math.random()` inside the frame loop).
   - Call `window.__renderFrame(0, DURATION)` once on load so frame 0 is immediately drawn.
6. Output ONLY raw HTML starting with `<!doctype html>` (no markdown code fences, no explanations).
"""


def _extract_html(raw: str) -> str:
    txt = (raw or "").strip()
    m = re.search(r"```(?:html)?\s*(<!doctype html[\s\S]*?</html>)\s*```", txt, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    m2 = re.search(r"(<!doctype html[\s\S]*?</html>)", txt, flags=re.IGNORECASE)
    if m2:
        return m2.group(1).strip()
    return txt


async def generate_custom_film_html(
    prompt: str,
    *,
    width: int = 540,
    height: int = 960,
    duration_sec: float = 12.0,
    previous_html: str | None = None,
    error_feedback: str | None = None,
) -> dict[str, Any]:
    """Generate (or repair) a bespoke self-contained HTML/Canvas/SVG short film via the configured LLM."""
    if previous_html and error_feedback:
        user_msg = (
            f"Repair this animated short film HTML to fix the following runtime/visual error(s):\n"
            f"{error_feedback}\n\n"
            f"Viewport: {width}x{height}, duration: {duration_sec}s.\n"
            f"Original prompt: {prompt}\n\n"
            f"Previous HTML:\n{previous_html[:35000]}"
        )
    else:
        user_msg = (
            f"Create an animated short film at {width}x{height} lasting {duration_sec} seconds.\n"
            f"Prompt: {prompt}\n\n"
            f"Remember: draw real illustrated environments, lighting, reflections, characters/silhouettes, "
            f"particles, and camera motion across at least 3 distinct visual beats. No text-template cards."
        )

    from ..config import get_settings
    from ..routing_policy import resolve_primary_config
    from ..services import ProviderRouter

    settings = get_settings()
    p_prov, p_mod = resolve_primary_config(settings)
    router = ProviderRouter(settings)
    llm = router.llm(p_prov, p_mod)
    if not hasattr(llm, "complete_raw_agentic"):
        return {
            "ok": False,
            "html": "",
            "model": p_mod,
            "error": f"Configured primary provider '{p_prov}:{p_mod}' does not support complete_raw_agentic.",
        }

    call_kw: dict[str, Any] = {
        "system_prompt": FILM_SYSTEM_PROMPT,
        "user_prompt": user_msg,
        "max_tokens": 7000,
    }
    try:
        sig = inspect.signature(llm.complete_raw_agentic)
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        if has_varkw or "reasoning_effort" in sig.parameters:
            call_kw["reasoning_effort"] = "low"
    except Exception:
        pass

    raw = await asyncio.wait_for(llm.complete_raw_agentic(**call_kw), timeout=120.0)
    model_used = str(getattr(llm, "_observed_model", None) or getattr(llm, "model", None) or p_mod or "")
    html_code = _extract_html(raw or "")
    has_contract = "<!doctype html" in html_code.lower() and "__renderframe" in html_code.lower()
    return {
        "ok": has_contract,
        "html": html_code,
        "model": model_used,
        "error": None if has_contract else "LLM output did not include valid <!doctype html> and window.__renderFrame.",
    }


async def generate_and_render_custom_film(
    *,
    prompt: str,
    output_mp4: str | Path,
    width: int = 540,
    height: int = 960,
    fps: int = 30,
    duration_sec: float = 12.0,
    audio_path: str | Path | None = None,
    auto_music: bool = True,
    music_preset: str = "cinematic_strings",
    max_repairs: int = 2,
) -> dict[str, Any]:
    """Generate bespoke HTML scene code, render with Playwright -> bt709 MP4, auto-repair JS/blank defects."""
    gen = await generate_custom_film_html(
        prompt,
        width=width,
        height=height,
        duration_sec=duration_sec,
    )
    if not gen.get("ok"):
        return {"ok": False, "stage": "generate", "error": gen.get("error"), "model": gen.get("model")}

    html_code = gen["html"]
    model_used = gen.get("model")

    # Save generated HTML alongside MP4 for inspection / remixing
    out_path = Path(output_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    html_saved = out_path.with_suffix(".html")
    html_saved.write_text(html_code, encoding="utf-8")

    # Resolve audio track (user audio > synthesized music preset)
    final_audio: str | Path | None = audio_path
    music_source = "user_audio" if audio_path else "none"
    if not final_audio and auto_music:
        try:
            mres = await generate_music_track(
                duration_seconds=duration_sec,
                preset=music_preset,
                prompt=prompt[:240],
                output_format="mp3",
                normalize_lufs=True,
                target_lufs=-14.0,
            )
            cand = mres.get("source_path") or mres.get("output_path") or mres.get("mp3_path") or mres.get("wav_path") or mres.get("audio_path") or mres.get("path")
            if cand and Path(cand).exists():
                final_audio = cand
                music_source = f"synthesized:{music_preset}"
        except Exception:
            final_audio = None
            music_source = "none"

    render_res = await asyncio.to_thread(
        render_html_film_to_mp4,
        html_code,
        out_path,
        width=width,
        height=height,
        fps=fps,
        duration_sec=duration_sec,
        audio_path=final_audio,
    )

    attempt = 0
    while not render_res.get("ok") and attempt < max_repairs:
        attempt += 1
        err_msg = "; ".join(render_res.get("js_errors") or []) or render_res.get("error") or "Blank/failed render"
        if render_res.get("blank_samples", 0) > 0 and render_res.get("blank_samples") == render_res.get("sampled_checks"):
            err_msg += " (all sampled frames were blank/solid — ensure __renderFrame draws bright visible scenery)"
        fix = await generate_custom_film_html(
            prompt,
            width=width,
            height=height,
            duration_sec=duration_sec,
            previous_html=html_code,
            error_feedback=err_msg,
        )
        if not fix.get("ok"):
            break
        html_code = fix["html"]
        model_used = fix.get("model") or model_used
        html_saved.write_text(html_code, encoding="utf-8")
        render_res = await asyncio.to_thread(
            render_html_film_to_mp4,
            html_code,
            out_path,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            audio_path=final_audio,
        )

    return {
        **render_res,
        "model": model_used,
        "html_path": str(html_saved),
        "music_source": music_source,
        "repair_attempts": attempt,
    }
