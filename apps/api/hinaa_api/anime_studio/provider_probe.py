"""Honest non-destructive provider health probe (keys never logged or returned).

Checks only lightweight metadata endpoints where safe (never triggers paid generation).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx


def _load_env_local_map() -> dict[str, str]:
    values: dict[str, str] = {}
    env_path = Path(__file__).resolve().parents[2] / ".env.local"
    if not env_path.exists():
        return values
    try:
        for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            if v:
                values[k.strip()] = v
    except OSError:
        return values
    return values


def _get_key(env_map: dict[str, str], *names: str) -> str | None:
    for n in names:
        val = os.getenv(n) or env_map.get(n)
        if val:
            return val
    return None


def probe_media_providers(timeout: float = 8.0) -> dict[str, Any]:
    """Run lightweight HTTP GET probes against configured media/voice/vision APIs."""
    env_map = _load_env_local_map()
    checks: list[tuple[str, str | None, str, dict[str, str]]] = [
        (
            "openai_images",
            _get_key(env_map, "OPENAI_IMAGE_API_KEY", "OPENAI_API_KEY"),
            (env_map.get("OPENAI_IMAGE_BASE_URL") or "https://api.openai.com/v1").rstrip("/") + "/models",
            {},
        ),
        (
            "deepgram",
            _get_key(env_map, "DEEPGRAM_API_KEY", "DEEPGRAM_API_KEY1"),
            "https://api.deepgram.com/v1/projects",
            {},
        ),
        (
            "elevenlabs",
            _get_key(env_map, "ELEVENLABS_API_KEY", "ELEVENLABS_API_KEY" + "1"),
            "https://api.elevenlabs.io/v1/user",
            {},
        ),
        (
            "stability_ai",
            _get_key(env_map, "STABILITYAI_API_KEY"),
            "https://api.stability.ai/v1/user/account",
            {},
        ),
    ]

    results: dict[str, Any] = {}
    with httpx.Client(timeout=timeout) as client:
        for name, key, url, extra_headers in checks:
            if not key:
                results[name] = {"configured": False, "status": "not_configured", "http_status": None}
                continue
            headers = dict(extra_headers)
            if name == "deepgram":
                headers["Authorization"] = f"Token {key}"
            elif name == "elevenlabs":
                headers["xi-api-key"] = key
            else:
                headers["Authorization"] = f"Bearer {key}"
            try:
                resp = client.get(url, headers=headers)
                results[name] = {
                    "configured": True,
                    "status": "ok" if resp.status_code == 200 else f"http_{resp.status_code}",
                    "http_status": resp.status_code,
                }
            except Exception as exc:
                results[name] = {
                    "configured": True,
                    "status": "network_error",
                    "http_status": None,
                    "error": type(exc).__name__,
                }

    # Report remaining configured key-only entries honestly (no safe free GET probe assumed)
    for name, keys in [
        ("gemini_imagen", ("GEMINI_API_KEY", "GOOGLE_API_KEY")),
        ("freepik", ("FREEPIK_API_KEY",)),
        ("magnific_video", ("MAGNIFIC_API_KEY",)),
        ("heygen", ("HEYGEN_API_KEY",)),
        ("videokr", ("VIDEOKR_API_KEY",)),
        ("fal_ai", ("FAL_KEY", "FAL_API_KEY")),
        ("higgsfield", ("HIGGSFIELD_API_KEY",)),
    ]:
        present = _get_key(env_map, *keys) is not None
        results[name] = {
            "configured": present,
            "status": "key_present_unprobed" if present else "not_configured",
            "http_status": None,
        }

    return {"ok": True, "providers": results}
