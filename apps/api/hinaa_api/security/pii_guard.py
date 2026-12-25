"""Pre-send PII Guard preventing local institutional/student records from reaching external APIs."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

SENSITIVE_PII_KEYS = frozenset({
    "student_id",
    "full_name",
    "email",
    "phone",
    "phone_number",
    "mobile",
    "citizenship",
    "citizenship_no",
    "national_id",
    "passport_no",
    "ssn",
    "dob",
    "date_of_birth",
    "home_address",
    "guardian_phone",
    "registered_students",
})

_STUDENT_DUMP_RE = re.compile(
    r'\{[^{}]*"student_id"\s*:\s*"[^"]+"[^{}]*"email"\s*:\s*"[^"]+"[^{}]*\}',
    re.IGNORECASE,
)


def _default_students_file() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "college" / "registered_students.json"


def strip_pii_fields(obj: Any) -> Any:
    """Recursively redact sensitive PII dictionary fields before external serialization."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).strip().lower() in SENSITIVE_PII_KEYS:
                cleaned[k] = "[REDACTED_PII]"
            else:
                cleaned[k] = strip_pii_fields(v)
        return cleaned
    if isinstance(obj, list):
        return [strip_pii_fields(item) for item in obj]
    return obj


def load_protected_student_values(vault_file: Path | None = None) -> set[str]:
    """Load exact registered student identifiers/emails/names if a local vault file exists."""
    target = vault_file or _default_students_file()
    if not target.is_file():
        return set()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return set()
    records: list[Any]
    if isinstance(raw, list):
        records = raw
    elif isinstance(raw, dict):
        records = list(raw.get("students") or raw.values())
    else:
        return set()

    protected: set[str] = set()
    for item in records:
        if not isinstance(item, dict):
            continue
        for key in ("student_id", "full_name", "email", "phone", "phone_number", "citizenship", "citizenship_no"):
            val = item.get(key)
            if isinstance(val, str) and len(val.strip()) >= 5:
                protected.add(val.strip())
    return protected


def scrub_protected_pii(text: str, *, extra_protected_values: set[str] | None = None) -> str:
    """Redact local registered student PII and raw student-record dumps from outbound strings."""
    if not text:
        return text
    cleaned = _STUDENT_DUMP_RE.sub("[REDACTED_STUDENT_RECORD]", text)
    protected = set(load_protected_student_values())
    if extra_protected_values:
        protected.update(v.strip() for v in extra_protected_values if v and len(v.strip()) >= 5)
    for token in sorted(protected, key=len, reverse=True):
        if token in cleaned:
            cleaned = cleaned.replace(token, "[REDACTED_STUDENT_PII]")
    return cleaned


def sanitize_outbound_messages(
    messages: list[dict[str, Any]],
    *,
    extra_protected_values: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Sanitize text content inside OpenAI-style chat messages prior to network dispatch."""
    sanitized: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            sanitized.append(msg)
            continue
        copied = dict(msg)
        content = copied.get("content")
        if isinstance(content, str):
            copied["content"] = scrub_protected_pii(content, extra_protected_values=extra_protected_values)
        elif isinstance(content, list):
            new_parts: list[Any] = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    p_copy = dict(part)
                    p_copy["text"] = scrub_protected_pii(
                        part["text"],
                        extra_protected_values=extra_protected_values,
                    )
                    new_parts.append(p_copy)
                else:
                    new_parts.append(part)
            copied["content"] = new_parts
        sanitized.append(copied)
    return sanitized
