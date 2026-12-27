"""
Self-Critique & Reflection Loop for HINAA.

Evaluates generated assistant turn plans and text:
- Checks persona alignment (Hinaa's signature warmth, loyalty, responsiveness, no robotic hedges).
- Verifies goal fulfillment and completeness.
- Detects hallucinations, fabricated links, or unsupported claims.
- Performs autonomous refinement passes when quality falls below threshold.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Sequence


@dataclass
class CritiqueResult:
    passed: bool
    score: float  # 0.0 to 1.0
    persona_score: float
    grounding_score: float
    helpfulness_score: float
    feedback: list[str] = field(default_factory=list)
    repaired_text: str | None = None


# Patterns that break Hinaa's companion persona
ROBOTIC_HEDGES = [
    re.compile(r"\bas an ai\b", re.I),
    re.compile(r"\bas a language model\b", re.I),
    re.compile(r"\bi don't have feelings\b", re.I),
    re.compile(r"\bi cannot experience emotions\b", re.I),
    re.compile(r"\bmy programming prevents me\b", re.I),
]

# Patterns where the assistant refuses inappropriately
UNNECESSARY_REFUSALS = [
    re.compile(r"\bi cannot help with that\b", re.I),
    re.compile(r"\bi am unable to assist\b", re.I),
]


class SelfCritiqueEngine:
    """Fast, deterministic self-critique and reflection engine."""

    def __init__(self, pass_threshold: float = 0.75) -> None:
        self.pass_threshold = pass_threshold

    def evaluate(
        self,
        user_prompt: str,
        response_text: str,
        context_facts: Sequence[str] | None = None,
    ) -> CritiqueResult:
        feedback: list[str] = []
        text = response_text.strip()

        # 1. Persona Alignment Check
        persona_penalties = 0.0
        for pattern in ROBOTIC_HEDGES:
            if pattern.search(text):
                persona_penalties += 0.35
                feedback.append("Avoid robotic disclaimer / hedge; speak naturally as Hinaa.")

        has_concrete_prerequisite = bool(
            re.search(
                r"\b(missing|not configured|api key|no key|not installed|unavailable|unsupported|quota|billing|permission denied)\b",
                text,
                re.I,
            )
        )
        has_alternative = bool(
            re.search(r"\b(alternative|instead|workaround|you can use|try using|fallback)\b", text, re.I)
        )
        honest_limitation_explained = has_concrete_prerequisite and has_alternative
        if not honest_limitation_explained:
            for pattern in UNNECESSARY_REFUSALS:
                if pattern.search(text):
                    persona_penalties += 0.25
                    feedback.append("Softened refusal: provide helpful alternative instead of flat rejection.")

        persona_score = max(0.0, 1.0 - persona_penalties)

        # 2. Helpfulness & Completeness Check
        helpfulness_score = 1.0
        if len(text) < 10 and len(user_prompt) > 20:
            helpfulness_score -= 0.4
            feedback.append("Response is excessively brief for the query.")

        # If user asks for code and no backticks are present
        if any(w in user_prompt.lower() for w in ["code", "script", "function", "implement"]):
            if "```" not in text and len(text.splitlines()) < 3:
                helpfulness_score -= 0.3
                feedback.append("Query asked for code or implementation but no code blocks found.")

        # 3. Grounding / Hallucination Check
        grounding_score = 1.0
        facts_blob = "\n".join(str(f) for f in (context_facts or [])).lower()
        # Catch fabricated render/audio/test receipts when context_facts was explicitly supplied
        if context_facts is not None:
            lufs_claims = re.findall(r"(-?\d+(?:\.\d+)?)\s*lufs\b", text, flags=re.I)
            for claim in lufs_claims:
                if claim.lower() not in facts_blob and f"{claim} lufs" not in facts_blob:
                    grounding_score -= 0.45
                    feedback.append("Unverified LUFS telemetry cited without matching render receipt.")
            asset_urls = re.findall(r"/v1/creative/assets/[A-Za-z0-9_-]+", text)
            for url in asset_urls:
                if url.lower() not in facts_blob:
                    grounding_score -= 0.45
                    feedback.append(f"Unverified creative asset link {url} not found in observations.")
            if re.search(r"\b(?:aac\s+\d+ch|h264\s+mp4)\b", text, flags=re.I) and "aac" not in facts_blob and "h264" not in facts_blob:
                grounding_score -= 0.35
                feedback.append("Unverified codec metadata cited without matching receipt.")
            if re.search(r"\b(?:exit(?:ed)?(?:\s+with)?\s+code\s*0|exit\s*0)\b", text, flags=re.I):
                has_exit_zero = bool(
                    re.search(
                        r"\b(?:exit(?:ed)?(?:\s+with)?\s+code\s*[:=]?\s*0|exit\s*[:=]?\s*0|returncode\s*[:=]\s*0)\b",
                        facts_blob,
                        flags=re.I,
                    )
                )
                has_nonzero_exit = bool(
                    re.search(
                        r"\b(?:exit(?:ed)?(?:\s+with)?\s+code\s*[:=]?\s*[1-9]\d*|exit\s*[:=]?\s*[1-9]\d*|returncode\s*[:=]\s*[1-9]\d*)\b",
                        facts_blob,
                        flags=re.I,
                    )
                )
                if not has_exit_zero or has_nonzero_exit:
                    grounding_score -= 0.40
                    feedback.append("Unverified exit-code claim cited without matching zero exit receipt.")
            if re.search(r"\baudio_md5_match\b|\bmd5\s+match(?:ed)?\b", text, flags=re.I):
                if "audio_md5_match" not in facts_blob and "md5" not in facts_blob:
                    grounding_score -= 0.40
                    feedback.append("Unverified audio MD5 match claim cited without matching receipt.")
            claimed_passed_counts = re.findall(r"\b(\d+)\s+passed\b", text, flags=re.I)
            if claimed_passed_counts:
                for count in claimed_passed_counts:
                    if not re.search(rf"\b{re.escape(count)}\s+passed\b", facts_blob):
                        grounding_score -= 0.40
                        feedback.append(f"Unverified test-pass count ({count} passed) not found in test output.")
            if re.search(r"\ball\s+tests\s+passed\b", text, flags=re.I):
                has_passed_receipt = bool(re.search(r"\b[1-9]\d*\s+passed\b", facts_blob))
                has_failed_receipt = bool(re.search(r"\b[1-9]\d*\s+(?:failed|error|errors)\b", facts_blob))
                if not has_passed_receipt or has_failed_receipt:
                    grounding_score -= 0.40
                    feedback.append("Unverified 'all tests passed' claim contradicts or lacks passing test output.")
            sha_claims = re.findall(r"\bsha256[:\s=]+([0-9a-f]{12,64})\b", text, flags=re.I)
            for digest in sha_claims:
                if digest.lower() not in facts_blob:
                    grounding_score -= 0.40
                    feedback.append(f"Unverified SHA-256 digest {digest[:12]}... not found in observations.")
        grounding_score = max(0.0, grounding_score)

        # Overall composite score (grounding prioritized for Claude-level reliability)
        overall_score = (
            persona_score * 0.25 +
            helpfulness_score * 0.35 +
            grounding_score * 0.40
        )
        passed = overall_score >= self.pass_threshold and grounding_score >= 0.65

        repaired: str | None = None
        if not passed and persona_penalties > 0:
            repaired = self._repair_persona(text)

        return CritiqueResult(
            passed=passed,
            score=round(overall_score, 2),
            persona_score=round(persona_score, 2),
            grounding_score=round(grounding_score, 2),
            helpfulness_score=round(helpfulness_score, 2),
            feedback=feedback,
            repaired_text=repaired,
        )

    def _repair_persona(self, text: str) -> str:
        """Strip robotic disclaimers and replace with natural companion voice."""
        out = text
        for pattern in ROBOTIC_HEDGES:
            out = pattern.sub("I'm right here with you and", out)
        # Clean up any duplicate spaces
        return re.sub(r"\s+", " ", out).strip()


default_self_critique = SelfCritiqueEngine()
