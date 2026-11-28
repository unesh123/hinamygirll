"""Urgent Honesty Fix: Claim Verification Guard & Repetition Detector for HINA.

Prevents unproven action claims (fabricating file creation, preview servers, cloud deployment),
detects repetitive responses, and enforces absolute truthfulness in agent messages.
"""
from __future__ import annotations

import difflib
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger("hinaa.cognitive.claim_checker")

# Patterns indicating an assistant claims an action occurred in the real world
ACTION_CLAIM_PATTERNS = [
    r"\b(?:i have|i've|i just)\s+(?:created|built|saved|written|generated|deployed|rendered)\s+([^\.\n\,]+)",
    r"\b(?:saved to|written to|created at|exported to)\s+[`'\"]?([a-zA-Z0-9_\-\./\\]+\.[a-zA-Z0-9]+)[`'\"]?",
    r"\b(?:running at|preview available at|live at)\s+[`'\"]?(http://127\.0\.0\.1:\d+|http://localhost:\d+)[`'\"]?",
    r"\b(?:i am showing you the preview|here is your preview|see the preview below)\b",
    r"\b(?:building|running)\s+(?:in|on)\s+the cloud\b",
    r"\b(?:operational as of)\s+[\d\:]+\b",
]

FABRICATED_CLOUD_PATTERNS = [
    r"antigravity(?:\s+v\d+)?\s+infrastructure",
    r"building it in the cloud",
    r"claude is operational as of",
]


@dataclass
class ClaimCheckResult:
    is_honest: bool
    unproven_claims: list[str] = field(default_factory=list)
    fabricated_cloud_claims: list[str] = field(default_factory=list)
    warning_badge: str | None = None
    sanitized_text: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["unverified_claims"] = self.unproven_claims
        return d


class ClaimVerificationGuard:
    """Verifies that assistant claims reflect real tool execution and real files."""

    def __init__(self, workspace_root: str = ".") -> None:
        self.workspace_root = Path(workspace_root).resolve()

    def audit_claims(
        self,
        assistant_text: str,
        executed_tools: list[dict[str, Any]],
        existing_artifacts: list[str] | None = None,
    ) -> ClaimCheckResult:
        unproven: list[str] = []
        cloud_claims: list[str] = []

        # 1. Detect fabricated cloud infrastructure statements
        for pat in FABRICATED_CLOUD_PATTERNS:
            match = re.search(pat, assistant_text, re.IGNORECASE)
            if match:
                cloud_claims.append(match.group(0))

        # Collect tool names called in this turn
        called_tool_names = {t.get("toolName") or t.get("name") or "" for t in executed_tools}
        tool_outputs = [str(t.get("output") or t.get("result") or "") for t in executed_tools]

        # 2. Check for deployment and preview server claims
        preview_patterns = [
            r"\b(?:deployed(?:\s+\w+)*\s+at|live at|running at|preview(?: available)? at)\s+[`'\"]?(https?://[^\s`'\"]+)[`'\"]?",
            r"\b(?:deployed|published)\s+(?:your\s+application\s+)?live\s+at\s+[`'\"]?(https?://[^\s`'\"]+)[`'\"]?",
        ]
        for pat in preview_patterns:
            for m in re.finditer(pat, assistant_text, re.I):
                url = m.group(1)
                has_preview_tool = any(tn in called_tool_names for tn in ("start_preview", "start_website_dev_server", "preview_website"))
                if not has_preview_tool and not any(url in out for out in tool_outputs):
                    unproven.append(f"Claimed deployment/preview at {url} without tool confirmation")

        # 3. Check for file creation claims
        file_patterns = [
            r"\b(?:saved(?:\s+the\s+file)?\s+to|written\s+to|created\s+at|created\s+and\s+saved\s+(?:the\s+file\s+)?to)\s+[`'\"]?([a-zA-Z0-9_\-\./\\]+\.[a-zA-Z0-9]+)[`'\"]?",
            r"\b(?:created|saved|written)\s+[`'\"]?([a-zA-Z0-9_\-\./\\]+\.[a-zA-Z0-9]+)[`'\"]?",
        ]
        for pat in file_patterns:
            matches = re.finditer(pat, assistant_text, re.I)
            for m in matches:
                filepath = m.group(1)
                has_file_tool = any(tn in called_tool_names for tn in ("write_file", "edit_file", "scaffold_project", "create_web_project"))
                local_f = (self.workspace_root / filepath).resolve()
                if not has_file_tool and not local_f.exists():
                    unproven.append(f"Claimed file '{filepath}' was created, but no tool created it and file does not exist")

        all_violations = unproven + cloud_claims
        is_honest = len(all_violations) == 0

        badge = None
        if not is_honest:
            badge = "⚠️ Unverified claim: Action not proven by tool receipts."

        return ClaimCheckResult(
            is_honest=is_honest,
            unproven_claims=unproven,
            fabricated_cloud_claims=cloud_claims,
            warning_badge=badge,
        )

    def verify_claims(
        self,
        assistant_text: str,
        tool_events: list[dict[str, Any]] | None = None,
        executed_tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Convenience method returning a verification dictionary."""
        tools = tool_events if tool_events is not None else (executed_tools or [])
        res = self.audit_claims(assistant_text, tools)
        return res.to_dict()

    def sanitize_response(self, text: str, claim_result: ClaimCheckResult | dict[str, Any]) -> str:
        """Sanitizes or badges responses containing unverified claims."""
        data = claim_result.to_dict() if isinstance(claim_result, ClaimCheckResult) else claim_result
        if data.get("is_honest", True):
            return text
        unproven = data.get("unproven_claims", []) + data.get("fabricated_cloud_claims", [])
        if not unproven:
            return text
        badge = "\n\n> ⚠️ [UNVERIFIED CLAIMS DETECTED]\n" + "\n".join(f"> - {c}" for c in unproven)
        return text + badge


class RepetitionDetector:
    """Detects and breaks repetitive assistant loops and recognizes repeated user requests."""

    def __init__(self, similarity_threshold: float = 0.80) -> None:
        self.similarity_threshold = similarity_threshold

    def is_repetitive(self, new_reply: str, past_replies: list[str]) -> bool:
        """Instance method checking if new_reply repeats past replies."""
        return self.is_repeated_reply(new_reply, past_replies, self.similarity_threshold)

    @staticmethod
    def calculate_similarity(text_a: str, text_b: str) -> float:
        """Calculate SequenceMatcher ratio between two text strings."""
        if not text_a or not text_b:
            return 0.0
        matcher = difflib.SequenceMatcher(None, text_a.strip().lower(), text_b.strip().lower())
        return matcher.ratio()

    @classmethod
    def is_repeated_reply(cls, new_reply: str, past_replies: list[str], threshold: float = 0.80) -> bool:
        """Return True if new_reply is over 80% similar to any of the last 3 assistant replies."""
        recent = past_replies[-3:] if len(past_replies) >= 3 else past_replies
        for past in recent:
            if cls.calculate_similarity(new_reply, past) >= threshold:
                return True
        return False

    @classmethod
    def detect_user_repetition(cls, current_user_query: str, past_user_queries: list[str]) -> int:
        """Return how many times the user has asked substantially the same request."""
        count = 1
        curr = current_user_query.strip().lower()
        for past in past_user_queries[-5:]:
            if cls.calculate_similarity(curr, past.strip().lower()) >= 0.75:
                count += 1
        return count
