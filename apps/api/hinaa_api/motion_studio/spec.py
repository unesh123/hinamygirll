"""Bounded scene graph understood by HINA's chat renderer and offline preview."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_V1_DURATION_SECONDS = 30.0
MAX_V2_DURATION_SECONDS = 90.0


class MotionModel(BaseModel):
    """Base strict schema rejecting unknown keys and non-finite floats."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class GlyphAnim(MotionModel):
    """Per-glyph or per-word kinetic typography stagger settings."""

    mode: Literal["none", "stagger", "wave", "glitch", "elastic"] = "none"
    stagger_s: float = Field(0.035, ge=0.0, le=0.5)
    by: Literal["char", "word"] = "char"
    random_order: bool = False


class Transform3D(MotionModel):
    """Pseudo-3D perspective transform parameters for v2 layers."""

    rx: float = Field(0.0, ge=-180.0, le=180.0)
    ry: float = Field(0.0, ge=-180.0, le=180.0)
    rz: float = Field(0.0, ge=-720.0, le=720.0)
    perspective: float = Field(900.0, ge=120.0, le=5000.0)
    z: float = Field(0.0, ge=-2000.0, le=2000.0)


class TextEffect(MotionModel):
    """Typography outline, drop-shadow, and multi-stop gradient fill."""

    outline_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    outline_width: float = Field(0.0, ge=0.0, le=24.0)
    shadow_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    shadow_blur: float = Field(0.0, ge=0.0, le=64.0)
    gradient: list[str] | None = Field(None, max_length=6)

    @model_validator(mode="after")
    def validate_gradient_stops(self) -> "TextEffect":
        if self.gradient is not None:
            if len(self.gradient) < 2:
                raise ValueError("text_effect gradient requires at least 2 hex stops")
            for stop in self.gradient:
                if not _HEX_COLOR_RE.match(stop):
                    raise ValueError(f"invalid hex color in gradient: {stop!r}")
        return self


class GrainSettings(MotionModel):
    """Film grain pass parameters."""

    amount: float = Field(0.0, ge=0.0, le=0.35)
    size: float = Field(1.5, ge=1.0, le=6.0)
    colored: bool = False


class ScanlinesSettings(MotionModel):
    """CRT / broadcast scanlines overlay settings."""

    opacity: float = Field(0.0, ge=0.0, le=0.45)
    spacing_px: int = Field(4, ge=2, le=16)


class MotionBlurSettings(MotionModel):
    """Shutter-angle temporal blend settings."""

    enabled: bool = False
    shutter_angle: float = Field(180.0, ge=10.0, le=360.0)
    samples: int = Field(4, ge=2, le=12)


class Keyframe(MotionModel):
    """Normalized keyframe state at a relative layer timestamp."""

    time: float = Field(ge=0, le=MAX_V2_DURATION_SECONDS)
    x: float = Field(0, ge=-2, le=2, description="Offset as a fraction of canvas width.")
    y: float = Field(0, ge=-2, le=2, description="Offset as a fraction of canvas height.")
    scale: float = Field(1, ge=0.05, le=8)
    rotation: float = Field(0, ge=-720, le=720)
    opacity: float = Field(1, ge=0, le=1)
    ease: Literal[
        "linear",
        "cubic",
        "expo",
        "spring",
        "sineInOut",
        "quintOut",
        "bounceOut",
        "circInOut",
        "expoInOut",
        "backOut",
    ] = "cubic"


