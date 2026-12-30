"""Automatic Self-Learning Loop backed by HINA's SQLite FTS5 `LessonsStore`.

Automatically captures durable failure -> fix lessons from:
1. User correction / rejection messages in chat (e.g. "broken", "clipped", "no text",
   "worst video", "same song", "still overlapping").
2. Motion-code critic reviews scoring below 8.5/10.
3. Motion-code / web-build runtime or console errors.

Injects the top relevant learned lessons directly into `director_step`,
`motion_code_step`, and `build_agent_step` system/user prompts so HINA stops
repeating the same mistakes across sessions.
"""

from __future__ import annotations

import re
from typing import Any

from .lessons import LessonsStore

_CORRECTION_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(r"\b(no text|no captions?|don'?t add text|without text|no overlays?)\b", re.I),
        "video-grounding",
        "Added unrequested text, captions, or overlays when the user asked for none.",
        "Respect strict no-text prompts: draw ZERO text, labels, timecodes, or subtitle pills.",
    ),
    (
        re.compile(r"\b(clip(ped|ping)?|cut off|out of frame|overflow(ing)?|overlap(ping)?|collid)\b", re.I),
        "layout-framing",
        "Typography or hero visuals clipped past safe margins or overlapped each other.",
        "Enforce 10% horizontal & 12% vertical safe margins, wrap text with textBlock(), and separate hero/caption zones.",
    ),
    (
        re.compile(r"\b(exact song|same song|original song|original audio|keep (the|its) (song|audio|music)|wrong song|missing audio)\b", re.I),
        "video-audio-sync",
        "Dropped or substituted the user's original audio/footage when asked to keep the exact song.",
        "Route to edit_video with the uploaded video/audio preserved; never render a silent or substitute-audio animation.",
    ),
    (
        re.compile(r"\b(worst video|ugly|too flat|stick figure|looks cheap|generic|muddy|too dark|boring|copy[- ]?paste|broken video)\b", re.I),
        "motion-craft",
        "Generated flat primitive geometry, repetitive box scenery, muddy monochrome palette, or weak camera work.",
        "Use rich multi-plane parallax depth, articulated rigs/3D meshes, dynamic 3-act color arc lighting, bare editorial typography (no black pill boxes), and continuous camera motion.",
    ),
    (
        re.compile(r"\b(still broken|not working|same error|failed again|didn'?t fix|worse than before|too low|low[- ]level)\b", re.I),
        "quality-gate",
        "Stopped or claimed completion before verifying the real rendered output and fixing defects.",
        "Never stop with unverified output or unresolved errors. Inspect actual output, fix root cause, re-run verification, and report honest blockers if a required capability/key is missing.",
    ),
]


def detect_user_correction(message: str) -> tuple[str, str, str] | None:
    """Return `(topic, failure_pattern, fix_pattern)` when a user message signals a real correction."""
    text = (message or "").strip()
    if len(text) < 6:
        return None
    for rx, topic, failure, fix in _CORRECTION_PATTERNS:
        if rx.search(text):
            return topic, failure, fix
    return None


def record_auto_lesson(
    *,
    topic: str,
    failure_pattern: str,
    fix_pattern: str,
    store: LessonsStore | None = None,
) -> int | None:
    """Persist a deduplicated lesson safely without ever failing a live request."""
    t = (topic or "").strip()[:80]
    f = (failure_pattern or "").strip()[:320]
    x = (fix_pattern or "").strip()[:320]
    if not t or not f or not x:
        return None
    try:
        ls = store or LessonsStore()
        return ls.record_lesson(topic=t, failure_pattern=f, fix_pattern=x, deduplicate=True)
    except Exception:
        return None


def capture_user_feedback_lesson(message: str, *, store: LessonsStore | None = None) -> int | None:
    """Automatically extract & store a lesson from user rejection or correction text."""
    detected = detect_user_correction(message)
    if not detected:
        return None
    topic, failure, fix = detected
    return record_auto_lesson(topic=topic, failure_pattern=failure, fix_pattern=fix, store=store)


def capture_review_lessons(
    *,
    topic: str,
    score: float | int | None,
    issues: list[Any],
    store: LessonsStore | None = None,
) -> int:
    """Record concrete critic defects when a review scores below 8.5/10."""
    if score is None:
        return 0
    try:
        num = float(score)
    except (TypeError, ValueError):
        return 0
    if num >= 8.5 or not issues:
        return 0
    saved = 0
    for item in issues[:4]:
        txt = str(item or "").strip()
        if len(txt) < 8:
            continue
        lid = record_auto_lesson(
            topic=topic,
            failure_pattern=f"Low critic score ({num:.1f}/10): {txt[:220]}",
            fix_pattern=f"Explicitly prevent and verify against: {txt[:220]}",
            store=store,
        )
        if lid is not None:
            saved += 1
    return saved


def format_lessons_block(query: str, *, k: int = 4, store: LessonsStore | None = None) -> str:
    """Retrieve up to `k` relevant past lessons and format them for prompt injection."""
    try:
        ls = store or LessonsStore()
        hits = ls.retrieve_lessons(query or "video animation build layout", k=max(1, min(8, k)))
        if not hits:
            return ""
        lines = [
            f"- [{h.topic} · seen {h.hits}x] AVOID: {h.failure_pattern} | DO: {h.fix_pattern}"
            for h in hits
        ]
        return "\n\nLEARNED LESSONS FROM PAST FAILURES (strictly apply these):\n" + "\n".join(lines)
    except Exception:
        return ""
