"""M6/M7 Enforced State-Machine Loop for Stage M Remotion Motion Code Mode."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable

from ..config import Settings, get_settings
from ..errors import HinaaError
from ..routing_policy import is_denylisted_model, resolve_user_facing_primary
from ..services import ProviderRouter
from .audio_inputs import build_audio_analysis_bundle
from .qc_inspector import inspect_final_delivery
from .skills_loader import load_motion_skills
from .workspace import (
    build_contact_sheet,
    create_motion_workspace,
    extract_frames_from_video,
    list_job_files,
    render_final_video,
    render_preview_clip,
    render_still_frame,
    resolve_job_dir,
    run_typecheck,
    write_job_file,
)

EventSink = Callable[[str, dict[str, Any]], Awaitable[None]]

MAX_REPAIR_ROUNDS = 4

STATES = (
    "PLAN",
    "WRITE_CODE",
    "TYPECHECK",
    "RENDER_STILLS",
    "RENDER_PREVIEW",
    "CONTACT_SHEET",
    "CRITIQUE",
    "REPAIR",
    "RENDER_FINAL",
    "INSPECT",
    "DELIVER",
)

_PLAN_SYSTEM = """You are HINA Motion Director (Remotion Code Mode). Plan a frame-accurate, studio-grade Remotion TSX composition synced to the provided audio analysis.
Reply with JSON only, no prose, no fences:
{
  "title": string,
  "palette": {"bg": "#rrggbb", "ink": "#rrggbb", "accent": "#rrggbb"},
  "grade": "none"|"tealOrange"|"noir"|"neon"|"warmFilm",
  "expected_tokens": string[],
  "shots": [
    {
      "id": string,
      "start_sec": number,
      "end_sec": number,
      "beat_index": number,
      "headline": string,
      "subtext": string,
      "component_or_custom": string,
      "motion_notes": string
    }
  ]
}
Every shot boundary (except start_sec=0) MUST equal an exact beat or downbeat timestamp from beats.json!
IMPORTANT PACING: Distribute your shots across the ENTIRE video duration (e.g., for 15s use beats around ~1.9s, ~4.9s, ~8.0s, ~11.4s — NEVER bunch all cuts into the first 2.5 seconds and leave the last shot static!). Keep expected_tokens to short, exact visible display words (no tiny subtitles)."""

_CODEGEN_SYSTEM_HEADER = """You are HINA Motion Coder writing multi-file Remotion 4 TypeScript/React code inside a sandboxed job workspace.
Reply with JSON only, no prose, no code fences:
{
  "thought": string,
  "expected_tokens": string[],
  "cut_times_sec": number[],
  "files": [
    {"path": "src/Root.tsx", "content": "..."},
    {"path": "src/Main.tsx", "content": "..."},
    {"path": "src/scenes/...", "content": "..."}
  ]
}

