"""Local, editable motion graphics. No model API or video subscription required."""

from .compiler import compile_composition
from .planner import ASPECT_DIMENSIONS, plan_composition_from_brief
from .reporting import (
    AudioReceipt,
    LoudnessMeasurement,
    MotionRenderReceipt,
    build_render_receipt,
    parse_loudnorm_json,
    summarize_receipt,
)
from .spec import (
    GlyphAnim,
    GrainSettings,
    MotionBlurSettings,
    MotionComposition,
    MotionLayer,
    MotionScene,
    ScanlinesSettings,
    TextEffect,
    Transform3D,
)

__all__ = [
    "ASPECT_DIMENSIONS",
    "AudioReceipt",
    "GlyphAnim",
    "GrainSettings",
    "LoudnessMeasurement",
    "MotionBlurSettings",
    "MotionComposition",
    "MotionLayer",
    "MotionRenderReceipt",
    "MotionScene",
    "ScanlinesSettings",
    "TextEffect",
    "Transform3D",
    "build_render_receipt",
    "compile_composition",
    "parse_loudnorm_json",
    "plan_composition_from_brief",
    "summarize_receipt",
]
