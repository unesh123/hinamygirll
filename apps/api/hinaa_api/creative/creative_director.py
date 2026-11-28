"""Creative Director Multi-Pass Polish Pipeline for HINA OS (Step 11).

Provides automated directorial review, typographic quality gates, contrast audits,
pacing calculations, and multi-pass auto-polishing for kinetic reels and visual media.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from ..tools.kinetic_reel_tool import PRESET_CONFIGS, KineticReelParams

logger = logging.getLogger("hinaa.creative.director")

MAX_WORDS_PER_SECOND = 3.2


@dataclass
class CritiqueFinding:
    category: str  # "pacing", "contrast", "hook", "typography"
    severity: str  # "INFO", "WARNING", "CRITICAL"
    message: str
    remedy: str


@dataclass
class ReelCritique:
    score: float  # 0 to 100
    verdict: str  # "APPROVED" or "NEEDS_POLISH"
    findings: list[CritiqueFinding] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": round(self.score, 1),
            "verdict": self.verdict,
            "findings": [
                {
                    "category": f.category,
                    "severity": f.severity,
                    "message": f.message,
                    "remedy": f.remedy,
                }
                for f in self.findings
            ],
        }


class CreativeDirector:
    """Supervises visual quality, narrative pacing, and typography polish for media generation."""

    def __init__(self) -> None:
        pass

    def critique_reel(self, params: KineticReelParams) -> ReelCritique:
        """Audit a kinetic reel specification across 4 directorial quality gates."""
        findings: list[CritiqueFinding] = []
        score = 100.0

        # Gate 1: Preset validity
        preset_key = params.preset or "claude-keynote"
        if preset_key not in PRESET_CONFIGS:
            findings.append(
                CritiqueFinding(
                    category="preset",
                    severity="CRITICAL",
                    message=f"Preset '{preset_key}' is not in the verified preset catalog.",
                    remedy="Fallback to 'claude-keynote' or a verified preset.",
                )
            )
            score -= 30.0

        preset = PRESET_CONFIGS.get(preset_key, PRESET_CONFIGS["claude-keynote"])

        # Gate 2: Hook Pacing & Retention
        hook_text = (params.hook_highlight or preset["hook_highlight"]).strip()
        hook_word_count = len(hook_text.split())
        if hook_word_count > 6:
            findings.append(
                CritiqueFinding(
                    category="hook",
                    severity="WARNING",
                    message=f"Hook highlight is too wordy ({hook_word_count} words). First 3 seconds need instant punch.",
                    remedy="Condense hook highlight to 3-4 impactful words.",
                )
            )
            score -= 15.0

        # Gate 3: Duration & Scene Pacing
        duration = params.duration or 14
        scene_dur = duration / 4.0
        contrast_text = params.contrast_highlight or preset["contrast_highlight"]
        contrast_words = len(contrast_text.split())
        words_per_sec = contrast_words / scene_dur

        if words_per_sec > MAX_WORDS_PER_SECOND:
            findings.append(
                CritiqueFinding(
                    category="pacing",
                    severity="WARNING",
                    message=f"Scene 2 reading speed ({words_per_sec:.1f} w/s) exceeds cognitive limit ({MAX_WORDS_PER_SECOND} w/s).",
                    remedy="Increase duration or condense sentence structure.",
                )
            )
            score -= 15.0

        # Gate 4: Typography & Metric Boldness
        metric = (params.climax_metric or preset["climax_metric"]).strip()
        if len(metric) > 12:
            findings.append(
                CritiqueFinding(
                    category="typography",
                    severity="INFO",
                    message=f"Climax metric '{metric}' is long for a brutalist kinetic counter.",
                    remedy="Format as short numeric metric with suffix (e.g. '100K', '99.9%').",
                )
            )
            score -= 10.0

        verdict = "APPROVED" if score >= 80.0 and not any(f.severity == "CRITICAL" for f in findings) else "NEEDS_POLISH"
        return ReelCritique(score=max(0.0, score), verdict=verdict, findings=findings)

    def polish_reel(self, params: KineticReelParams) -> tuple[KineticReelParams, list[str]]:
        """Multi-pass automated polish: auto-corrects pacing, highlights, and presets."""
        changes_applied: list[str] = []
        polished = params.model_copy()

        # Pass 1: Preset correction
        if polished.preset not in PRESET_CONFIGS:
            polished.preset = "claude-keynote"
            changes_applied.append("Fixed unknown preset to 'claude-keynote'")

        # Pass 2: Hook condensation
        if polished.hook_highlight:
            words = polished.hook_highlight.split()
            if len(words) > 5:
                polished.hook_highlight = " ".join(words[:4]).upper() + "."
                changes_applied.append(f"Condensed hook highlight to '{polished.hook_highlight}'")

        # Pass 3: Pacing duration expansion
        if polished.duration < 10 and len((polished.topic or "").split()) > 6:
            old_dur = polished.duration
            polished.duration = 14
            changes_applied.append(f"Extended duration from {old_dur}s to 14s for clean scene pacing")

        # Pass 4: Metric punch formatting
        if polished.climax_metric:
            cleaned_m = polished.climax_metric.strip()
            if len(cleaned_m) > 10:
                polished.climax_metric = cleaned_m[:8].upper()
                changes_applied.append(f"Formatted climax metric to '{polished.climax_metric}'")

        return polished, changes_applied

    def generate_directed_storyboard(self, topic: str, preset_name: str = "claude-keynote") -> KineticReelParams:
        """Director pipeline to synthesize a viral 4-scene kinetic composition from a topic."""
        clean_topic = topic.strip()
        words = clean_topic.split()

        hook = " ".join(words[:3]).upper() if len(words) >= 3 else clean_topic.upper()
        if not hook.endswith((".", "!")):
            hook += "."

        return KineticReelParams(
            topic=clean_topic,
            preset=preset_name if preset_name in PRESET_CONFIGS else "claude-keynote",
            duration=14,
            hook_highlight=hook,
            contrast_highlight="CONVENTIONAL CODE.",
            climax_metric="100X",
            climax_punch="AUTONOMOUS FLOW",
            outro_highlight="ENGINEERED FUTURE.",
        )


_director_instance: CreativeDirector | None = None


def get_creative_director() -> CreativeDirector:
    global _director_instance
    if _director_instance is None:
        _director_instance = CreativeDirector()
    return _director_instance
