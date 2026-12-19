"""Evidence-backed tool inventory. Missing/stale probes never become green badges."""

from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path

from .tools.access import RISKY_TOOLS, enabled
from .tools.registry import registry

MANIFEST = Path(__file__).with_name("tool_audit_manifest.json")


def fingerprint(tool, handler):
    try:
        source = inspect.getsource(handler)
    except OSError, TypeError:
        source = str(getattr(handler, "__qualname__", type(handler).__name__))
    body = (
        json.dumps(tool.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        + "\n"
        + source
    )
    return hashlib.sha256(body.encode("utf8")).hexdigest()


def catalog(settings):
    try:
        saved = json.loads(MANIFEST.read_text(encoding="utf8"))
    except OSError, ValueError:
        saved = {}
    probes = {row["name"]: row for row in saved.get("tools", [])}
    rows = []
    for tool in sorted(
        registry.get_all_tools(settings=settings, include_disabled=True), key=lambda t: t.name
    ):
        previous = probes.get(tool.name, {})
        current = fingerprint(tool, registry._handlers.get(tool.name))
        valid = previous.get("fingerprint") == current
        classification = previous.get("classification", "broken") if valid else "broken"
        reason = (
            previous.get("reason", "Not yet audited")
            if valid
            else "No current probe for this tool version."
        )
        if tool.name in RISKY_TOOLS:
            classification = "risky"
        rows.append(
            {
                "name": tool.name,
                "displayName": tool.display_name,
                "classification": classification,
                "reason": reason,
                "evidence": previous.get("evidence") if valid else None,
                "probeCurrent": valid,
                "enabled": enabled(tool.name, settings),
                "ownerOnly": tool.name in RISKY_TOOLS,
                "approvalRequired": tool.requires_confirmation or tool.risk_tier >= 3,
            }
        )
    return {
        "total": len(rows),
        "counts": {
            kind: sum(row["classification"] == kind for row in rows)
            for kind in ("real", "stub", "broken", "risky")
        },
        "tools": rows,
        "auditVersion": saved.get("auditVersion"),
        "generatedAt": saved.get("generatedAt"),
        "scope": "Implementation/probe classification, not a guarantee of provider availability or task quality.",
    }


def classify_probe(body, http_status, *, guarded=False, blocked_requests=0, tool_name=""):
    """A wrapper's success does not override an inner provider failure."""
    text = json.dumps(body, ensure_ascii=False, default=str)
    if guarded:
        if http_status >= 400 or any(
            word in text.lower()
            for word in (
                "approval",
                "confirm",
                "disabled",
                "denied",
                "required",
                "not_found",
                "error",
            )
        ):
            return "risky", "Refusal/approval boundary tested; risky handler not executed."
        return (
            "broken",
            "Guard unexpectedly returned success-shaped output; review before enabling.",
        )

    def approval(value):
        if isinstance(value, dict):
            return (
                value.get("status") == "approval_required"
                or value.get("code") == "TOOL_APPROVAL_REQUIRED"
                or any(approval(item) for item in value.values())
            )
        return isinstance(value, list) and any(approval(item) for item in value)

    if approval(body):
        return (
            "risky",
            "Server approval is required; this receipt does not certify handler execution.",
        )

    def failed(value):
        if isinstance(value, dict):
            if str(value.get("status", "")).lower() in {
                "error",
                "failed",
                "unavailable",
                "unconfigured",
                "not_configured",
            }:
                return True
            if value.get("error") or value.get("ok") is False or value.get("success") is False:
                return True
            return any(failed(v) for v in value.values())
        if isinstance(value, list):
            return any(failed(v) for v in value)
        if isinstance(value, str):
            return any(
                phrase in value.lower()
                for phrase in (
                    "not configured",
                    "is disconnected",
                    "api key is missing",
                    "external network disabled",
                )
            )
        return False

    if http_status >= 400 or failed(body) or blocked_requests:
        return (
            "broken",
            "Unavailable/failed in this isolated configuration; see exact receipt. This is not necessarily an implementation defect.",
        )
    if any(
        word in text.lower()
        for word in (
            '"simulated": true',
            '"mode": "mock"',
            "placeholder",
            "not implemented",
            "mock result",
            "mock-llm",
        )
    ):
        return "stub", "The receipt explicitly identifies simulated/placeholder output."
    if tool_name in {"web_search", "image_search"}:

        def has_results(value):
            if isinstance(value, dict):
                return any(bool(value.get(key)) for key in ("results", "sources", "images")) or any(
                    has_results(item) for item in value.values()
                )
            if isinstance(value, list):
                return any(has_results(item) for item in value)
            return False

        if not has_results(body):
            return (
                "broken",
                "The positive search probe returned no usable results; live search is unproven.",
            )
    return (
        "real",
        "Local handler returned a successful contract receipt; not a live upstream or general task-quality guarantee.",
    )