class MotionLayer(MotionModel):
    """Single composited visual element inside a MotionScene."""

    kind: Literal[
        "text", "image", "video", "rect", "ring", "line", "poly", "particles"
    ] = "text"
    text: str = Field("", max_length=500)
    path: str | None = Field(None, max_length=500)
    start: float = Field(0, ge=0, le=MAX_V2_DURATION_SECONDS)
    end: float | None = Field(None, gt=0, le=MAX_V2_DURATION_SECONDS)
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.5, ge=0, le=1)
    size: float = Field(
        0.16, ge=0.006, le=2, description="Font size or shape width / canvas width."
    )
    height: float = Field(0.1, ge=0.001, le=2)
    max_width: float = Field(0.84, gt=0, le=1)
    color: str = Field("#f6f1e7", pattern=r"^#[0-9a-fA-F]{6}$")
    stroke: str = Field("#f6f1e7", pattern=r"^#[0-9a-fA-F]{6}$")
    outline: bool = False
    align: Literal["left", "center", "right"] = "center"
    font: Literal["sans", "serif", "mono"] = "sans"
    weight: Literal[400, 600, 700, 900] = 900
    tracking: float = Field(0, ge=-0.08, le=0.35, description="Letter spacing / font size.")
    motion: Literal[
        "none",
        "mask_rise",
        "word_reveal",
        "letter_stagger",
        "tracking",
        "perspective",
        "slash",
        "blur_rise",
        "typewriter",
        "scale_pop",
        "blinds",
        "flip_up",
        "scale_blur_in",
        "slice_in",
        "wave_in",
    ] = "mask_rise"
    entrance: float = Field(0.55, ge=0.05, le=4)
    stagger: float = Field(0.045, ge=0, le=0.5)
    unit_times: list[float] = Field(default_factory=list, max_length=400)
    depth: float = Field(0, ge=-2, le=2)
    opacity: float = Field(1, ge=0, le=1)
    blend: Literal["source-over", "screen", "multiply", "overlay"] = "source-over"
    motion_blur: bool = False
    fit: Literal["cover", "contain"] = "cover"
    media_start: float = Field(0, ge=0, le=86400)
    playback_rate: float = Field(1, ge=0.25, le=4)
    keyframes: list[Keyframe] = Field(default_factory=list, max_length=60)
    per_glyph: GlyphAnim | None = None
    transform_3d: Transform3D | None = None
    text_effect: TextEffect | None = None
    points: list[tuple[float, float]] | None = Field(None, max_length=64)
    particle_count: int = Field(24, ge=0, le=300)
    particle_preset: Literal["sparks", "snow", "confetti", "sakura", "dust"] | None = None

    @model_validator(mode="after")
    def valid_content(self):
        if self.kind == "text" and not self.text.strip():
            raise ValueError("text layers require nonblank text")
        if self.kind in ("image", "video") and not self.path:
            raise ValueError("image/video layers require a local path")
        if self.kind not in ("image", "video") and self.path:
            raise ValueError("only image/video layers accept a path")
        if self.kind == "poly" and (not self.points or len(self.points) < 3):
            raise ValueError("poly layers require at least 3 points")
        if self.kind != "poly" and self.points is not None:
            raise ValueError("only poly layers accept points")
        if self.end is not None and self.end <= self.start:
            raise ValueError("layer end must follow start")
        if self.unit_times != sorted(self.unit_times) or any(
            t < 0 or t > MAX_V2_DURATION_SECONDS for t in self.unit_times
        ):
            raise ValueError(
                f"unit_times must be ascending, finite seconds in 0..{int(MAX_V2_DURATION_SECONDS)}"
            )
        times = [k.time for k in self.keyframes]
        if times != sorted(set(times)):
            raise ValueError("keyframe times must be unique and ascending")
        return self


class MotionScene(MotionModel):
    """Self-contained timeline scene containing layers and post-FX hints."""

    duration: float = Field(ge=0.3, le=MAX_V2_DURATION_SECONDS)
    background: str = Field("#0c1019", pattern=r"^#[0-9a-fA-F]{6}$")
    accent: str = Field("#75d9ff", pattern=r"^#[0-9a-fA-F]{6}$")
    transition: Literal["cut", "crossfade", "wipe", "diagonal", "whip", "iris"] = "cut"
    transition_duration: float = Field(0.22, ge=0.05, le=1)
    camera: Literal["static", "dolly", "pan_left", "pan_right", "orbit", "crash_zoom"] = "static"
    camera_amount: float = Field(0.07, ge=0, le=0.4)
    atmosphere: Literal["none", "dust", "embers", "rain", "stars", "bokeh", "grid"] = "none"
    layers: list[MotionLayer] = Field(min_length=1, max_length=30)
    camera_parallax: float = Field(0.0, ge=0.0, le=0.5)
    vignette: float = Field(0.0, ge=0.0, le=0.8)
    chromatic_aberration: float = Field(0.0, ge=0.0, le=12.0)
    letterbox: float = Field(0.0, ge=0.0, le=0.2)
    grain: GrainSettings | None = None
    scanlines: ScanlinesSettings | None = None
    motion_blur: MotionBlurSettings | None = None

    @model_validator(mode="after")
    def check_timing(self):
        for layer in self.layers:
            if layer.start >= self.duration or (
                layer.end is not None and layer.end > self.duration
            ):
                raise ValueError("layer timing must fit inside its scene")
            span = (layer.end or self.duration) - layer.start
            if any(k.time > span for k in layer.keyframes) or any(
                t >= span for t in layer.unit_times
            ):
                raise ValueError("keyframes/unit_times must fit inside the visible layer interval")
        return self


