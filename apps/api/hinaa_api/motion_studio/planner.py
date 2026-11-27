"""Single-pass deterministic creative brief -> validated MotionComposition v2 planner."""
from __future__ import annotations

import re
from typing import Any, Literal

from ..foundry.tokens import resolve_palette
from .spec import MAX_V2_DURATION_SECONDS, MotionComposition

ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
}

_SCENE_SPLIT_RE = re.compile(r"(?:\bscene\s*\d+\s*[:\-]|[\r\n;]+)", re.IGNORECASE)
_DUR_HINT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)\b", re.IGNORECASE)

_MOTIONS = ("mask_rise", "scale_blur_in", "slice_in", "wave_in", "flip_up", "blinds")
_TRANSITIONS = ("cut", "wipe", "diagonal", "whip", "crossfade", "iris")
_CAMERAS = ("dolly", "orbit", "pan_left", "pan_right", "crash_zoom")
_ATMOSPHERES = ("bokeh", "embers", "stars", "grid", "rain")
_PARTICLES = ("sparks", "sakura", "confetti", "dust", "snow")


def _extract_aspect(brief: str, explicit: str | None) -> Literal["9:16", "16:9", "1:1"]:
    if explicit in ASPECT_DIMENSIONS:
        return explicit  # type: ignore[return-value]
    low = (brief or "").lower()
    if any(k in low for k in ("16:9", "landscape", "youtube", "widescreen", "desktop")):
        return "16:9"
    if any(k in low for k in ("1:1", "square", "instagram post")):
        return "1:1"
    return "9:16"


