"""TrendClip Manifest & CLIPS_INDEX.md Packager (Phases 88-92)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..cognitive.workspace_continuity import get_workspace_continuity_store


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def package_clip_folder(
    *,
    output_dir: Path,
    project_name: str,
    query: str,
    source_path: Path | None,
    clips: list[dict[str, Any]],
    workspace_root: Path | None = None,
    session_id: str = "default",
) -> dict[str, Any]:
    """Write CLIPS_INDEX.md + clips_manifest.json with validated artifact hashes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    enriched_clips: list[dict[str, Any]] = []
    for item in clips:
        cp = Path(item["path"])
        entry = dict(item)
        if cp.is_file():
            entry["sha256"] = _file_sha256(cp)
            entry["verified_exists"] = True
            entry["file_size_bytes"] = cp.stat().st_size
        else:
            entry["verified_exists"] = False
        enriched_clips.append(entry)

    manifest = {
        "schema_version": "1.0",
        "project": project_name,
        "query": query,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_video": str(source_path.resolve()) if source_path and source_path.is_file() else None,
        "clip_count": len(enriched_clips),
        "clips": enriched_clips,
    }
    manifest_path = output_dir / "clips_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        f"# {project_name} — Clip Catalog",
        "",
        f"- **Query / Theme**: {query or project_name}",
        f"- **Total Clips**: {len(enriched_clips)}",
        f"- **Source Retained**: `{manifest['source_video'] or 'local'}`",
        "",
        "| # | Clip File | Window | Duration | Resolution | Score | Scene / Transcript Excerpt |",
        "|---:|---|---|---|---|---:|---|",
    ]
    for item in enriched_clips:
        excerpt = str(item.get("transcript_excerpt") or item.get("title") or "").replace("|", "/").replace("\n", " ")[:120]
        md_lines.append(
            f"| {int(item.get('index', 0)):02d} | `{item.get('filename', '')}` | "
            f"{item.get('start_s', 0):.1f}s - {item.get('end_s', 0):.1f}s | "
            f"{item.get('duration_s', 0):.1f}s | {item.get('width', 0)}x{item.get('height', 0)} | "
            f"{item.get('score', 0):.1f} | {excerpt} |"
        )
    index_path = output_dir / "CLIPS_INDEX.md"
    index_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    if workspace_root is not None:
        store = get_workspace_continuity_store(workspace_root)
        store.record_artifact(
            session_id,
            path=str(index_path),
            kind="clip_catalog",
            label=f"{project_name} ({len(enriched_clips)} clips)",
            topic=query or project_name,
        )
        for item in enriched_clips[:10]:
            store.record_artifact(
                session_id,
                path=item["path"],
                kind="video_clip",
                label=item["filename"],
                topic=query or project_name,
            )

    return {
        "index_path": str(index_path.resolve()),
        "manifest_path": str(manifest_path.resolve()),
        "manifest": manifest,
    }
