"""Phase 4 Creative Director: converts brief + Phase 3 beat/drop/energy data + assets into Remotion shot specs."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import os
import re
import time
import uuid
from collections import OrderedDict
from typing import Any, Literal

from ..motion_studio.planner import ASPECT_DIMENSIONS, _extract_aspect, _extract_beats_and_lockup
from .schema import (
    GradeType,
    RemotionEvent,
    RemotionShot,
    RemotionVideoSpec,
    resample_energy_to_fps,
    snap_time_to_grid,
)
from .sfx import place_sfx

logger = logging.getLogger("hinaa.remotion.director")

_ACCENT_BY_GRADE: dict[str, str] = {
    "tealOrange": "#38bdf8",
    "noir": "#f8fafc",
    "neon": "#22d3ee",
    "warmFilm": "#fbbf24",
    "none": "#38bdf8",
}


def _infer_grade_with_reason(brief: str, explicit_grade: str | None) -> tuple[GradeType, str]:
    if explicit_grade in ("none", "tealOrange", "noir", "neon", "warmFilm"):
        return explicit_grade, f"explicit:{explicit_grade}"  # type: ignore[return-value]
    return "none", "neutral_default_ungraded"


def _infer_grade(brief: str, explicit_grade: str | None) -> GradeType:
    return _infer_grade_with_reason(brief, explicit_grade)[0]


_BRIEF_STOPWORDS = frozenset({
    "MAKE", "CREATE", "BUILD", "RENDER", "GENERATE", "PRODUCE", "A", "AN", "THE", "FOR",
    "WITH", "AND", "OR", "TO", "OF", "ON", "THIS", "THAT", "TRACK", "SONG", "AUDIO",
    "REMOTION", "VIDEO", "REEL", "EDIT", "TYPOGRAPHY", "STYLE", "STYLED", "SECOND",
    "SECONDS", "LEVEL", "CLAUDE", "TEXT", "TITLE", "WORDS", "KINETIC", "MOTION",
    "DARK", "CINEMATIC", "CLEAN", "COOL", "EPIC", "AWESOME", "PLEASE", "PLS", "BRO",
})


def _extract_subject_copy(brief: str) -> tuple[str, str, str, list[str]]:
    """Extract clean on-screen typography copy instead of printing prompt instructions verbatim."""
    raw = str(brief or "").strip()
    quoted = [q.strip() for q in re.findall(r'["\']([^"\']{1,36})["\']', raw) if q.strip()]
    text_tag = re.search(
        r"(?i)\b(?:with\s+(?:the\s+)?text|featuring|titled?|saying|text\s*[:=])\s+([A-Za-z0-9][A-Za-z0-9 '&._-]{0,28}?)(?=\s*(?:,|;|\.|!|\n|\bdark\b|\bcinematic\b|\bon\s+this\b|$))",
        raw,
    )
    explicit_subject = (text_tag.group(1).strip() if text_tag else (quoted[0] if quoted else ""))
    if "\n" in raw or "->" in raw or "|" in raw or "/" in raw:
        phrases, lockup = _extract_beats_and_lockup(raw)
    else:
        phrases, lockup = ([explicit_subject] if explicit_subject else []), explicit_subject

    clean_phrases: list[str] = []
    for ph in phrases:
        words_in = [re.sub(r"[^A-Za-z0-9'&-]+", "", w).strip() for w in ph.split()]
        kept = [w for w in words_in if w and w.upper() not in _BRIEF_STOPWORDS and not re.fullmatch(r"\d+S?", w, re.I)]
        cand = " ".join(kept[:3]).strip()
        if cand and cand.upper() not in {c.upper() for c in clean_phrases}:
            clean_phrases.append(cand.upper()[:22])

    hero = (explicit_subject.upper()[:22] if explicit_subject else (clean_phrases[0] if clean_phrases else "HINA"))
    is_katana = bool(re.search(r"(?i)\b(?:katana|blade|slash|samurai|sword)\b", raw))
    impact = (
        clean_phrases[1]
        if len(clean_phrases) > 1
        else ("KATANA CUT" if is_katana else f"{hero} IMPACT")[:18]
    )
    outro = (lockup.upper()[:22] if lockup and lockup.upper() not in {p for p in _BRIEF_STOPWORDS} else hero)
    words = [w.upper()[:16] for w in ([hero] + clean_phrases + (["KATANA", "PRECISION", "SHADOW", "IGNITE"] if is_katana else ["CRAFT", "EVERY", "FRAME", "PULSE"]))]
    dedup_words: list[str] = []
    for w in words:
        for tok in w.split():
            if tok and tok not in dedup_words and tok not in _BRIEF_STOPWORDS:
                dedup_words.append(tok)
    return hero, impact, outro, (dedup_words[:5] or [hero, "PURE", "PRECISION", "MOTION", "SIGNAL"])


def _extract_display_words(brief: str, max_words: int = 5) -> list[str]:
    _, _, _, words = _extract_subject_copy(brief)
    return words[:max_words]


def build_deterministic_remotion_plan(
    brief: str,
    *,
    music: dict[str, Any] | None = None,
    assets: list[dict[str, Any] | str] | None = None,
    aspect: str | None = None,
    width: int | None = None,
    height: int | None = None,
    duration_seconds: float | None = None,
    fps: int = 30,
    grade: str | None = None,
    transition_out: str | None = None,
    letterbox: bool = False,
) -> dict[str, Any]:
    """
    Deterministically direct a beat-synced multi-shot Remotion composition from a brief,
    optional Phase 3 music analysis (`bpm`, `beat_times_sec`, `downbeats_sec`, `drop_times_sec`, `energy_curve`),
    and optional image/video/blender assets.
    """
    resolved_aspect = _extract_aspect(brief, aspect)
    base_w, base_h = ASPECT_DIMENSIONS.get(resolved_aspect, (1080, 1920))
    w = int(width or base_w)
    h = int(height or base_h)
    eff_fps = max(12, min(60, int(fps)))

    music_dur = float(music.get("duration_seconds") or 0.0) if music else 0.0
    if duration_seconds is not None:
        dur = max(2.0, min(90.0, float(duration_seconds)))
    elif music_dur >= 2.0:
        dur = max(3.0, min(30.0, music_dur))
    else:
        dur = 12.0

    resolved_grade, grade_reason = _infer_grade_with_reason(brief, grade)
    accent = _ACCENT_BY_GRADE.get(resolved_grade, "#38bdf8")

    beats_raw = [float(b) for b in (music or {}).get("beat_times_sec", []) if 0.0 <= float(b) < dur]
    downbeats_raw = [float(d) for d in (music or {}).get("downbeats_sec", []) if 0.4 <= float(d) < dur - 0.5]
    drops_raw = [float(d) for d in (music or {}).get("drop_times_sec", []) if 1.2 <= float(d) < dur - 0.8]
    snap_grid = sorted(set(downbeats_raw + drops_raw))

    hero_phrase, impact_phrase, outro_phrase, words_list = _extract_subject_copy(brief)

    # Calculate rhythmic cut points snapped cleanly to downbeats & drops
    if dur < 5.0:
        t1 = snap_time_to_grid(dur * 0.45, snap_grid or beats_raw, min_t=1.0, max_t=dur - 1.2)
        t2 = dur
        cut_points = [0.0, t1, t2]
    elif dur >= 10.0:
        t1 = snap_time_to_grid(dur * 0.17, snap_grid or beats_raw, min_t=1.4, max_t=dur * 0.25)
        t2 = snap_time_to_grid(dur * 0.38, downbeats_raw or beats_raw, min_t=t1 + 1.4, max_t=dur * 0.48)
        default_drop = drops_raw[0] if drops_raw else dur * 0.56
        t3 = snap_time_to_grid(default_drop, drops_raw or downbeats_raw or beats_raw, min_t=t2 + 1.2, max_t=dur * 0.68)
        t4 = snap_time_to_grid(dur * 0.80, snap_grid or beats_raw, min_t=t3 + 1.2, max_t=dur - 1.2)
        cut_points = [0.0, t1, t2, t3, t4, round(dur, 3)]
    else:
        default_drop = drops_raw[0] if drops_raw else dur * 0.52
        t1 = snap_time_to_grid(min(2.6, dur * 0.25), snap_grid or beats_raw, min_t=1.2, max_t=max(1.4, default_drop - 1.0))
        t2 = snap_time_to_grid(default_drop, drops_raw or downbeats_raw or beats_raw, min_t=t1 + 1.0, max_t=dur - 1.8)
        t3 = snap_time_to_grid(dur * 0.80, snap_grid or beats_raw, min_t=t2 + 1.0, max_t=dur - 0.9)
        cut_points = [0.0, t1, t2, t3, round(dur, 3)]

    trans_pref = transition_out if transition_out in ("none", "flash", "lightLeak", "zoomThrough") else None
    shots: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    slash_delay = min(0.45, (cut_points[1] - cut_points[0]) * 0.35)
    slash_frames = max(6, int(round(slash_delay * eff_fps)))
    shots.append({
        "id": "shot_hook",
        "start": cut_points[0],
        "end": cut_points[1],
        "component": "KatanaSlice",
        "props": {
            "text": hero_phrase.upper(),
            "subtext": "BEAT SYNCED" if music else "MOTION STUDIO",
            "slashAt": slash_frames,
            "accent": accent,
        },
        "shake": round(slash_delay + 0.06, 3),
        "transitionOut": trans_pref or "flash",
    })
    events.append({"t": round(slash_delay, 3), "kind": "slash"})

    if len(cut_points) == 3:
        # Compact 2-shot structure for short previews (< 5s)
        shots.append({
            "id": "shot_drop",
            "start": cut_points[1],
            "end": cut_points[2],
            "component": "AuraTitle",
            "props": {"text": outro_phrase.upper(), "subtext": "HINA REMOTION", "color": accent},
            "shake": 0.12,
            "transitionOut": trans_pref or "none",
        })
        events.append({"t": round(cut_points[1], 3), "kind": "impact"})
    else:
        # Shot 2: KineticWords synced to beat timestamps inside [t1, t2]
        seg2_dur = cut_points[2] - cut_points[1]
        seg2_beats = [round(b - cut_points[1], 3) for b in beats_raw if cut_points[1] <= b < cut_points[2] - 0.15]
        word_cues: list[dict[str, Any]] = []
        if len(seg2_beats) >= 2:
            chosen_beats = seg2_beats[: len(words_list)]
            # Always start first word at 0.0 so frame 0 of Shot 2 hits immediately
            chosen_beats[0] = 0.0
            for idx, bt in enumerate(chosen_beats):
                word_cues.append({"text": words_list[idx % len(words_list)], "at": bt})
                events.append({"t": round(cut_points[1] + bt, 3), "kind": "text_slam"})
        else:
            step_w = seg2_dur / max(1, len(words_list))
            for idx, wtxt in enumerate(words_list):
                wt = round(idx * step_w, 3)
                word_cues.append({"text": wtxt, "at": wt})
                events.append({"t": round(cut_points[1] + wt, 3), "kind": "text_slam"})

        shots.append({
            "id": "shot_words",
            "start": cut_points[1],
            "end": cut_points[2],
            "component": "KineticWords",
            "props": {"words": word_cues, "accent": accent},
            "transitionOut": trans_pref or "zoomThrough",
        })
        if cut_points[2] >= 2.0:
            events.append({"t": round(cut_points[2], 3), "kind": "riser"})
        events.append({"t": round(cut_points[2], 3), "kind": "whip"})

        # Shot 3: Main drop impact (ImageKenBurns/VideoLayer if media supplied, else SpeedLinesHit)
        media_item = next((a for a in (assets or []) if isinstance(a, dict) and a.get("src")), None)
        if media_item and media_item.get("kind") == "video":
            shot3_comp = "VideoLayer"
            shot3_props = {"src": media_item["src"], "playbackRate": float(media_item.get("playbackRate", 1.0))}
        elif media_item:
            shot3_comp = "ImageKenBurns"
            shot3_props = {"src": media_item["src"], "from": 1.04, "to": 1.22, "caption": impact_phrase.upper()}
        else:
            hit_delay = min(0.26, (cut_points[3] - cut_points[2]) * 0.25)
            shot3_comp = "SpeedLinesHit"
            shot3_props = {
                "text": impact_phrase.upper(),
                "hitAt": max(4, int(round(hit_delay * eff_fps))),
                "accent": accent,
            }

        shots.append({
            "id": "shot_drop",
            "start": cut_points[2],
            "end": cut_points[3],
            "component": shot3_comp,
            "props": shot3_props,
            "shake": 0.16,
            "transitionOut": trans_pref or "lightLeak",
        })
        events.append({"t": round(cut_points[2], 3), "kind": "impact"})

        if len(cut_points) >= 6:
            mid_slash_dur = cut_points[4] - cut_points[3]
            mid_slash_at = max(6, int(round(min(0.32, mid_slash_dur * 0.25) * eff_fps)))
            shots.append({
                "id": "shot_contrast_slash",
                "start": cut_points[3],
                "end": cut_points[4],
                "component": "KatanaSlice",
                "props": {
                    "text": hero_phrase.upper(),
                    "subtext": f"{int(round(music['bpm']))} BPM CUT" if music and music.get("bpm") else "RHYTHMIC CUT",
                    "slashAt": mid_slash_at,
                    "accent": "#22d3ee" if resolved_grade != "neon" else "#f43f5e",
                },
                "shake": 0.14,
                "transitionOut": trans_pref or "flash",
            })
            events.append({"t": round(cut_points[3] + min(0.32, mid_slash_dur * 0.25), 3), "kind": "slash"})

        # Shot 4 / Outro: Audio-reactive AuraTitle outro echoing the hook
        outro_start = cut_points[-2]
        shots.append({
            "id": "shot_outro",
            "start": outro_start,
            "end": cut_points[-1],
            "component": "AuraTitle",
            "props": {
                "text": outro_phrase.upper(),
                "subtext": f"{int(round(music['bpm']))} BPM · HINA" if music and music.get("bpm") else "HINA MOTION",
                "color": "#8b7bff" if resolved_grade == "neon" else accent,
            },
            "shake": None,
            "transitionOut": "none",
        })

    energy_frames = resample_energy_to_fps(
        (music or {}).get("energy_curve"),
        dur,
        eff_fps,
    )
    sfx_preview = place_sfx(events, duration_seconds=dur)

    spec = RemotionVideoSpec.model_validate({
        "fps": eff_fps,
        "width": w,
        "height": h,
        "duration": round(dur, 3),
        "music": (music or {}).get("staged_music_path"),
        "energy": energy_frames,
        "sfx": sfx_preview,
        "grade": resolved_grade,
        "letterbox": letterbox,
        "shots": shots,
    })

    return {
        "spec": spec.model_dump(mode="json"),
        "events": [RemotionEvent.model_validate(e).model_dump(mode="json") for e in events],
        "meta": {
            "aspect": resolved_aspect,
            "width": spec.width,
            "height": spec.height,
            "fps": spec.fps,
            "duration": spec.duration,
            "grade": spec.grade,
            "grade_reason": grade_reason,
            "shot_count": len(spec.shots),
            "beat_synced": bool(beats_raw or downbeats_raw),
            "bpm": (music or {}).get("bpm"),
            "drops": drops_raw,
            "direction_source": "fallback_plan",
            "fallback_plan": True,
            "direction_label": "fallback plan",
            "fallback_reason": "Deterministic rule planner invoked.",
        },
    }


def _extract_json_object(raw: str) -> dict[str, Any]:
    txt = str(raw or "").strip()
    fence = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", txt, re.IGNORECASE)
    if fence:
        txt = fence.group(1).strip()
    elif not txt.startswith("{"):
        brace = re.search(r"\{[\s\S]*\}", txt)
        if brace:
            txt = brace.group(0)
    parsed = json.loads(txt)
    if not isinstance(parsed, dict):
        raise ValueError("LLM director response must be a JSON object.")
    return parsed


def _normalize_llm_plan_payload(
    payload: dict[str, Any],
    *,
    brief: str,
    music: dict[str, Any] | None,
    width: int,
    height: int,
    duration: float,
    fps: int,
    resolved_aspect: str,
    explicit_grade: str | None,
    explicit_transition: str | None,
    letterbox: bool,
) -> dict[str, Any]:
    beats_raw = [float(b) for b in (music or {}).get("beat_times_sec", []) if 0.0 <= float(b) < duration]
    downbeats_raw = [float(d) for d in (music or {}).get("downbeats_sec", []) if 0.4 <= float(d) < duration - 0.5]
    drops_raw = [float(d) for d in (music or {}).get("drop_times_sec", []) if 0.8 <= float(d) < duration - 0.6]
    snap_grid = sorted(set(downbeats_raw + drops_raw))

    raw_grade = payload.get("grade")
    grade_str = raw_grade.strip() if isinstance(raw_grade, str) else None
    grade_reason = str(payload.get("grade_reason") or payload.get("gradeReason") or "").strip() or None
    grade_val = _infer_grade(brief, explicit_grade or grade_str)
    accent = _ACCENT_BY_GRADE.get(grade_val, "#38bdf8")

    raw_shots = payload.get("shots")
    if not isinstance(raw_shots, list) or len(raw_shots) == 0:
        raise ValueError("LLM director returned empty shots array.")

    norm_shots: list[dict[str, Any]] = []
    valid_components = {"KatanaSlice", "KineticWords", "AuraTitle", "SpeedLinesHit", "ImageKenBurns", "VideoLayer"}
    valid_trans = {"none", "flash", "lightLeak", "zoomThrough"}
    prev_end = 0.0
    total = len(raw_shots[:12])
    for idx, item in enumerate(raw_shots[:12]):
        if not isinstance(item, dict):
            continue
        comp = str(item.get("component") or "KineticWords")
        if comp not in valid_components:
            comp = "KineticWords"
        raw_start = float(item.get("start") if item.get("start") is not None else prev_end)
        raw_end = float(item.get("end") if item.get("end") is not None else (duration if idx == total - 1 else raw_start + (duration / total)))
        start = 0.0 if idx == 0 else prev_end
        if idx == total - 1:
            end = round(duration, 3)
        else:
            snapped_end = snap_time_to_grid(raw_end, snap_grid or beats_raw, min_t=start + 0.6, max_t=max(start + 0.7, duration - 0.6))
            end = round(min(duration - 0.4, max(start + 0.6, snapped_end)), 3)
        if end <= start:
            end = round(min(duration, start + 0.6), 3)
        prev_end = end

        props = dict(item.get("props") or {})
        shot_dur = end - start
        if comp == "KatanaSlice":
            props["text"] = str(props.get("text") or "HINA").upper()[:26]
            props.setdefault("accent", accent)
            props["slashAt"] = max(4, min(int(shot_dur * fps * 0.6), int(props.get("slashAt") or round(fps * 0.35))))
        elif comp == "SpeedLinesHit":
            props["text"] = str(props.get("text") or "HINA").upper()[:24]
            props.setdefault("accent", accent)
            props["hitAt"] = max(2, min(int(shot_dur * fps * 0.5), int(props.get("hitAt") or round(fps * 0.22))))
        elif comp == "AuraTitle":
            props["text"] = str(props.get("text") or "HINA").upper()[:28]
            props.setdefault("color", accent)
        elif comp == "KineticWords":
            raw_words = props.get("words")
            clean_words: list[dict[str, Any]] = []
            if isinstance(raw_words, list):
                for w_idx, w_item in enumerate(raw_words[:8]):
                    if isinstance(w_item, dict) and str(w_item.get("text") or "").strip():
                        wt = round(max(0.0, min(shot_dur - 0.15, float(w_item.get("at") or 0.0))), 3)
                        clean_words.append({"text": str(w_item["text"]).strip().upper()[:18], "at": 0.0 if w_idx == 0 else wt})
                    elif isinstance(w_item, str) and w_item.strip():
                        wt = round((w_idx / max(1, len(raw_words))) * shot_dur * 0.85, 3)
                        clean_words.append({"text": w_item.strip().upper()[:18], "at": 0.0 if w_idx == 0 else wt})
            if not clean_words:
                clean_words = [{"text": w, "at": round((i / max(1, len(_extract_display_words(brief)))) * shot_dur * 0.8, 3)} for i, w in enumerate(_extract_display_words(brief))]
                if clean_words:
                    clean_words[0]["at"] = 0.0
            props["words"] = clean_words
            props.setdefault("accent", accent)

        trans_out = str(explicit_transition or item.get("transitionOut") or ("none" if idx == total - 1 else "flash"))
        if trans_out not in valid_trans:
            trans_out = "flash"
        if idx == total - 1 and not explicit_transition:
            trans_out = "none"

        norm_shots.append({
            "id": str(item.get("id") or f"shot_{idx + 1}")[:48],
            "start": round(start, 3),
            "end": round(end, 3),
            "component": comp,
            "props": props,
            "shake": float(item["shake"]) if item.get("shake") is not None else None,
            "transitionOut": trans_out,
        })

    if not norm_shots:
        raise ValueError("LLM director produced zero valid shots.")
    if norm_shots[-1]["end"] < duration:
        norm_shots[-1]["end"] = round(duration, 3)

    valid_kinds = {"slash", "impact", "whip", "text_slam", "riser", "glitch"}
    norm_events: list[dict[str, Any]] = []
    for ev in (payload.get("events") or []):
        if not isinstance(ev, dict):
            continue
        kind = str(ev.get("kind") or "").strip().lower()
        if kind not in valid_kinds:
            continue
        ev_t = round(max(0.0, min(duration - 0.1, float(ev.get("t") or 0.0))), 3)
        norm_events.append({"t": ev_t, "kind": kind})

    # Ensure cuts & hits always carry concrete SFX events
    if not norm_events:
        for s_idx, s in enumerate(norm_shots):
            if s["component"] == "KatanaSlice":
                slash_sec = round(s["start"] + (int(s["props"].get("slashAt", 8)) / max(1, fps)), 3)
                norm_events.append({"t": slash_sec, "kind": "slash"})
            elif s["component"] == "SpeedLinesHit":
                norm_events.append({"t": round(s["start"], 3), "kind": "impact"})
            elif s_idx > 0:
                norm_events.append({"t": round(s["start"], 3), "kind": "whip"})

    sfx_preview = place_sfx(norm_events, duration_seconds=duration)
    energy_frames = resample_energy_to_fps((music or {}).get("energy_curve"), duration, fps)
    spec = RemotionVideoSpec.model_validate({
        "fps": fps,
        "width": width,
        "height": height,
        "duration": round(duration, 3),
        "music": (music or {}).get("staged_music_path"),
        "energy": energy_frames,
        "sfx": sfx_preview,
        "grade": grade_val,
        "letterbox": bool(letterbox or payload.get("letterbox", False)),
        "shots": norm_shots,
    })

    return {
        "spec": spec.model_dump(mode="json"),
        "events": [RemotionEvent.model_validate(e).model_dump(mode="json") for e in norm_events],
        "meta": {
            "aspect": resolved_aspect,
            "width": spec.width,
            "height": spec.height,
            "fps": spec.fps,
            "duration": spec.duration,
            "grade": spec.grade,
            "grade_reason": grade_reason,
            "shot_count": len(spec.shots),
            "beat_synced": bool(beats_raw or downbeats_raw),
            "bpm": (music or {}).get("bpm"),
            "drops": drops_raw,
        },
    }


async def _direct_remotion_via_llm(
    brief: str,
    *,
    music: dict[str, Any] | None,
    assets: list[dict[str, Any] | str] | None,
    resolved_aspect: str,
    width: int,
    height: int,
    duration: float,
    fps: int,
    grade: str | None,
    transition_out: str | None,
    letterbox: bool,
    variation_seed: str | None = None,
    reference_style: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    """Use the primary non-Flash/non-Mini LLM as Remotion Shot Director."""
    from ..brain_ledger import aliases_for, fingerprint_for, newest_verdict, row_for_brain
    from ..config import get_settings
    from ..routing_policy import (
        PRIMARY_SOL_MODEL,
        PRIMARY_SOL_PROVIDER,
        PRIMARY_XKIRO_PROVIDER,
        get_approved_fallback_models,
        is_denylisted_model,
        resolve_primary_config,
    )
    from ..services import ProviderRouter

    settings = get_settings()
    p_prov, p_mod = resolve_primary_config(settings)
    approved_fallbacks = [
        m for m in get_approved_fallback_models(settings) if not is_denylisted_model(m)
    ]
    raw_candidates: list[tuple[str, str | None]] = []

    def _provider_ready(pid: str) -> bool:
        if pid in {"openai", "openai-responses"}:
            return bool(settings.openai_configured)
        if pid == PRIMARY_XKIRO_PROVIDER:
            return bool(settings.xkiro_configured) and settings.is_provider_enabled("xkiro")
        return settings.is_provider_enabled(pid)

    if _provider_ready(p_prov) and p_mod and not is_denylisted_model(p_mod):
        raw_candidates.append((p_prov, p_mod))
    elif settings.openai_configured and not is_denylisted_model(p_mod):
        raw_candidates.append((PRIMARY_SOL_PROVIDER, p_mod or PRIMARY_SOL_MODEL))

    fb_provider = p_prov if _provider_ready(p_prov) else PRIMARY_SOL_PROVIDER
    for fb_model in approved_fallbacks:
        pair_fb = (fb_provider, fb_model)
        if _provider_ready(fb_provider) and pair_fb not in raw_candidates:
            raw_candidates.append(pair_fb)

    def _is_healthy_or_untested(mode_id: str) -> bool:
        try:
            row = row_for_brain(mode_id)
            if row is None:
                return True
            fp = fingerprint_for(settings, row)
            v = newest_verdict(aliases_for(row), fingerprints={a: fp for a in aliases_for(row)})
            return v is None or v.ok or v.state != "unavailable"
        except Exception:
            return True

    candidates = [c for c in raw_candidates if _is_healthy_or_untested(c[0])] or raw_candidates

    if not candidates:
        raise RuntimeError(
            f"Locked primary '{PRIMARY_SOL_PROVIDER}:{PRIMARY_SOL_MODEL}' is not configured for Remotion direction (no unapproved fallback permitted)."
        )

    beats_summary = {
        "bpm": (music or {}).get("bpm"),
        "beat_times_sec": [round(float(x), 3) for x in ((music or {}).get("beat_times_sec") or [])[:160]],
        "downbeats_sec": [round(float(x), 3) for x in ((music or {}).get("downbeats_sec") or [])[:64]],
        "drop_times_sec": [round(float(x), 3) for x in ((music or {}).get("drop_times_sec") or [])[:24]],
        "sections": (music or {}).get("sections") or [],
    }
    if duration <= 15.5:
        shot_range_hint = "4-6 dynamic shots"
    elif duration <= 35.5:
        shot_range_hint = "8-14 dynamic shots (intro -> build -> drop -> chorus -> outro)"
    elif duration <= 65.5:
        shot_range_hint = "14-24 dynamic shots (intro -> verse -> pre-drop -> drop -> bridge -> climax -> outro)"
    else:
        shot_range_hint = "20-36 dynamic shots spanning the full song arc"

    ref_prompt_hint = ""
    ref_compact: dict[str, Any] | None = None
    if isinstance(reference_style, dict) and reference_style:
        ref_compact = {
            k: reference_style.get(k)
            for k in (
                "aspect",
                "avg_shot_length_sec",
                "cuts_per_minute",
                "pacing",
                "dominant_palette",
                "suggested_accent",
                "suggested_grade",
                "polarity",
                "letterbox",
                "typography_style_hint",
                "peak_motion_times_sec",
            )
            if reference_style.get(k) is not None
        }
        ref_prompt_hint = (
            " MATCH `reference_style` closely: mirror its `avg_shot_length_sec` pacing, `suggested_grade` (unless `requested_grade` overrides), "
            "`suggested_accent` hex color, `letterbox`, and `typography_style_hint`."
        )

    sys_prompt = (
        "You are an Anime Motion Graphics Director (AMV & kinetic typography) returning ONE compact raw JSON object for Remotion 4.\n"
        "Exact output format: "
        '{"grade":"<chosen_grade>","grade_reason":"brief mood rationale","letterbox":true,"shots":[{"id":"s1","start":0.0,"end":2.4,"component":"KatanaSlice","props":{"text":"HINA","subtext":"140 BPM","slashAt":18,"accent":"#22d3ee"},"shake":0.4,"transitionOut":"flash"}],'
        '"events":[{"t":0.3,"kind":"slash"}]}\n'
        "Allowed `component` & `props` ONLY:\n"
        "- `KatanaSlice`: {\"text\",\"subtext\",\"slashAt\":<int frame>,\"accent\":\"#hex\"}\n"
        "- `KineticWords`: {\"words\":[{\"text\",\"at\":<float sec relative to shot start; first word 0>}],\"accent\":\"#hex\"}\n"
        "- `SpeedLinesHit`: {\"text\",\"hitAt\":<int frame>,\"accent\":\"#hex\"}\n"
        "- `AuraTitle`: {\"text\",\"subtext\",\"color\":\"#hex\"}\n"
        "Allowed `transitionOut`: `flash`,`lightLeak`,`zoomThrough`,`none`. Allowed `grade`: `tealOrange`,`noir`,`neon`,`warmFilm`,`none`.\n"
        "Allowed `events` kinds: `slash`,`impact`,`whip`,`text_slam`,`riser`,`glitch`.\n"
        f"Rules: Cover [0, duration] contiguously with {shot_range_hint}; snap cuts to `downbeats_sec`/`drop_times_sec`; "
        "on drops trigger high-energy `SpeedLinesHit` or `KatanaSlice` shots; vary word rhythm across song sections; "
        "choose `grade` organically from the brief mood (e.g. `noir` for monochrome/noir shadow requests, `warmFilm` for analog/vintage/acoustic, `neon` for cyber/phonk/glitch, `tealOrange` for rich deep cinema, `none` for minimal Swiss/editorial looks — NEVER hardcode one default across different moods) and justify it in `grade_reason`."
        f"{ref_prompt_hint} "
        "Respect `variation_seed` by inventing fresh shot rhythm, phrasing, and accent choices rather than repeating static templates. "
        "Do NOT invent extra top-level keys (keep only grade, grade_reason, letterbox, shots, events); return ONLY raw minified JSON."
    )
    user_payload: dict[str, Any] = {
        "brief": brief,
        "variation_seed": variation_seed or uuid.uuid4().hex[:8],
        "width": width,
        "height": height,
        "fps": fps,
        "duration_seconds": round(duration, 3),
        "requested_grade": grade,
        "requested_transition_out": transition_out,
        "letterbox": letterbox,
        "music_beatmap": beats_summary,
        "assets": assets or [],
    }
    if ref_compact:
        user_payload["reference_style"] = ref_compact
    user_prompt = json.dumps(user_payload, ensure_ascii=False)

    configured_effort = str(getattr(settings, "reasoning_effort_default", "medium") or "medium").strip().lower()
    director_effort = "high" if configured_effort == "high" else "medium"

    router = ProviderRouter(settings)
    last_err: Exception | None = None
    slow_failures = 0
    for mode_cand, model_cand in candidates:
        call_t0 = time.monotonic()
        try:
            llm = router.llm(mode_cand, model_cand)
            if not hasattr(llm, "complete_raw_agentic"):
                continue
            import inspect as _dir_inspect

            call_kw: dict[str, Any] = {
                "system_prompt": sys_prompt,
                "user_prompt": user_prompt,
                "max_tokens": 4800 if duration >= 28.0 else 2400,
            }
            try:
                sig_dir = _dir_inspect.signature(llm.complete_raw_agentic)
                has_varkw = any(p.kind == _dir_inspect.Parameter.VAR_KEYWORD for p in sig_dir.parameters.values())
                if has_varkw or "reasoning_effort" in sig_dir.parameters:
                    call_kw["reasoning_effort"] = director_effort
            except Exception:
                pass
            raw_text = await asyncio.wait_for(
                llm.complete_raw_agentic(**call_kw),
                timeout=90.0,
            )
            payload = _extract_json_object(raw_text)
            normalized = _normalize_llm_plan_payload(
                payload,
                brief=brief,
                music=music,
                width=width,
                height=height,
                duration=duration,
                fps=fps,
                resolved_aspect=resolved_aspect,
                explicit_grade=grade,
                explicit_transition=transition_out,
                letterbox=letterbox,
            )
            used_model = str(getattr(llm, "_observed_model", None) or getattr(llm, "model", None) or model_cand or "")
            label = f"LLM Creative Director ({mode_cand} · {used_model})"
            try:
                from ..brain_ledger import fingerprint_for as _fp_for, record_call as _rec_call, row_for_brain as _rfb
                _row = _rfb(mode_cand)
                _rec_call(mode_cand, ok=True, model=used_model, fingerprint=_fp_for(settings, _row) if _row else None)
            except Exception:
                pass
            normalized["meta"]["direction_source"] = "llm_director"
            normalized["meta"]["fallback_plan"] = False
            normalized["meta"]["direction_label"] = label
            normalized["meta"]["fallback_reason"] = None
            normalized["meta"]["variation_seed"] = variation_seed
            normalized["meta"]["reasoning_effort"] = director_effort
            return normalized, label
        except Exception as exc:
            last_err = exc
            try:
                from ..brain_ledger import fingerprint_for as _fp_for, record_call as _rec_call, row_for_brain as _rfb
                _row = _rfb(mode_cand)
                _rec_call(
                    mode_cand,
                    ok=False,
                    code=str(getattr(exc, "code", "") or type(exc).__name__),
                    detail=str(exc)[:180],
                    model=str(model_cand or ""),
                    fingerprint=_fp_for(settings, _row) if _row else None,
                )
            except Exception:
                pass
            logger.info("LLM Remotion director candidate %s (%s) unavailable: %s", mode_cand, model_cand, exc or repr(exc))
            if isinstance(exc, asyncio.TimeoutError) or (time.monotonic() - call_t0) >= 15.0:
                slow_failures += 1
                if slow_failures >= 2:
                    break
            continue

    raise RuntimeError(f"LLM Remotion director unavailable ({last_err})")


_LLM_PLAN_CACHE: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()


async def direct_remotion_plan(
    brief: str,
    *,
    music: dict[str, Any] | None = None,
    assets: list[dict[str, Any] | str] | None = None,
    aspect: str | None = None,
    width: int | None = None,
    height: int | None = None,
    duration_seconds: float | None = None,
    fps: int = 30,
    grade: str | None = None,
    transition_out: str | None = None,
    letterbox: bool = False,
    use_llm_director: bool = True,
    seed: str | None = None,
    reference_style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Async entrypoint: runs LLM creative direction with medium/high reasoning & variation seed."""
    resolved_aspect = _extract_aspect(brief, aspect or ((reference_style or {}).get("aspect") if isinstance(reference_style, dict) else None))
    base_w, base_h = ASPECT_DIMENSIONS.get(resolved_aspect, (1080, 1920))
    w = int(width or base_w)
    h = int(height or base_h)
    eff_fps = max(12, min(60, int(fps)))
    music_dur = float(music.get("duration_seconds") or 0.0) if music else 0.0
    if duration_seconds is not None:
        dur = max(2.0, min(120.0, float(duration_seconds)))
    elif music_dur >= 2.0:
        dur = max(3.0, min(60.0, music_dur))
    else:
        dur = 12.0

    # Derive gentle defaults from reference_style only when caller did not specify explicit overrides
    eff_grade = grade
    eff_letterbox = letterbox
    if isinstance(reference_style, dict):
        if not eff_grade and str(reference_style.get("suggested_grade") or "") in {"tealOrange", "noir", "neon", "warmFilm", "none"}:
            eff_grade = str(reference_style["suggested_grade"])
        if not eff_letterbox and reference_style.get("letterbox"):
            eff_letterbox = True

    # Unique per-call variation seed guarantees identical prompts yield fresh plans
    # unless caller explicitly pins a seed + attachments for reproducible re-runs.
    variation_seed = seed or uuid.uuid4().hex[:8]
    assets_digest = hashlib.sha256(json.dumps(assets or [], sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]
    ref_digest = hashlib.sha256(json.dumps(reference_style or {}, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]
    cache_key = (
        str(brief or "").strip(),
        str((music or {}).get("asset_id") or (music or {}).get("bpm") or ""),
        assets_digest,
        ref_digest,
        resolved_aspect,
        w,
        h,
        round(dur, 2),
        eff_fps,
        eff_grade or "",
        transition_out or "",
        bool(eff_letterbox),
        variation_seed,
    )
    use_cache = seed is not None and not os.environ.get("PYTEST_CURRENT_TEST")
    if use_llm_director and use_cache and cache_key in _LLM_PLAN_CACHE:
        _LLM_PLAN_CACHE.move_to_end(cache_key)
        return copy.deepcopy(_LLM_PLAN_CACHE[cache_key])

    fallback_reason = "use_llm_director disabled by caller"
    if use_llm_director:
        try:
            plan, _ = await _direct_remotion_via_llm(
                brief,
                music=music,
                assets=assets,
                resolved_aspect=resolved_aspect,
                width=w,
                height=h,
                duration=dur,
                fps=eff_fps,
                grade=eff_grade,
                transition_out=transition_out,
                letterbox=eff_letterbox,
                variation_seed=variation_seed,
                reference_style=reference_style,
            )
            if use_cache:
                _LLM_PLAN_CACHE[cache_key] = copy.deepcopy(plan)
                while len(_LLM_PLAN_CACHE) > 24:
                    _LLM_PLAN_CACHE.popitem(last=False)
            return plan
        except Exception as exc:
            fallback_reason = str(exc)

    fallback = build_deterministic_remotion_plan(
        brief,
        music=music,
        assets=assets,
        aspect=resolved_aspect,
        width=width,
        height=height,
        duration_seconds=duration_seconds,
        fps=fps,
        grade=eff_grade,
        transition_out=transition_out,
        letterbox=eff_letterbox,
    )
    fallback["meta"]["direction_source"] = "fallback_plan"
    fallback["meta"]["fallback_plan"] = True
    fallback["meta"]["direction_label"] = "fallback plan"
    fallback["meta"]["fallback_reason"] = fallback_reason
    fallback["meta"]["variation_seed"] = variation_seed
    return fallback
