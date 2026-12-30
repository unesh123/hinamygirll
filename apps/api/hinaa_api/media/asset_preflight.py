"""Server-side preflight check for uploaded creative video/audio assets.

Verifies an uploaded `asset-*` actually exists on persistent disk AND passes
`ffprobe` before launching analysis or generation, preventing 12-minute loops
when a file was deleted or missing after a redeploy.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any


def resolve_asset_preflight(asset_id: str, tenant_id: str = "owner_tenant") -> dict[str, Any]:
    """Return `{"ok": True, "path": ..., "probe": ...}` or `{"ok": False, "reason": "missing_file", "user_message": ...}`."""
    from ..creative import creative_asset_manager

    aid = (asset_id or "").strip()
    if not aid:
        return {
            "ok": False,
            "reason": "missing_id",
            "asset_id": aid,
            "user_message": "No reference asset id was provided. Please attach the video first.",
        }

    candidates: list[Path] = []
    try:
        p = creative_asset_manager.get_asset_path(aid, tenant_id)
        if p is not None:
            candidates.append(Path(p))
    except Exception:
        pass
    root = creative_asset_manager.storage_root
    candidates.extend(root.glob(f"*/{aid}*"))

    for c in candidates:
        if c and c.is_file() and not c.name.endswith(".meta.json") and c.stat().st_size > 0:
            try:
                proc = subprocess.run(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_entries",
                        "format=duration:stream=width,height,codec_type",
                        "-of",
                        "json",
                        str(c),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
                if proc.returncode == 0:
                    return {"ok": True, "path": str(c), "probe": json.loads(proc.stdout or "{}")}
            except Exception:
                continue

    return {
        "ok": False,
        "reason": "missing_file",
        "asset_id": aid,
        "user_message": f"I can't access reference video '{aid}' on the server anymore. Please re-attach it.",
    }
