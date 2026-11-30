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
_EXPLICIT_SCENE_TAG_RE = re.compile(r"\bscene\s*\d+\s*[:\-]\s*([^\r\n;]+)", re.IGNORECASE)
_NUMBERED_CUE_RE = re.compile(r"(?:^|(?<=[\s.;\n]))\d+\)\s*([^;\n]+)")
_QUOTED_COPY_RE = re.compile(r"[“\"']([^“\"'\r\n]{1,64})[”\"']")
_NEGATIVE_CLAUSE_RE = re.compile(
    r"(?i)\b(?:avoid(?:\s+all)?|do\s+not\s+show|don't\s+show|never\s+show|never\s+use|without|exclude)\b[^.;\r\n]*"
)
_PREAMBLE_LINE_RE = re.compile(
    r"(?i)^(?:create|design|build|render|final\s+render|high[\-\s]*end|premium|visual\s+language|"
    r"treat\s+typography|typography\s+must|keep\s+all\s+text|maintain\s+portrait|fully\s+optimized|"
    r"use\s+only|vibrant\s+deep|deep\s+obsidian|high\s+contrast|no\s+empty|compose\s+\d+|end\s+on\s+a|"
    r"kinetic\s+typography\s+(?:music\s+)?video|music\s+video\s+edit|exactly\s+\d+\s*(?:s|sec|seconds?)|"
    r"aspect\s+ratio|9:16|16:9|1:1|beat[\-\s]*synced|audio\s+reactive)"
)
_DIRECTOR_VERBS_RE = re.compile(
    r"(?i)\b(?:zooms?|slams?|explodes?|spans?|fills?|resolves?|arrives?|enters?|fades?|reveals?|rotates?|"
    r"with|across|over|into|onto|using|centered|occupied|occupying|per[\-\s]?glyph|stagger|scale\s+punch|"
    r"stacked\s+lines?|glowing\s+rings?|scanlines?|signal\s+received\s+lockup|scene\s+\d+)\b"
)
_DUR_HINT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)\b", re.IGNORECASE)

_MOTIONS = ("scale_blur_in", "slice_in", "mask_rise", "flip_up", "wave_in", "blinds")
_TRANSITIONS = ("cut", "whip", "diagonal", "wipe", "crossfade", "iris")
_CAMERAS = ("dolly", "crash_zoom", "pan_left", "pan_right", "orbit")
_ATMOSPHERES = ("grid", "stars", "bokeh", "rain", "embers")
_PARTICLES = ("sparks", "dust", "sakura", "confetti", "snow")


def _extract_aspect(brief: str, explicit: str | None) -> Literal["9:16", "16:9", "1:1"]:
    if explicit in ASPECT_DIMENSIONS:
        return explicit  # type: ignore[return-value]
    low = (brief or "").lower()
    if any(k in low for k in ("16:9", "landscape", "youtube", "widescreen", "desktop")):
        return "16:9"
    if any(k in low for k in ("1:1", "square", "instagram post")):
        return "1:1"
    return "9:16"


def _strip_negative_directives(brief: str) -> str:
    return _NEGATIVE_CLAUSE_RE.sub(" ", brief or "")


def _clean_cue_phrase(raw: str) -> str:
    text = re.sub(r"^\s*\d+[).:\-]\s*", "", (raw or "").strip())
    quoted = [q.strip() for q in _QUOTED_COPY_RE.findall(text) if len(q.strip()) >= 2]
    if quoted:
        non_ratio = [q for q in quoted if not re.fullmatch(r"\d+:\d+|\d+s", q, re.IGNORECASE)]
        if non_ratio:
            return non_ratio[0][:48]
    # If the cue mixes display copy + choreography notes, keep ONLY the display copy prefix
    words = text.split()
    kept: list[str] = []
    for tok in words:
        stripped = tok.strip(",.:;!?")
        if not stripped:
            continue
        if _DIRECTOR_VERBS_RE.fullmatch(stripped) and kept:
            break
        if _DIRECTOR_VERBS_RE.fullmatch(stripped) and not kept:
            return ""
        if any(c.islower() for c in stripped) and kept and all(not any(ch.islower() for ch in k) for k in kept):
            break
        kept.append(tok.strip(",.;"))
    candidate = " ".join(kept).strip(" .:-")
    if candidate and not _PREAMBLE_LINE_RE.match(candidate) and not _DIRECTOR_VERBS_RE.search(candidate):
        return candidate[:48]
    return ""


