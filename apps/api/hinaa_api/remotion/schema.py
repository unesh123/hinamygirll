"""Pydantic schemas mirroring `apps/remotion/src/schema.ts` with beat snapping & energy resampling."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ShotComponent = Literal[
    "KatanaSlice",
    "KineticWords",
    "AuraTitle",
    "SpeedLinesHit",
    "ImageKenBurns",
    "VideoLayer",
    "BlenderSequence",
    "MotionProcedural",
]
TransitionOutType = Literal["none", "flash", "lightLeak", "zoomThrough"]
GradeType = Literal["none", "tealOrange", "noir", "neon", "warmFilm"]
EventKind = Literal["slash", "impact", "whip", "text_slam", "riser", "glitch"]


class RemotionShot(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(..., min_length=1, max_length=64)
    start: float = Field(..., ge=0.0, le=120.0)
    end: float = Field(..., gt=0.0, le=120.0)
    component: ShotComponent
    props: dict[str, Any] = Field(default_factory=dict)
    shake: float | None = Field(default=None, ge=0.0, le=120.0)
    transitionOut: TransitionOutType = "none"

    @model_validator(mode="after")
    def _validate_range(self) -> "RemotionShot":
        if self.end <= self.start:
            self.end = round(self.start + 0.5, 3)
        return self


class RemotionSfxCue(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    t: float = Field(..., ge=0.0, le=120.0)
    file: str = Field(..., min_length=1, max_length=300)
    gain: float = Field(0.8, ge=0.0, le=2.0)


class RemotionEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    t: float = Field(..., ge=0.0, le=120.0)
    kind: EventKind


class RemotionVideoSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    fps: int = Field(30, ge=12, le=60)
    width: int = Field(1080, ge=128, le=3840)
    height: int = Field(1920, ge=128, le=3840)
    duration: float = Field(..., gt=0.4, le=120.0)
    music: str | None = None
    energy: list[float] = Field(default_factory=list)
    sfx: list[RemotionSfxCue] = Field(default_factory=list)
    grade: GradeType = "tealOrange"
    letterbox: bool = False
    shots: list[RemotionShot] = Field(..., min_length=1, max_length=24)

    @model_validator(mode="after")
    def _normalize_even_dims_and_bounds(self) -> "RemotionVideoSpec":
        self.width = max(128, self.width - (self.width % 2))
        self.height = max(128, self.height - (self.height % 2))
        for shot in self.shots:
            if shot.start >= self.duration:
                shot.start = round(max(0.0, self.duration - 0.5), 3)
            if shot.end > self.duration:
                shot.end = round(self.duration, 3)
            if shot.end <= shot.start:
                shot.end = round(min(self.duration, shot.start + 0.5), 3)
        return self


def resample_energy_to_fps(
    energy_curve: list[float] | None,
    duration_seconds: float,
    fps: int,
) -> list[float]:
    """Interpolate a compact 0..1 audio energy curve into exact per-frame array length."""
    total_frames = max(1, int(math.ceil(max(0.4, duration_seconds) * max(12, fps))))
    if not energy_curve:
        # Smooth pulsing baseline when no external energy curve is supplied
        return [
            round(0.38 + 0.28 * abs(math.sin((i / max(1, fps)) * math.pi * 1.5)), 3)
            for i in range(total_frames)
        ]
    src = [max(0.0, min(1.0, float(x))) for x in energy_curve]
    if len(src) == 1:
        return [round(src[0], 3)] * total_frames
    out: list[float] = []
    span = len(src) - 1
    for f in range(total_frames):
        pos = (f / max(1, total_frames - 1)) * span
        lo = int(math.floor(pos))
        hi = min(span, lo + 1)
        alpha = pos - lo
        val = src[lo] * (1.0 - alpha) + src[hi] * alpha
        out.append(round(val, 3))
    return out


def snap_time_to_grid(
    target_t: float,
    grid_times: list[float] | None,
    *,
    min_t: float = 0.0,
    max_t: float = 120.0,
    max_snap_delta: float = 0.35,
) -> float:
    if not grid_times:
        return round(max(min_t, min(max_t, target_t)), 3)
    eligible = [float(g) for g in grid_times if min_t <= float(g) <= max_t]
    if not eligible:
        return round(max(min_t, min(max_t, target_t)), 3)
    nearest = min(eligible, key=lambda g: abs(g - target_t))
    if abs(nearest - target_t) <= max_snap_delta:
        return round(nearest, 3)
    return round(max(min_t, min(max_t, target_t)), 3)


_ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1440, 1440),
}


def comp_to_remotion_spec_dict(
    comp: dict[str, Any],
    *,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
    duration_seconds: float | None = None,
) -> dict[str, Any]:
    """Translate a web-v2 `Comp` object into a Remotion schema v3 spec preserving keyframes and effects."""
    aspect = str(comp.get("aspect") or "9:16")
    default_w, default_h = _ASPECT_DIMENSIONS.get(aspect, (1080, 1920))
    eff_w = max(128, min(3840, int(width or comp.get("width") or default_w)))
    eff_h = max(128, min(3840, int(height or comp.get("height") or default_h)))
    eff_w -= eff_w % 2
    eff_h -= eff_h % 2
    eff_fps = max(12, min(60, int(fps or comp.get("fps") or 60)))
    eff_dur = max(0.5, min(120.0, float(duration_seconds or comp.get("duration") or 15.0)))
    clean_comp = {
        k: v
        for k, v in comp.items()
        if k not in {"width", "height", "musicAssetId", "music_asset_id"}
    }
    clean_comp["duration"] = eff_dur
    clean_comp["fps"] = eff_fps
    return {
        "fps": eff_fps,
        "width": eff_w,
        "height": eff_h,
        "duration": eff_dur,
        "grade": "none",
        "letterbox": False,
        "shots": [
            {
                "id": f"motion-{comp.get('preset') or 'comp'}",
                "start": 0.0,
                "end": eff_dur,
                "component": "MotionProcedural",
                "props": {"comp": clean_comp},
                "transitionOut": "none",
            }
        ],
    }