def _extract_beats_text(brief: str) -> list[str]:
    raw_chunks = [c.strip(" .:-") for c in _SCENE_SPLIT_RE.split(brief or "") if c.strip(" .:-")]
    if len(raw_chunks) >= 2:
        return [c[:72] for c in raw_chunks[:6]]
    cleaned = " ".join((brief or "").strip().split())
    if not cleaned:
        return ["HINA STUDIO", "PRECISION MOTION", "RENDER READY"]
    words = cleaned.split()
    if len(words) <= 6:
        return [cleaned[:42], "BUILT FOR MOTION", "HINA V2"]
    step = max(2, len(words) // 3)
    chunks = [" ".join(words[i : i + step]) for i in range(0, min(len(words), step * 3), step)]
    return [c[:64] for c in chunks if c]


def _pick_mood_atmosphere(brief: str) -> str:
    low = (brief or "").lower()
    if any(k in low for k in ("rain", "storm", "cyber", "blade", "katana", "noir")):
        return "rain"
    if any(k in low for k in ("fire", "ember", "flame", "action", "anime")):
        return "embers"
    if any(k in low for k in ("space", "star", "cosmos", "night")):
        return "stars"
    if any(k in low for k in ("grid", "synth", "tech", "matrix", "terminal", "code")):
        return "grid"
    return "bokeh"


def plan_composition_from_brief(
    brief: str,
    *,
    aspect: str | None = None,
    palette: str | None = None,
    duration_seconds: float | None = None,
    fps: int = 30,
    accents: list[float] | None = None,
    bpm: float | None = None,
    downbeats: list[float] | None = None,
    accent_color: str | None = None,
) -> tuple[MotionComposition, dict[str, Any]]:
    """Deterministically turn a natural-language brief into a validated v2 MotionComposition."""
    aspect_key = _extract_aspect(brief, aspect)
    width, height = ASPECT_DIMENSIONS[aspect_key]
    pal = resolve_palette(palette or brief)
    accent_hex = accent_color if (accent_color and re.match(r"^#[0-9a-fA-F]{6}$", accent_color)) else pal.accent

    inferred_dur = duration_seconds
    if inferred_dur is None:
        m = _DUR_HINT_RE.search(brief or "")
        if m:
            try:
                inferred_dur = float(m.group(1))
            except ValueError:
                inferred_dur = None
    total_dur = max(2.4, min(MAX_V2_DURATION_SECONDS, float(inferred_dur or 6.0)))

    headlines = _extract_beats_text(brief)
    n_scenes = len(headlines)
    base_mood = _pick_mood_atmosphere(brief)

    # Align scene cut boundaries cleanly to measured downbeats if compatible
    durations: list[float] = []
    if downbeats and len(downbeats) >= n_scenes:
        cuts = [0.0] + [t for t in downbeats[1:n_scenes] if 0.4 < t < total_dur - 0.4]
        if len(cuts) == n_scenes:
            cuts.append(total_dur)
            cand_durs = [round(cuts[i + 1] - cuts[i], 3) for i in range(n_scenes)]
            if all(d >= 0.4 for d in cand_durs):
                durations = cand_durs
    if not durations:
        per = round(total_dur / n_scenes, 3)
        durations = [per] * n_scenes
        durations[-1] = round(max(0.4, total_dur - sum(durations[:-1])), 3)

    actual_total = round(sum(durations), 6)
    safe_accents = sorted(
        {
            round(float(t), 4)
            for t in (accents or [])
            if 0.0 <= float(t) < actual_total
        }
    )

    scenes_payload: list[dict[str, Any]] = []
    for idx, heading in enumerate(headlines):
        sd = durations[idx]
        motion = _MOTIONS[idx % len(_MOTIONS)]
        cam = _CAMERAS[idx % len(_CAMERAS)]
        trans = "cut" if idx == 0 else _TRANSITIONS[idx % len(_TRANSITIONS)]
        atmo = base_mood if idx == 0 else _ATMOSPHERES[(idx + 1) % len(_ATMOSPHERES)]
        particle_preset = _PARTICLES[idx % len(_PARTICLES)]
        sub_label = f"{pal.name.upper()} // SCENE {idx + 1:02d}"
        if bpm and bpm > 0:
            sub_label = f"{sub_label} · {int(round(bpm))} BPM"

        layers: list[dict[str, Any]] = [
            {
                "kind": "particles",
                "particle_count": 28,
                "particle_preset": particle_preset,
                "color": accent_hex,
                "opacity": 0.72,
                "depth": 0.4,
            },
            {
                "kind": "line",
                "x": 0.5,
                "y": 0.64,
                "size": 0.46,
                "stroke": accent_hex,
                "entrance": min(0.55, sd * 0.4),
            },
            {
                "kind": "text",
                "text": heading.upper(),
                "x": 0.5,
                "y": 0.48,
                "size": 0.115 if width <= height else 0.075,
                "max_width": 0.80,
                "color": pal.text,
                "stroke": accent_hex,
                "motion": motion,
                "entrance": min(0.65, sd * 0.45),
                "per_glyph": {
                    "mode": "elastic" if idx % 2 == 0 else "stagger",
                    "by": "word" if len(heading.split()) > 2 else "char",
                    "stagger_s": 0.04,
                },
                "text_effect": {
                    "outline_color": pal.bg,
                    "outline_width": 2.5,
                    "shadow_color": accent_hex,
                    "shadow_blur": 12.0,
                    "gradient": [pal.text, accent_hex],
                },
                "keyframes": [
                    {"time": 0.0, "scale": 0.92, "opacity": 0.9, "ease": "backOut"},
                    {"time": round(sd * 0.45, 3), "scale": 1.02, "opacity": 1.0, "ease": "sineInOut"},
                ],
            },
            {
                "kind": "text",
                "text": sub_label,
                "x": 0.5,
                "y": 0.70,
                "size": 0.036 if width <= height else 0.024,
                "max_width": 0.75,
                "font": "mono",
                "weight": 600,
                "tracking": 0.12,
                "color": pal.muted,
                "motion": "tracking",
                "start": min(0.15, sd * 0.2),
                "entrance": min(0.5, sd * 0.4),
            },
        ]
        scenes_payload.append(
            {
                "duration": sd,
                "background": pal.bg,
                "accent": accent_hex,
                "transition": trans,
                "transition_duration": round(min(0.26, sd * 0.25), 3),
                "camera": cam,
                "camera_amount": 0.09,
                "camera_parallax": 0.18,
                "atmosphere": atmo,
                "vignette": 0.28,
                "letterbox": 0.05 if aspect_key == "16:9" else 0.0,
                "layers": layers,
            }
        )

    comp = MotionComposition.model_validate(
        {
            "version": 2,
            "fps": fps,
            "scenes": scenes_payload,
            "accents": safe_accents,
        }
    )
    meta = {
        "aspect": aspect_key,
        "width": width,
        "height": height,
        "fps": fps,
        "palette": pal.name,
        "atmosphere_seed": base_mood,
        "warnings": comp.safe_zone_warnings(width, height),
    }
    return comp, meta
