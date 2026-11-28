"""Phase 19: Avatar Lip Sync, Emotion Classifier & Locomotion Engine for HINA.

Parses conversational turn sentiment into avatar facial expressions (happy, thoughtful,
excited, empathetic, focused), maps word boundaries to lip-sync visemes (mouthOpen, jawEnergy, A/I/U/E/O),
and provides kinematic locomotion and idle breathing presets for 2D Canvas and 3D VRM avatars.
"""
from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("hinaa.multimodal.avatar_locomotion")

# Emotion keyword lexicons for fast local classification
EMOTION_LEXICONS = {
    "happy": ["great", "awesome", "delighted", "love", "wonderful", "glad", "yay", "haha", "pleasure", "enjoy"],
    "thoughtful": ["perhaps", "consider", "analyzing", "hmm", "interesting", "complex", "evaluate", "reflect"],
    "excited": ["fantastic", "incredible", "breakthrough", "amazing", "eureka", "wow", "unbelievable"],
    "empathetic": ["sorry", "apologize", "understand", "care", "comfort", "reassure", "tough"],
    "focused": ["executing", "running", "building", "compiling", "patching", "verifying", "deploying"],
}

# Standard Viseme groups
VISEME_MAP = {
    "a": {"shape": "A", "jaw": 0.85, "width": 0.7},
    "e": {"shape": "E", "jaw": 0.55, "width": 0.9},
    "i": {"shape": "I", "jaw": 0.35, "width": 0.8},
    "o": {"shape": "O", "jaw": 0.75, "width": 0.4},
    "u": {"shape": "U", "jaw": 0.45, "width": 0.3},
}

LOCOMOTION_POSES = {
    "idle_breathing": {
        "description": "Subtle breathing cycle with 3.2s period and micro eye-blinks",
        "head_bob": {"frequency": 0.31, "amplitude": 0.02},
        "eye_blink_interval_s": 4.5,
        "spine_sway": 0.015,
    },
    "thinking_tilt": {
        "description": "Head tilted slightly upwards and right while reasoning or synthesizing",
        "head_rotation": {"x": 0.08, "y": -0.12, "z": 0.04},
        "brow_inner_up": 0.4,
    },
    "talking_expressive": {
        "description": "Active conversational posture with hand gestures and head accentuation",
        "head_bob": {"frequency": 1.2, "amplitude": 0.06},
        "gesture": "hand_accent",
    },
    "desktop_walking_patrol": {
        "description": "Desktop pet locomotion walking left-to-right across user screen",
        "speed_pps": 45,
        "stride_frequency": 2.0,
        "bob_amplitude": 4,
    },
}


@dataclass
class EmotionAnalysisResult:
    primary_emotion: str
    intensity: float  # 0.0 to 1.0
    blend_weights: dict[str, float]
    sentiment: str  # positive, neutral, negative

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VisemeCue:
    time_offset_ms: int
    duration_ms: int
    viseme: str
    jaw_energy: float
    mouth_open: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AvatarLocomotionEngine:
    """Manages avatar facial expression sentiment and kinematic locomotion synthesis."""

    def classify_emotion(self, text: str) -> EmotionAnalysisResult:
        """Classify emotional sentiment and facial blend-shapes from spoken response text."""
        lowered = text.lower()
        counts: dict[str, int] = {}
        for emo, keywords in EMOTION_LEXICONS.items():
            c = sum(1 for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", lowered))
            if c > 0:
                counts[emo] = c

        if not counts:
            return EmotionAnalysisResult(
                primary_emotion="neutral",
                intensity=0.5,
                blend_weights={"neutral": 1.0},
                sentiment="neutral",
            )

        primary = max(counts.items(), key=lambda kv: kv[1])[0]
        max_count = counts[primary]
        intensity = min(1.0, 0.4 + (max_count * 0.2))

        # Build blend weights
        total_hits = sum(counts.values())
        blend_weights = {k: round(v / total_hits, 2) for k, v in counts.items()}

        sentiment = "positive" if primary in ("happy", "excited") else ("neutral" if primary in ("thoughtful", "focused") else "caring")
        return EmotionAnalysisResult(
            primary_emotion=primary,
            intensity=intensity,
            blend_weights=blend_weights,
            sentiment=sentiment,
        )

    def generate_viseme_timeline(self, text: str, estimated_duration_s: float | None = None) -> list[VisemeCue]:
        """Generate time-indexed viseme sequence for procedural HTML5 canvas or 3D blend shapes."""
        words = re.findall(r"\b\w+\b", text)
        if not words:
            return []

        total_dur_ms = int((estimated_duration_s or (len(words) * 0.35)) * 1000)
        ms_per_word = max(120, total_dur_ms // len(words))

        cues: list[VisemeCue] = []
        current_time = 0

        for word in words:
            # Pick dominant vowel in word
            vowels = [c.lower() for c in word if c.lower() in VISEME_MAP]
            v = vowels[0] if vowels else "a"
            spec = VISEME_MAP[v]

            cue = VisemeCue(
                time_offset_ms=current_time,
                duration_ms=int(ms_per_word * 0.8),
                viseme=spec["shape"],
                jaw_energy=spec["jaw"],
                mouth_open=spec["jaw"],
            )
            cues.append(cue)
            current_time += ms_per_word

        return cues

    def get_locomotion_presets(self) -> dict[str, Any]:
        """Return available locomotion kinematic animations and idle poses."""
        return {
            "poses": LOCOMOTION_POSES,
            "total": len(LOCOMOTION_POSES),
        }


_global_avatar_engine: AvatarLocomotionEngine | None = None


def get_avatar_locomotion_engine() -> AvatarLocomotionEngine:
    global _global_avatar_engine
    if _global_avatar_engine is None:
        _global_avatar_engine = AvatarLocomotionEngine()
    return _global_avatar_engine