def _extract_beats_and_lockup(brief: str) -> tuple[list[str], str | None]:
    """Extract clean on-screen copy beats (never director instructions) plus optional end lockup."""
    sanitized = _strip_negative_directives(brief)

    # 1) Explicit "Scene 1: COPY; Scene 2: COPY" contract (used by structured callers/tests)
    explicit_scenes = [m.strip(" .:-") for m in _EXPLICIT_SCENE_TAG_RE.findall(sanitized) if m.strip(" .:-")]
    if len(explicit_scenes) >= 2 and all(len(s) <= 56 and not _PREAMBLE_LINE_RE.match(s) for s in explicit_scenes):
        return [s[:56] for s in explicit_scenes[:6]], None

    # 2) Explicit numbered choreography beats ("1) STAY CLOSE ...; 2) I'M HERE ...")
    numbered_raw = _NUMBERED_CUE_RE.findall(sanitized)
    if len(numbered_raw) >= 2:
        beats: list[str] = []
        lockup: str | None = None
        for idx, cue in enumerate(numbered_raw[:6]):
            quoted_in_cue = [q.strip() for q in _QUOTED_COPY_RE.findall(cue) if len(q.strip()) >= 2]
            main = _clean_cue_phrase(cue)
            if idx == len(numbered_raw[:6]) - 1 and quoted_in_cue and main and quoted_in_cue[-1].lower() != main.lower():
                if any(w in cue.lower() for w in ("tiny", "lockup", "whisper", "sub")):
                    lockup = quoted_in_cue[-1][:36]
            if main and (not beats or main.upper() != beats[-1].upper()):
                beats.append(main)
        if beats:
            return beats[:6], lockup

    # 3) Explicit quoted on-screen copy inside director prose ("STAY CLOSE", "I'M HERE", ...)
    quoted_all = []
    for q in _QUOTED_COPY_RE.findall(sanitized):
        cand = q.strip()
        if not cand or len(cand) < 2:
            continue
        if re.fullmatch(r"\d+:\d+|\d+(?:\.\d+)?s|final_render|preview", cand, re.IGNORECASE):
            continue
        if cand.upper() not in {x.upper() for x in quoted_all}:
            quoted_all.append(cand[:48])
    if len(quoted_all) >= 2:
        lockup = None
        if len(quoted_all) >= 3 and len(quoted_all[-1]) <= 24 and any(
            k in sanitized.lower() for k in ("tiny", "lockup", "subtitle", "small line")
        ):
            lockup = quoted_all.pop()
        return quoted_all[:6], lockup

    # 4) Fallback semicolon/newline short slogans (filter out directorial prose)
    raw_chunks = [c.strip(" .:-") for c in _SCENE_SPLIT_RE.split(sanitized) if c.strip(" .:-")]
    clean_chunks = [_clean_cue_phrase(c) for c in raw_chunks]
    clean_chunks = [c for c in clean_chunks if c and not _PREAMBLE_LINE_RE.match(c)]
    if len(clean_chunks) >= 2:
        return [c[:48] for c in clean_chunks[:6]], None

    cleaned = " ".join(sanitized.strip().split())
    if not cleaned or _PREAMBLE_LINE_RE.match(cleaned):
        return ["SIGNAL ACTIVE", "STAY CLOSE", "I'M HERE", "HINAA"], "SIGNAL RECEIVED"
    words = [w for w in cleaned.split() if len(w) > 0]
    if len(words) <= 6:
        return [cleaned[:42], "BUILT FOR MOTION", "PRECISION EDIT"], None
    step = max(2, min(4, len(words) // 3))
    chunks = [" ".join(words[i : i + step]) for i in range(0, min(len(words), step * 4), step)]
    return [c[:42] for c in chunks if c][:4], None


def _extract_beats_text(brief: str) -> list[str]:
    return _extract_beats_and_lockup(brief)[0]


def _pick_mood_atmosphere(brief: str) -> str:
    low = (brief or "").lower()
    if any(k in low for k in ("grid", "synth", "tech", "matrix", "terminal", "code")):
        return "grid"
    if any(k in low for k in ("rain", "storm", "cyber", "blade", "katana", "noir")):
        return "rain"
    if any(k in low for k in ("fire", "ember", "flame", "action", "anime")):
        return "embers"
    if any(k in low for k in ("space", "star", "cosmos", "night")):
        return "stars"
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
    beat_grid: Any | None = None,
) -> tuple[MotionComposition, dict[str, Any]]:
    """Deterministically turn a natural-language brief into a validated v2 MotionComposition."""
    aspect_key = _extract_aspect(brief, aspect)
    width, height = ASPECT_DIMENSIONS[aspect_key]
    pal = resolve_palette(palette or brief)
    accent_hex = accent_color if (accent_color and re.match(r"^#[0-9a-fA-F]{6}$", accent_color)) else pal.accent
    bright_text = "#f8fafc" if pal.bg.lower().startswith("#0") or pal.bg.lower().startswith("#1") else pal.text
    low_brief = (brief or "").lower()

    inferred_dur = duration_seconds
    if inferred_dur is None:
        m = _DUR_HINT_RE.search(brief or "")
        if m:
            try:
                inferred_dur = float(m.group(1))
            except ValueError:
                inferred_dur = None
    total_dur = max(2.4, min(MAX_V2_DURATION_SECONDS, float(inferred_dur or 6.0)))

    headlines, end_lockup = _extract_beats_and_lockup(brief)
    n_scenes = len(headlines)
    base_mood = _pick_mood_atmosphere(brief)

    want_rings = any(k in low_brief for k in ("ring", "rings", "orbit", "bloom", "kinetic", "hud"))
    want_scanlines = any(k in low_brief for k in ("scanline", "crt", "cyber", "glitch", "futuristic"))
    want_chroma = any(k in low_brief for k in ("chromatic", "aberration", "glitch", "flash", "music-video", "viral"))
    want_grain = any(k in low_brief for k in ("grain", "film", "tactile", "cinematic"))
    want_hud = any(k in low_brief for k in ("hud", "bracket", "corner", "viewfinder", "lockup"))
    aspect_ratio = width / float(height)

    # Align scene cut boundaries cleanly to measured BeatGrid / downbeats if compatible
    durations: list[float] = []
    cut_mode = "even_fallback"
    fallback_reason: str | None = None
    if beat_grid is not None and getattr(beat_grid, "scene_durations", None) and len(beat_grid.scene_durations) == n_scenes:
        cand_durs = [round(float(d), 4) for d in beat_grid.scene_durations]
        if all(d >= 0.4 for d in cand_durs):
            durations = cand_durs
            cut_mode = str(getattr(beat_grid, "cut_mode", "beat_locked"))
            fallback_reason = getattr(beat_grid, "fallback_reason", None)
    elif downbeats and len(downbeats) >= n_scenes:
        cuts = [0.0] + [t for t in downbeats[1:n_scenes] if 0.4 < t < total_dur - 0.4]
        if len(cuts) == n_scenes:
            cuts.append(total_dur)
            cand_durs = [round(cuts[i + 1] - cuts[i], 3) for i in range(n_scenes)]
            if all(d >= 0.4 for d in cand_durs):
                durations = cand_durs
                cut_mode = "beat_locked"
    if not durations:
        per = round(total_dur / n_scenes, 3)
        durations = [per] * n_scenes
        durations[-1] = round(max(0.4, total_dur - sum(durations[:-1])), 3)
        if beat_grid is not None and getattr(beat_grid, "fallback_reason", None):
            fallback_reason = str(beat_grid.fallback_reason)
        elif downbeats is not None and not downbeats:
            fallback_reason = "no_downbeats_available; fell back to even intervals"

    computed_cuts: list[float] = []
    running_cut = 0.0
    for sd_val in durations[:-1]:
        running_cut = round(running_cut + sd_val, 4)
        computed_cuts.append(running_cut)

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
        word_count = len(heading.split())
        hero_size = (0.145 if word_count <= 2 else 0.118) if width <= height else (0.095 if word_count <= 2 else 0.078)

        layers: list[dict[str, Any]] = [
            {
                "kind": "particles",
                "particle_count": 26,
                "particle_preset": particle_preset,
                "color": accent_hex,
                "opacity": 0.65,
                "depth": 0.35,
            },
        ]
        if want_rings:
            outer_w = 0.68 if idx % 2 == 0 else 0.56
            inner_w = outer_w * 0.68
            layers.append(
                {
                    "kind": "ring",
                    "x": 0.5,
                    "y": 0.48,
                    "size": round(outer_w, 4),
                    "height": round(min(1.6, outer_w * aspect_ratio), 4),
                    "stroke": accent_hex,
                    "opacity": 0.42,
                    "depth": 0.2,
                    "entrance": min(0.45, sd * 0.4),
                    "keyframes": [
                        {"time": 0.0, "scale": 0.72, "rotation": -12.0, "opacity": 0.25, "ease": "expo"},
                        {"time": round(sd * 0.6, 3), "scale": 1.04, "rotation": 18.0, "opacity": 0.55, "ease": "sineInOut"},
                    ],
                }
            )
            layers.append(
                {
                    "kind": "ring",
                    "x": 0.5,
                    "y": 0.48,
                    "size": round(inner_w, 4),
                    "height": round(min(1.6, inner_w * aspect_ratio), 4),
                    "stroke": bright_text,
                    "opacity": 0.24,
                    "depth": 0.1,
                    "entrance": min(0.55, sd * 0.45),
                }
            )
        if want_hud:
            for hx, hy in ((0.18, 0.16), (0.82, 0.16), (0.18, 0.80), (0.82, 0.80)):
                layers.append(
                    {
                        "kind": "line",
                        "x": hx,
                        "y": hy,
                        "size": 0.10,
                        "stroke": accent_hex,
                        "opacity": 0.52,
                        "entrance": min(0.35, sd * 0.3),
                    }
                )
        layers.extend(
            [
                {
                    "kind": "line",
                    "x": 0.5,
                    "y": 0.66,
                    "size": 0.36,
                    "stroke": accent_hex,
                    "opacity": 0.85,
                    "entrance": min(0.45, sd * 0.35),
                },
                {
                    "kind": "text",
                    "text": heading.upper(),
                    "x": 0.5,
                    "y": 0.48,
                    "size": hero_size,
                    "max_width": 0.82,
                    "color": bright_text,
                    "stroke": accent_hex,
                    "motion": motion,
                    "entrance": min(0.55, sd * 0.42),
                    "per_glyph": {
                        "mode": "elastic" if idx % 2 == 0 else "stagger",
                        "by": "word" if word_count > 2 or len(heading) > 14 else "char",
                        "stagger_s": 0.045,
                    },
                    "text_effect": {
                        "outline_color": pal.bg,
                        "outline_width": 3.0,
                        "shadow_color": accent_hex,
                        "shadow_blur": 6.0,
                        "gradient": [bright_text, pal.text if pal.text.lower() != bright_text.lower() else accent_hex],
                    },
                    "keyframes": [
                        {"time": 0.0, "scale": 0.90, "opacity": 0.92, "ease": "backOut"},
                        {"time": round(sd * 0.45, 3), "scale": 1.03, "opacity": 1.0, "ease": "sineInOut"},
                    ],
                },
            ]
        )

        # Only add subtle bottom lockup on final resolution or actual BPM reading — never fake "VIOLET // SCENE 01"
        sub_text = None
        if idx == n_scenes - 1 and end_lockup:
            sub_text = end_lockup.upper()
        elif bpm and bpm > 0 and idx == 0:
            sub_text = f"{int(round(bpm))} BPM SYNC"
        if sub_text:
            layers.append(
                {
                    "kind": "text",
                    "text": sub_text,
                    "x": 0.5,
                    "y": 0.72,
                    "size": 0.028 if width <= height else 0.022,
                    "max_width": 0.72,
                    "font": "mono",
                    "weight": 600,
                    "tracking": 0.16,
                    "color": accent_hex,
                    "motion": "tracking",
                    "start": min(0.15, sd * 0.2),
                    "entrance": min(0.45, sd * 0.38),
                }
            )

        scene_obj: dict[str, Any] = {
            "duration": sd,
            "background": pal.bg,
            "accent": accent_hex,
            "transition": trans,
            "transition_duration": round(min(0.24, sd * 0.25), 3),
            "camera": cam,
            "camera_amount": 0.11,
            "camera_parallax": 0.20,
            "atmosphere": atmo,
            "vignette": 0.24,
            "chromatic_aberration": 4.5 if want_chroma else 0.0,
            "letterbox": 0.05 if aspect_key == "16:9" else 0.0,
            "layers": layers,
        }
        if want_scanlines:
            scene_obj["scanlines"] = {"opacity": 0.14, "spacing_px": 4}
        if want_grain:
            scene_obj["grain"] = {"amount": 0.09, "size": 1.5, "colored": False}
        scenes_payload.append(scene_obj)

    comp = MotionComposition.model_validate(
        {
            "version": 2,
            "fps": fps,
            "scenes": scenes_payload,
            "accents": safe_accents,
            "beat_cuts": computed_cuts,
        }
    )
    meta = {
        "aspect": aspect_key,
        "width": width,
        "height": height,
        "fps": fps,
        "palette": pal.name,
        "atmosphere_seed": base_mood,
        "cut_mode": cut_mode,
        "fallback_reason": fallback_reason,
        "beat_cuts": computed_cuts,
        "warnings": comp.safe_zone_warnings(width, height),
    }
    return comp, meta
