"""Read installed metadata for the server's own pinned dependencies only."""
from __future__ import annotations

import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent


def api_dependency_status() -> dict:
    try:
        lines = (API_DIR / "requirements.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {"status": "unknown", "reason": "API requirements unavailable"}
    checked = skipped = 0
    issues = []
    for line in lines:
        line = line.partition("#")[0].strip()
        if not line:
            continue
        match = re.fullmatch(r"([\w.-]+)(?:\[[\w,-]+\])?==([\w.+-]+)", line)
        if not match:
            skipped += 1
            continue
        name, expected = match.groups()
        checked += 1
        try:
            installed = version(name)
        except PackageNotFoundError:
            installed = None
        if installed != expected:
            issues.append({"package": name, "expected": expected, "installed": installed})
    return {
        "status": "drift" if issues else ("matched" if checked else "unknown"),
        "checkedExactPins": checked, "skippedUnpinned": skipped, "issues": issues,
    }
