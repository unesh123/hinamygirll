"""Policy & safety release gate auditing JSONL training datasets prior to offline staging."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..evaluation.verify_matrix import record_check
from .sanitizer import contains_secret_or_injection


def _collect_text_fragments(obj: Any) -> list[str]:
    texts: list[str] = []
    if isinstance(obj, str):
        texts.append(obj)
    elif isinstance(obj, list):
        for item in obj:
            texts.extend(_collect_text_fragments(item))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k == "metadata":
                continue
            texts.extend(_collect_text_fragments(v))
    return texts


def audit_training_dataset(
    jsonl_path: str | Path,
    *,
    max_domain_share: float = 0.85,
    min_examples: int = 1,
    min_reward: float = 0.0,
    verify_matrix_path: str | Path | None = None,
    record_matrix: bool = True,
) -> dict[str, Any]:
    """Audit JSONL dataset for secrets/injections, reward floor, schema validity, and domain skew."""
    dest = Path(jsonl_path)
    violations: list[dict[str, Any]] = []
    domain_counts: dict[str, int] = {}
    dedupe_seen: set[str] = set()
    duplicate_rows = 0
    total_examples = 0

    if not dest.is_file():
        summary = {
            "dataset_path": str(dest),
            "passed": False,
            "total_examples": 0,
            "violation_count": 1,
            "violations": [{"line": 0, "reason": "dataset_file_missing"}],
            "domain_counts": {},
            "duplicate_rows": 0,
        }
        if record_matrix:
            record_check(
                f"training:{dest.name}",
                "policy_gate",
                False,
                "dataset file missing",
                path=verify_matrix_path,
            )
        return summary

    for line_no, raw_line in enumerate(dest.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except Exception:
            violations.append({"line": line_no, "reason": "invalid_json"})
            continue
        if not isinstance(row, dict):
            violations.append({"line": line_no, "reason": "row_not_object"})
            continue

        total_examples += 1
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        domain = str(meta.get("domain") or "general")
        domain_counts[domain] = domain_counts.get(domain, 0) + 1

        dk = str(meta.get("dedupe_sha256") or "")
        if dk:
            if dk in dedupe_seen:
                duplicate_rows += 1
            dedupe_seen.add(dk)

        for field_name in ("reward", "chosen_reward"):
            if field_name in meta:
                try:
                    if float(meta[field_name]) < min_reward:
                        violations.append({"line": line_no, "reason": f"{field_name}_below_floor"})
                except (TypeError, ValueError):
                    violations.append({"line": line_no, "reason": f"{field_name}_not_numeric"})

        for frag in _collect_text_fragments(row):
            if contains_secret_or_injection(frag):
                violations.append({"line": line_no, "reason": "secret_or_injection_detected"})
                break

    if total_examples < min_examples:
        violations.append({"line": 0, "reason": f"below_min_examples:{total_examples}<{min_examples}"})

    if total_examples >= 5 and domain_counts:
        top_share = max(domain_counts.values()) / total_examples
        if top_share > max_domain_share:
            violations.append(
                {
                    "line": 0,
                    "reason": f"domain_skew_exceeded:{round(top_share, 3)}>{max_domain_share}",
                }
            )

    passed = len(violations) == 0
    detail = (
        f"PASSED ({total_examples} examples across {len(domain_counts)} domains)"
        if passed
        else f"FAILED ({len(violations)} violations in {total_examples} examples)"
    )
    if record_matrix:
        record_check(
            f"training:{dest.name}",
            "policy_gate",
            passed,
            detail,
            path=verify_matrix_path,
        )

    return {
        "dataset_path": str(dest),
        "passed": passed,
        "total_examples": total_examples,
        "violation_count": len(violations),
        "violations": violations[:50],
        "domain_counts": domain_counts,
        "duplicate_rows": duplicate_rows,
        "detail": detail,
    }