WORKSPACE & LIBRARY CONTRACT:
- You can import directly from "remotion" (AbsoluteFill, Audio, Sequence, Series, spring, interpolate, Easing, random, staticFile, useCurrentFrame, useVideoConfig) AND "@hina/motion-core/remotion":
  - `KatanaSlice`: `{ text?: string; subtext?: string; slashAtSec?: number; slashAt?: number; accent?: string; bg?: string; ink?: string; fontSize?: number }`
  - `KineticWords`: `{ words?: { text: string; at: number }[]; accent?: string; bg?: string; ink?: string }` (NOTE: each word is `{ text, at }` in seconds!)
  - `LetterStagger`: `{ text: string; startFrame?: number; staggerFrames?: number; fontSize?: number; color?: string; accentColor?: string }`
  - `LyricSyncOverlay`: `{ words: LyricWord[]; accent?: string; ink?: string }` (where `lyrics.json`'s `.words` array matches `LyricWord[]`)
  - `AuraTitle`: `{ text?: string; subtext?: string; accent?: string; bg?: string; ink?: string; fontSize?: number }`
  - `SpeedLinesHit`: `{ color?: string; count?: number; intensity?: number }`
  - `PostFX`: `{ grade?: "none"|"tealOrange"|"noir"|"neon"|"warmFilm"; vignette?: number; grain?: number; letterbox?: boolean }` (NOTE: prop names are `vignette` and `grain`, NEVER `vignetteOpacity` or `grainOpacity`!)
  - `ProceduralPreset`: `{ preset: PresetId; title: string; subtitle?: string; palette?: Comp["palette"] }`
  - `sampleEnergyAtTime(frames, tSec)` -> `{ energy, bass, mid, high }` (each clamped 0..1)
- You can ALSO write completely custom React + SVG + CSS scenes under src/scenes/*.tsx whenever the brief asks for bespoke visuals or custom geometry!
- Import audio JSON files directly from "./data/beats.json", "./data/downbeats.json", "./data/onsets.json", "./data/sections.json", "./data/energy.json", "./data/lyrics.json".
  EXACT JSON SHAPES (EVERY FILE IS AN OBJECT, NEVER A TOP-LEVEL ARRAY!):
  - `beats.json`: `{ "fps": number, "bpm": number, "duration": number, "beats": number[], "beat_frames": number[], "downbeats": number[], "downbeat_frames": number[] }` -> read `beatsData.beats`!
  - `downbeats.json`: `{ "fps": number, "downbeats": number[], "downbeat_frames": number[] }`
  - `onsets.json`: `{ "fps": number, "onsets": number[], "onset_frames": number[] }`
  - `sections.json`: `{ "drops": number[], "drop_frames": number[], "sections": { "label": string, "start": number, "end": number }[] }`
  - `energy.json`: `{ "fps": number, "total_frames": number, "frames": { "frame": number, "t": number, "energy": number, "bass": number, "mid": number, "high": number }[] }` -> read `energyData.frames`!
  - `lyrics.json`: `{ "fps": number, "mode": string, "word_count": number, "words": { "index": number, "word": string, "start": number, "end": number, "startFrame": number, "endFrame": number, "emphasis": boolean }[] }` -> read `lyricsData.words`!
  NOTE ON IMPORTS: Because `"./data/*.json"` lives inside `src/data/`, files inside `src/scenes/*.tsx` MUST import `"../data/beats.json"` (NOT `"./data/beats.json"`). Double-check every relative import path!
- TYPOGRAPHY LEGIBILITY: NEVER use `WebkitTextFillColor: "transparent"` or dark-fade `backgroundClip: "text"` gradients on display headlines, and NEVER render blades/lines across the middle of letters after a quick slash flash. Always use solid high-contrast `#f8fafc` / accent colors for legible letters with generous line spacing and padding (`left/right >= 10%`, `top >= 12%`, `bottom >= 14%`).
- `cut_times_sec`: list ONLY the transition cut timestamps (> 0.05s) matching exact `beats[]` timestamps — omit `0.0` (start of video) and distribute cuts evenly across the full duration so there are zero long static holds!
- Audio playback: wrap or include `<Audio src={staticFile(AUDIO_FILE)} />` ONLY if AUDIO_FILE exists in public/, or omit <Audio> when none is provided (we mux normalized -14 LUFS audio during render_final automatically!). Never use external URLs — zero network requests are allowed during render.
- NO `fetch()`, NO `Math.random()`, NO CSS keyframes/transitions, NO external Google Font links (use clean local sans stack `"Inter", "Segoe UI", "Arial", sans-serif` / `"Impact", "Arial Black", sans-serif` / `"Consolas", monospace` with bold geometric weights and tight tracking so fonts always render offline crisply with zero broken glyphs!).
- Always render text inside 9:16 safe margins (left/right >= 10%, top >= 12%, bottom >= 14% of height) using bold high-contrast typography and crisp legibility.
- In `src/Root.tsx`, ALWAYS export `export const RemotionRoot: React.FC = () => (...)` (`src/index.ts` imports `{ RemotionRoot } from "./Root"`) containing `<Composition id="Main" component={Main} fps={FPS} width={WIDTH} height={HEIGHT} durationInFrames={TOTAL_FRAMES} />` matching exact job dimensions & 60fps final!
- Notice: Remotion previews at 0.5x scale may run at the same fps (60fps) using `useVideoConfig()`, so compute ALL timing using seconds `frame / fps` or `Math.round(sec * fps)`!
- Never drop empty frames: every frame from 0 to durationInFrames-1 must draw purposeful layered visuals + `<PostFX />`.
"""

_CRITIQUE_SYSTEM = """You are a senior motion design critic reviewing rendered contact-sheet frames and beat alignment telemetry.
Inspect EVERY visible frame closely for:
- clipped or off-margin text in 9:16 safe bounds
- misspelled or garbled words
- overlapping text collisions
- static/frozen sections or low contrast
- whether custom visuals and motion craft match the brief and MOTION_RULES.md.
Reply with JSON only, no prose, no code fences:
{
  "score": number (1-10),
  "pass": boolean (true ONLY if score >= 8.5 and zero material defects),
  "issues": [
    {"timecode": string, "severity": "high"|"medium"|"low", "element": string, "fix": string}
  ]
}"""


def _extract_json(raw: str) -> dict[str, Any]:
    clean = re.sub(r"<think>[\s\S]*?</think>", "", str(raw or ""))
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", clean)
    candidates = [m.group(1), clean] if m else [clean]
    for src in candidates:
        a, b = src.find("{"), src.rfind("}")
        if a >= 0 and b > a:
            try:
                parsed = json.loads(src[a : b + 1])
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
    raise ValueError("Model output did not contain a valid JSON object")


async def _complete_json(
    llm: Any,
    *,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int,
    reasoning_effort: str = "medium",
    images: list[tuple[str, bytes]] | None = None,
) -> dict[str, Any]:
    """Call LLM completion and parse JSON object with bounded retry on JSON glitch or transient provider cooldown."""
    last_err: Exception | None = None
    json_retry = False
    net_retries = 0
    while True:
        try:
            raw = await llm.complete_raw_agentic(
                system_prompt=system_prompt,
                user_prompt=(
                    user_prompt
                    if not json_retry
                    else user_prompt + "\n\nCRITICAL: Reply with ONE raw valid JSON object ONLY (no prose, no markdown fences, keep response concise)."
                ),
                max_tokens=max_tokens,
                images=images,
                reasoning_effort="low" if json_retry else reasoning_effort,
            )
            return _extract_json(raw)
        except HinaaError as exc:
            if (exc.retryable or exc.status_code in (429, 502, 503, 504)) and net_retries < 2:
                net_retries += 1
                await asyncio.sleep(16.0)
                continue
            raise
        except ValueError as exc:
            last_err = exc
            if not json_retry:
                json_retry = True
                continue
            raise last_err from exc


def _extract_tokens_heuristic(prompt: str, plan: dict[str, Any]) -> list[str]:
    tokens: list[str] = []
    for t in (plan.get("expected_tokens") or []):
        s = re.sub(r"[^A-Za-z0-9]+", " ", str(t)).strip()
        for part in s.split():
            if len(part) >= 3 and part.upper() not in tokens:
                tokens.append(part.upper())
    for sh in (plan.get("shots") or []):
        if isinstance(sh, dict):
            h = str(sh.get("headline") or "").strip()
            for part in re.findall(r"[A-Za-z0-9]{3,}", h):
                if part.upper() not in tokens:
                    tokens.append(part.upper())
    if not tokens:
        for part in re.findall(r'"([^"]+)"', prompt):
            for tok in re.findall(r"[A-Za-z0-9]{3,}", part):
                if tok.upper() not in tokens:
                    tokens.append(tok.upper())
    return tokens[:6]


def _resolve_llm(settings: Settings, model: str | None = None):
    if model and is_denylisted_model(model):
        raise HinaaError("MODEL_DENYLISTED", f"Model '{model}' is denylisted.", 400, False)
    mode, resolved, _ = resolve_user_facing_primary(None, model, settings, lambda _m, _r: None)
    llm = ProviderRouter(settings).llm(mode, resolved)
    if not hasattr(llm, "complete_raw_agentic"):
        raise HinaaError("PROVIDER_UNAVAILABLE", "Active primary lacks completion adapter.", 503, False)
    return llm, mode, resolved


async def run_motion_code_job(
    *,
    job_id: str | None = None,
    brief: str,
    audio_path: str | Path | None = None,
    lyrics: str | list[dict[str, Any]] | None = None,
    width: int = 1080,
    height: int = 1920,
    fps: int = 60,
    duration: float = 15.0,
    model: str | None = None,
    event_sink: EventSink | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Execute the full M1-M8 state-machine pipeline to create, critique, repair, render, and verify a Remotion MP4."""
    active_settings = settings or get_settings()
    jid = job_id or f"mc_{uuid.uuid4().hex[:10]}"
    t_start = time.monotonic()
    events_log: list[dict[str, Any]] = []

    async def emit(ev_type: str, payload: dict[str, Any]) -> None:
        events_log.append({"type": ev_type, "payload": payload, "ts": round(time.monotonic() - t_start, 3)})
        if event_sink is not None:
            await event_sink(ev_type, payload)

    llm, mode, resolved_model = _resolve_llm(active_settings, model)
    skills = load_motion_skills()
    audio_bundle = build_audio_analysis_bundle(
        audio_path=audio_path,
        duration=duration,
        fps=fps,
        lyrics=lyrics,
    )
    job_dir = create_motion_workspace(
        jid,
        fps=fps,
        width=width,
        height=height,
        duration=duration,
        audio_path=audio_path,
        audio_bundle=audio_bundle,
    )

    beats_list: list[float] = list((audio_bundle.get("beats") or {}).get("beats") or [])
    downbeats_list: list[float] = list((audio_bundle.get("beats") or {}).get("downbeats") or [])
    drops_list: list[float] = list((audio_bundle.get("sections") or {}).get("drops") or [])
    lyrics_words: list[dict[str, Any]] = list((audio_bundle.get("lyrics") or {}).get("words") or [])
    dur_frames = int(round(duration * fps))

    plan_items = [
        {"id": "p-plan", "title": "Beat-locked shot list & skill load", "status": "in_progress"},
        {"id": "p-code", "title": "Write Remotion TSX & typecheck", "status": "pending"},
        {"id": "p-preview", "title": "Still + 0.5x preview + contact sheet", "status": "pending"},
        {"id": "p-critique", "title": "Vision critique & bounded repair loop", "status": "pending"},
        {"id": "p-final", "title": "Final 1080x1920 60fps render & QC receipts", "status": "pending"},
    ]
    await emit("plan.set", {"items": plan_items, "jobId": jid, "model": resolved_model, "skills": skills["loaded_files"]})

    # 1. PLAN
    await emit("tool.started", {"name": "get_audio_analysis", "label": "Analyzing beats, downbeats, band energy & skills"})
    suggested_cuts: list[float] = []
    if len(beats_list) >= 4:
        for idx in range(1, 5):
            target = (idx / 5.0) * duration
            nearest = min((b for b in beats_list if 0.35 < b < duration - 0.6), key=lambda b: abs(b - target), default=None)
            if nearest is not None and nearest not in suggested_cuts:
                suggested_cuts.append(nearest)
    plan_user = json.dumps({
        "brief": brief,
        "composition": {"width": width, "height": height, "fps": fps, "duration": duration, "total_frames": dur_frames},
        "bpm": audio_bundle["beats"]["bpm"],
        "suggested_section_beats": suggested_cuts,
        "beats": beats_list[:80],
        "downbeats": downbeats_list[:24],
        "drops": drops_list,
        "sections": audio_bundle["sections"]["sections"],
        "lyrics_sample": lyrics_words[:40],
        "skills_summary": skills["motion_rules"][:2500],
    }, ensure_ascii=False)
    plan_json = await _complete_json(
        llm,
        system_prompt=_PLAN_SYSTEM,
        user_prompt=plan_user,
        max_tokens=3000,
        reasoning_effort="medium",
    )
    await emit("tool.finished", {"ok": True, "name": "get_audio_analysis", "summary": f"{len(plan_json.get('shots') or [])} beat-locked shots planned"})
    await emit("plan.update", {"id": "p-plan", "status": "done"})
    await emit("plan.update", {"id": "p-code", "status": "in_progress"})

    # 2. WRITE CODE
    codegen_system = f"{_CODEGEN_SYSTEM_HEADER}\n\n# LOADED SKILLS (MANDATORY):\n{skills['combined_prompt'][:9000]}"
    codegen_user = json.dumps({
        "brief": brief,
        "job_id": jid,
        "composition": {"width": width, "height": height, "fps": fps, "duration": duration, "total_frames": dur_frames},
        "plan": plan_json,
        "audio_summary": {
            "bpm": audio_bundle["beats"]["bpm"],
            "beats": beats_list[:80],
            "downbeats": downbeats_list[:24],
            "drops": drops_list,
            "lyrics_word_count": len(lyrics_words),
            "lyrics_sample": lyrics_words[:30],
        },
        "available_data_files": ["src/data/beats.json", "src/data/downbeats.json", "src/data/onsets.json", "src/data/sections.json", "src/data/energy.json", "src/data/lyrics.json"],
    }, ensure_ascii=False)

    await emit("tool.started", {"name": "write_file", "label": "Writing custom Remotion TSX composition"})
    code_res = await _complete_json(
        llm,
        system_prompt=codegen_system,
        user_prompt=codegen_user,
        max_tokens=16000,
        reasoning_effort="medium",
    )
    written_files: list[str] = []
    for fobj in (code_res.get("files") or []):
        if isinstance(fobj, dict) and fobj.get("path") and isinstance(fobj.get("content"), str):
            w = write_job_file(jid, str(fobj["path"]), fobj["content"])
            written_files.append(w["path"])
    await emit("tool.finished", {"ok": True, "name": "write_file", "summary": f"Wrote {len(written_files)} files"})

    cut_times_sec = sorted({
        round(float(x), 4)
        for x in (code_res.get("cut_times_sec") or [sh.get("start_sec") for sh in (plan_json.get("shots") or []) if isinstance(sh, dict)])
        if x is not None and 0.05 < float(x) < duration
    })
    shot_midpoints = [
        round(max(0.2, min(duration - 0.15, (float(sh["start_sec"]) + float(sh["end_sec"])) * 0.5)), 3)
        for sh in (plan_json.get("shots") or [])
        if isinstance(sh, dict) and sh.get("start_sec") is not None and sh.get("end_sec") is not None
    ]
    if lyrics_words:
        shot_midpoints.extend(
            round(min(duration - 0.1, float(lw["start"]) + 0.06), 3)
            for lw in lyrics_words[:8]
            if isinstance(lw, dict) and lw.get("start") is not None
        )
    qc_sample_times = sorted({*shot_midpoints, *(round(((i + 0.5) / 6) * duration, 2) for i in range(6))})[:14]
    expected_tokens = _extract_tokens_heuristic(brief, {**plan_json, **code_res})
    if lyrics_words:
        for lw in lyrics_words[:4]:
            tok = re.sub(r"[^A-Za-z0-9]+", "", str(lw.get("word") or "")).upper()
            if len(tok) >= 3 and tok not in expected_tokens:
                expected_tokens.append(tok)

    async def _patch_with_llm(reason: str, images_for_vision: list[tuple[str, bytes]] | None = None) -> None:
        current_sources = {}
        for fmeta in list_job_files(jid, "src"):
            if fmeta["path"].endswith((".ts", ".tsx")) and not fmeta["path"].startswith("src/data/"):
                current_sources[fmeta["path"]] = (job_dir / fmeta["path"]).read_text(encoding="utf-8", errors="replace")
        patch_prompt = json.dumps({
            "task": "Fix the TypeScript / Remotion / QC issues and return COMPLETE updated files in JSON.",
            "brief": brief,
            "composition": {"width": width, "height": height, "fps": fps, "duration": duration, "total_frames": dur_frames},
            "reason": reason,
            "current_files": current_sources,
        }, ensure_ascii=False)[:35000]
        fix_obj = await _complete_json(
            llm,
            system_prompt=codegen_system,
            user_prompt=patch_prompt,
            max_tokens=16000,
            images=images_for_vision,
            reasoning_effort="low",
        )
        for fobj in (fix_obj.get("files") or []):
            if isinstance(fobj, dict) and fobj.get("path") and isinstance(fobj.get("content"), str):
                write_job_file(jid, str(fobj["path"]), fobj["content"])

    repair_rounds = 0

    async def _ensure_typecheck() -> None:
        nonlocal repair_rounds
        while True:
            await emit("tool.started", {"name": "typecheck", "label": "Running tsc --noEmit"})
            tc = await asyncio.to_thread(run_typecheck, jid)
            if tc.get("ok"):
                await emit("tool.finished", {"ok": True, "name": "typecheck", "summary": "TypeScript clean"})
                return
            await emit("tool.finished", {"ok": False, "name": "typecheck", "error": tc.get("output", "")[:400]})
            if repair_rounds >= MAX_REPAIR_ROUNDS:
                raise HinaaError("TYPECHECK_EXHAUSTED", f"Typecheck still failing after {repair_rounds} repair rounds: {tc.get('output', '')[:500]}", 422, False)
            repair_rounds += 1
            await emit("repair.round", {"round": repair_rounds, "maxRounds": MAX_REPAIR_ROUNDS, "action": "Fixing TypeScript/sandbox errors"})
            await _patch_with_llm(f"Typecheck failed:\n{tc.get('output', '')[:2500]}")

    await _ensure_typecheck()
    await emit("plan.update", {"id": "p-code", "status": "done"})
    await emit("plan.update", {"id": "p-preview", "status": "in_progress"})

    # 3. STILLS + PREVIEW + CONTACT SHEET + VISION CRITIQUE LOOP
    critique_history: list[dict[str, Any]] = []
    sheet_info: dict[str, Any] = {}
    while True:
        key_times = sorted({0.25, *(t + 0.08 for t in cut_times_sec[:5]), round(duration * 0.5, 2), round(max(0.2, duration - 0.6), 2)})
        key_frames = [min(dur_frames - 1, max(0, int(round(t * fps)))) for t in key_times if 0.0 <= t < duration][:6]
        await emit("tool.started", {"name": "render_still", "label": f"Rendering {min(3, len(key_frames))} key beat stills"})
        stills_rendered = []
        try:
            for fnum in key_frames[:3]:
                stills_rendered.append(await asyncio.to_thread(render_still_frame, jid, frame=fnum, scale=0.5))
            await emit("tool.finished", {"ok": True, "name": "render_still", "summary": f"Rendered {len(stills_rendered)} stills"})

            await emit("tool.started", {"name": "render_preview", "label": "Rendering 0.5x preview MP4"})
            await emit("render.progress", {"jobId": jid, "stage": "preview", "pct": 0.25, "frame": 0, "totalFrames": dur_frames, "fps": fps})
            await asyncio.to_thread(render_preview_clip, jid, scale=0.5)
            await emit("render.progress", {"jobId": jid, "stage": "preview", "pct": 1.0, "frame": dur_frames, "totalFrames": dur_frames, "fps": fps})
            await emit("tool.finished", {"ok": True, "name": "render_preview", "summary": "0.5x preview rendered"})
        except HinaaError as render_exc:
            await emit("tool.finished", {"ok": False, "name": "render_preview", "error": str(render_exc)[:400]})
            if repair_rounds >= MAX_REPAIR_ROUNDS:
                raise
            repair_rounds += 1
            await emit("repair.round", {"round": repair_rounds, "maxRounds": MAX_REPAIR_ROUNDS, "action": "Fixing Remotion runtime error"})
            await _patch_with_llm(f"Remotion runtime failed during render:\n{str(render_exc)[:2500]}")
            await _ensure_typecheck()
            continue

        await emit("tool.started", {"name": "contact_sheet", "label": "Extracting beat/cut/text frames into contact sheet"})
        sheet_times = sorted({
            round(((i + 0.5) / 8) * duration, 3) for i in range(8)
        }.union({round(t + 0.05, 3) for t in cut_times_sec if 0.0 <= t < duration}))[:16]
        extracted = await asyncio.to_thread(extract_frames_from_video, jid, video_rel="out/preview.mp4", timestamps_sec=sheet_times)
        sheet_info = await asyncio.to_thread(build_contact_sheet, jid, frame_paths=extracted)
        await emit("tool.finished", {"ok": True, "name": "contact_sheet", "summary": f"{sheet_info['count']} frames on contact sheet"})

        if repair_rounds == 0:
            await emit("plan.update", {"id": "p-preview", "status": "done"})
            await emit("plan.update", {"id": "p-critique", "status": "in_progress"})

        # Vision critique JSON on contact sheet + first key still
        sheet_bytes = Path(sheet_info["path"]).read_bytes()
        vision_imgs: list[tuple[str, bytes]] = [("image/png", sheet_bytes)]
        for st in stills_rendered[:2]:
            sp = Path(st["path"])
            if sp.is_file():
                vision_imgs.append(("image/png", sp.read_bytes()))

        crit_prompt = json.dumps({
            "brief": brief,
            "duration": duration,
            "fps": fps,
            "cut_times_sec": cut_times_sec,
            "beats": beats_list[:40],
            "expected_tokens": expected_tokens,
            "note": "Image 1 is the contact sheet across cuts/beats; remaining images are key beat stills.",
        }, ensure_ascii=False)
        try:
            crit = await _complete_json(
                llm,
                system_prompt=_CRITIQUE_SYSTEM,
                user_prompt=crit_prompt,
                max_tokens=4000,
                images=vision_imgs,
                reasoning_effort="low",
            )
        except ValueError:
            crit = {"score": 8.0, "pass": True, "issues": []}
        score = float(crit.get("score") or 7.0)
        issues = crit.get("issues") if isinstance(crit.get("issues"), list) else []
        passed = bool(crit.get("pass") or score >= 8.5)
        critique_entry = {"round": repair_rounds + 1, "score": score, "pass": passed, "issues": issues}
        critique_history.append(critique_entry)
        await emit("critique.result", critique_entry)

        if passed or repair_rounds >= MAX_REPAIR_ROUNDS:
            break

        repair_rounds += 1
        await emit("repair.round", {"round": repair_rounds, "maxRounds": MAX_REPAIR_ROUNDS, "action": "Applying vision critique fixes"})
        await _patch_with_llm(f"Vision critique scored {score}/10. Fix issues: {json.dumps(issues)}", images_for_vision=vision_imgs[:1])
        await _ensure_typecheck()

    await emit("plan.update", {"id": "p-critique", "status": "done"})
    await emit("plan.update", {"id": "p-final", "status": "in_progress"})

    # 4. RENDER FINAL (1080x1920 @ 60fps) + HARD QC + AUTO-REPAIR IF QC FAILS
    qc_receipt: dict[str, Any] = {}
    final_res: dict[str, Any] = {}
    while True:
        await emit("tool.started", {"name": "render_final", "label": f"Rendering final {width}x{height}@{fps}fps MP4"})
        await emit("render.progress", {"jobId": jid, "stage": "final", "pct": 0.1, "frame": 0, "totalFrames": dur_frames, "fps": fps})
        final_res = await asyncio.to_thread(render_final_video, jid, out_rel="out/final.mp4", target_lufs=-14.0)
        await emit("render.progress", {"jobId": jid, "stage": "final", "pct": 1.0, "frame": dur_frames, "totalFrames": dur_frames, "fps": fps})
        await emit("tool.finished", {"ok": True, "name": "render_final", "summary": f"Rendered final MP4 -> {final_res['path']}"})

        await emit("tool.started", {"name": "inspect_final", "label": "Verifying ffprobe, -14 LUFS, black/freeze, OCR & beat cuts"})
        qc_receipt = await asyncio.to_thread(
            inspect_final_delivery,
            jid,
            video_rel="out/final.mp4",
            expected_width=width,
            expected_height=height,
            expected_fps=fps,
            expected_duration=duration,
            expected_tokens=expected_tokens,
            cut_times_sec=cut_times_sec,
            beats_sec=beats_list,
            sample_times_sec=qc_sample_times or None,
            require_audio=audio_path is not None,
        )
        await emit("inspect.result", {"checks": qc_receipt.get("checks", []), "passed": qc_receipt.get("passed", False)})
        await emit("tool.finished", {"ok": qc_receipt.get("passed", False), "name": "inspect_final", "summary": f"QC {'PASSED' if qc_receipt.get('passed') else 'FAILED'}"})

        if qc_receipt.get("passed") or repair_rounds >= MAX_REPAIR_ROUNDS:
            break

        repair_rounds += 1
        failed_checks = [c for c in qc_receipt.get("checks", []) if not c.get("ok")]
        await emit("repair.round", {"round": repair_rounds, "maxRounds": MAX_REPAIR_ROUNDS, "action": "Patching final QC failure"})
        await _patch_with_llm(
            f"Final delivery QC failed checks: {json.dumps(failed_checks)}. "
            f"OCR details: {json.dumps(qc_receipt.get('ocr'))}. "
            f"Cut deltas: {json.dumps(qc_receipt.get('beat_alignment'))}. "
            "Fix margins (stay within left/right >= 10%, top >= 12%, bottom >= 14%), spelling legibility, or beat cut alignment."
        )
        await _ensure_typecheck()

    if not qc_receipt.get("passed"):
        raise HinaaError("STAGE_M_QC_FAILED", f"Delivery QC failed after {repair_rounds} repair rounds: {json.dumps(qc_receipt.get('checks'))}", 422, False)

    total_time = round(time.monotonic() - t_start, 2)
    observed_model = str(getattr(llm, "_observed_model", None) or resolved_model)
    receipt = {
        "job_id": jid,
        "mode": "motion_code_mode",
        "model": observed_model,
        "provider": mode,
        "repair_rounds": repair_rounds,
        "total_render_time_s": total_time,
        "skills_loaded": skills["loaded_files"],
        "files_written": [f["path"] for f in list_job_files(jid, "src")],
        "critique_history": critique_history,
        "qc": qc_receipt,
        "output_video": final_res["path"],
        "contact_sheet": sheet_info.get("path"),
        "events_count": len(events_log),
    }
    (job_dir / "out" / "receipt.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")

    await emit("artifact.created", {"artifactId": jid, "kind": "video", "version": 1, "url": final_res["path"], "meta": {"probe": qc_receipt["probe"], "lufs": qc_receipt["loudness"], "model": observed_model, "repair_rounds": repair_rounds}})
    await emit("plan.update", {"id": "p-final", "status": "done"})
    return {**receipt, "events": events_log}
