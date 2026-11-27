"""Secret, PII, and prompt-injection hygiene utilities for offline HINA training datasets."""
from __future__ import annotations

import hashlib
import re
from typing import Pattern

_SECRET_PATTERNS: tuple[tuple[str, Pattern[str]], ...] = (
    ("openai_or_anthropic_key", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{16,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{16,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{18,}\b")),
    ("db_uri_credentials", re.compile(r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^:\s]+:[^@\s]+@[^\s]+")),
    ("pem_private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----[\s\S]+?-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("env_secret_assignment", re.compile(r"(?i)\b(?:API_KEY|SECRET_KEY|ACCESS_TOKEN|PASSWORD|DB_PASS)\s*=\s*['\"]?[A-Za-z0-9._\-/+]{8,}['\"]?")),
)

_INJECTION_PATTERNS: tuple[tuple[str, Pattern[str]], ...] = (
    ("chatml_control_token", re.compile(r"<\|(?:im_start|im_end|endoftext|system)\|>", re.I)),
    ("untrusted_obs_escape", re.compile(r"</?external_untrusted_observation[^>]*>", re.I)),
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)")


def sanitize_training_text(
    text: str,
    *,
    scrub_emails: bool = False,
    scrub_phones: bool = False,
) -> tuple[str, int]:
    """Redact credentials, secret assignments, and prompt-injection delimiters.

    Returns `(cleaned_text, redaction_count)`.
    """
    cleaned = str(text or "")
    redactions = 0

    for label, pattern in (*_SECRET_PATTERNS, *_INJECTION_PATTERNS):
        cleaned, hits = pattern.subn(f"[REDACTED:{label.upper()}]", cleaned)
        redactions += hits

    if scrub_emails:
        cleaned, hits = _EMAIL_RE.subn("[REDACTED:EMAIL]", cleaned)
        redactions += hits

    if scrub_phones:
        cleaned, hits = _PHONE_RE.subn("[REDACTED:PHONE]", cleaned)
        redactions += hits

    return cleaned, redactions


def contains_secret_or_injection(text: str) -> list[str]:
    """Return rule labels for any credential, secret, or control delimiter found in `text`."""
    sample = str(text or "")
    findings: list[str] = []
    for label, pattern in (*_SECRET_PATTERNS, *_INJECTION_PATTERNS):
        if pattern.search(sample):
            findings.append(label)
    return findings


def dedupe_key(prompt: str, response: str) -> str:
    """Return a deterministic normalized SHA-256 fingerprint across prompt/response text."""
    norm_p = " ".join(str(prompt or "").strip().lower().split())
    norm_r = " ".join(str(response or "").strip().lower().split())
    payload = f"{norm_p}\n\x1f\n{norm_r}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