class MotionComposition(MotionModel):
    """Versioned root specification for HINA local motion compositions."""

    version: Literal[1, 2] = 1
    fps: int = Field(30, ge=1, le=60)
    scenes: list[MotionScene] = Field(min_length=1, max_length=40)
    accents: list[float] = Field(default_factory=list, max_length=1500)
    beat_cuts: list[float] = Field(default_factory=list, max_length=200)
    alignment_mode: str | None = Field(None, max_length=64)
    safe_margin: float = Field(0.075, ge=0, le=0.25)

    @property
    def duration(self) -> float:
        return round(sum(s.duration for s in self.scenes), 6)

    def safe_zone_warnings(self, width: int = 1080, height: int = 1920) -> list[str]:
        """Return non-fatal warnings when text layers crowd portrait/broadcast edge bands."""
        warnings: list[str] = []
        portrait = height > width
        top_edge = max(self.safe_margin, 0.12 if portrait else 0.08)
        bottom_edge = min(1.0 - self.safe_margin, 0.84 if portrait else 0.90)
        horiz_inner = self.safe_margin + 0.035
        safe_interior = 1.0 - 2.0 * self.safe_margin
        for s_idx, scene in enumerate(self.scenes):
            for l_idx, layer in enumerate(scene.layers):
                if layer.kind != "text":
                    continue
                if layer.y < top_edge or layer.y > bottom_edge:
                    warnings.append(
                        f"scene[{s_idx}].layers[{l_idx}] text y={layer.y:.3f} crowds vertical safe zone "
                        f"({top_edge:.2f}..{bottom_edge:.2f}) for {width}x{height}"
                    )
                if layer.x < horiz_inner or layer.x > 1.0 - horiz_inner:
                    warnings.append(
                        f"scene[{s_idx}].layers[{l_idx}] text x={layer.x:.3f} sits near horizontal safe_margin={self.safe_margin:.3f}"
                    )
                if layer.max_width > safe_interior:
                    warnings.append(
                        f"scene[{s_idx}].layers[{l_idx}] max_width={layer.max_width:.3f} exceeds safe interior {safe_interior:.3f}"
                    )
        return warnings

    @model_validator(mode="after")
    def check_duration(self):
        max_dur = MAX_V1_DURATION_SECONDS if self.version == 1 else MAX_V2_DURATION_SECONDS
        if self.version == 1 and len(self.scenes) > 20:
            raise ValueError("version 1 compositions support at most 20 scenes")
        if self.version == 1 and len(self.accents) > 500:
            raise ValueError("version 1 compositions support at most 500 accents")
        if self.duration > max_dur:
            raise ValueError(f"composition duration must be at most {int(max_dur)} seconds")
        if self.version == 1:
            for scene in self.scenes:
                if scene.duration > MAX_V1_DURATION_SECONDS:
                    raise ValueError("version 1 scene duration must be at most 30 seconds")
                for layer in scene.layers:
                    if layer.start > MAX_V1_DURATION_SECONDS or (
                        layer.end is not None and layer.end > MAX_V1_DURATION_SECONDS
                    ):
                        raise ValueError("version 1 layer timing must fit within 30 seconds")
                    if any(t > MAX_V1_DURATION_SECONDS for t in layer.unit_times) or any(
                        kf.time > MAX_V1_DURATION_SECONDS for kf in layer.keyframes
                    ):
                        raise ValueError("version 1 keyframes/unit_times must be within 30 seconds")
        if self.accents != sorted(set(self.accents)) or any(
            t < 0 or t >= self.duration for t in self.accents
        ):
            raise ValueError("accents must be unique ascending seconds inside the composition")
        for scene in self.scenes:
            for layer in scene.layers:
                if layer.kind == "text" and not (self.safe_margin < layer.x < 1 - self.safe_margin):
                    raise ValueError("text anchors must be inside the horizontal safe margins")
        return self
