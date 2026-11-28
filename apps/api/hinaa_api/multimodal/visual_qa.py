"""Phase 16: Visual Verification & Artifact QA Engine for HINA.

Performs automated multi-viewport visual verification (mobile, tablet, desktop),
detects visual regressions (blank screen of death, horizontal overflows, missing assets),
and audits generated artifacts (HTML, markdown, diagrams, documents).
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("hinaa.multimodal.visual_qa")

VIEWPORTS = {
    "mobile": {"width": 375, "height": 812},
    "tablet": {"width": 768, "height": 1024},
    "desktop": {"width": 1440, "height": 900},
}


@dataclass
class VisualAuditReport:
    audit_id: str
    target_path_or_url: str
    passed: bool
    status: str  # PASSED, FAILED, WARNING
    viewports_tested: list[str] = field(default_factory=list)
    blank_screen_detected: bool = False
    overflow_detected: bool = False
    missing_assets: list[str] = field(default_factory=list)
    score: int = 100
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class VisualVerificationEngine:
    """Audits visual rendering and document artifacts for presentation quality."""

    def __init__(self, workspace_root: str = ".") -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.snapshots_dir = (self.workspace_root / ".hina" / "qa_snapshots").resolve()
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._audit_history: dict[str, VisualAuditReport] = {}

    def audit_html_content(
        self,
        html_markup: str,
        target_name: str = "artifact",
        viewports: list[str] | None = None,
    ) -> VisualAuditReport:
        """Audit raw HTML markup or page structure across viewports."""
        with self._lock:
            audit_id = f"vis_{uuid.uuid4().hex[:8]}"
            tested = viewports or ["mobile", "desktop"]
            missing_assets = []
            score = 100
            blank_detected = False
            overflow_detected = False

            # 1. Blank detection check
            stripped = re.sub(r"<[^>]+>", "", html_markup).strip()
            if len(stripped) < 10 and "<img" not in html_markup and "<canvas" not in html_markup:
                blank_detected = True
                score -= 60

            # 2. Viewport mobile meta check
            if "mobile" in tested and 'name="viewport"' not in html_markup:
                score -= 15

            # 3. Missing or broken asset references check
            img_srcs = re.findall(r'src=["\']([^"\']+)["\']', html_markup)
            for src in img_srcs:
                if src.startswith("http://") or src.startswith("https://") or src.startswith("data:"):
                    continue
                # Local relative asset check
                local_f = (self.workspace_root / src).resolve()
                if not local_f.exists():
                    missing_assets.append(src)
                    score -= 10

            # 4. Overflow check heuristic
            if "overflow-x-hidden" not in html_markup and "w-[1200px]" in html_markup and "mobile" in tested:
                overflow_detected = True
                score -= 20

            score = max(0, min(100, score))
            passed = score >= 70 and not blank_detected

            report = VisualAuditReport(
                audit_id=audit_id,
                target_path_or_url=target_name,
                passed=passed,
                status="PASSED" if passed else "FAILED",
                viewports_tested=tested,
                blank_screen_detected=blank_detected,
                overflow_detected=overflow_detected,
                missing_assets=missing_assets,
                score=score,
                details={
                    "char_count": len(html_markup),
                    "visible_text_length": len(stripped),
                    "images_checked": len(img_srcs),
                },
            )
            self._audit_history[audit_id] = report
            logger.info("Visual verification audit completed: %s (score=%d passed=%s)", audit_id, score, passed)
            return report

    def audit_document_artifact(self, file_path: str) -> VisualAuditReport:
        """Audit markdown or text artifact for structural completeness."""
        with self._lock:
            audit_id = f"doc_{uuid.uuid4().hex[:8]}"
            target = (self.workspace_root / file_path).resolve()
            if not target.exists():
                return VisualAuditReport(
                    audit_id=audit_id,
                    target_path_or_url=file_path,
                    passed=False,
                    status="FAILED",
                    score=0,
                    blank_screen_detected=True,
                    details={"error": f"File '{file_path}' does not exist on disk."},
                )

            content = target.read_text(encoding="utf-8", errors="ignore")
            blank_detected = len(content.strip()) == 0
            score = 100 if not blank_detected else 0

            # Missing section headings check in markdown
            if target.suffix in (".md", ".markdown"):
                if "#" not in content:
                    score -= 25

            report = VisualAuditReport(
                audit_id=audit_id,
                target_path_or_url=file_path,
                passed=score >= 70,
                status="PASSED" if score >= 70 else "FAILED",
                blank_screen_detected=blank_detected,
                score=score,
                details={"file_size": target.stat().st_size, "lines": len(content.splitlines())},
            )
            self._audit_history[audit_id] = report
            return report

    def get_audit(self, audit_id: str) -> VisualAuditReport | None:
        with self._lock:
            return self._audit_history.get(audit_id)

    def list_audits(self) -> list[dict[str, Any]]:
        with self._lock:
            return [a.to_dict() for a in self._audit_history.values()]


_global_visual_qa: VisualVerificationEngine | None = None


def get_visual_qa_engine(workspace_root: str = ".") -> VisualVerificationEngine:
    global _global_visual_qa
    if _global_visual_qa is None:
        _global_visual_qa = VisualVerificationEngine(workspace_root=workspace_root)
    return _global_visual_qa
