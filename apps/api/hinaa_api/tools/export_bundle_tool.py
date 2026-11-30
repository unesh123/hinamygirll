"""Registry tool exposing self-contained Share Preview & Export ZIP bundling on Runtime A (P31)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ..harness.share_export import build_share_export_bundle
from ..runtime_paths import project_root
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class ExportShareBundleParams(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    files: list[str] = Field(..., min_length=1, max_length=64, description="Relative workspace file paths to bundle into ZIP + Share Preview.")
    slug: str = Field("share-bundle", max_length=60)
    task_id: str | None = Field(None, max_length=80)
    workspace_root: str | None = Field(None, max_length=500)


async def export_share_bundle_handler(params: ExportShareBundleParams) -> dict[str, Any]:
    root = Path(params.workspace_root).resolve() if params.workspace_root else project_root().resolve()
    resolved_files: list[tuple[str, Path]] = []
    for rel in params.files:
        p = Path(rel)
        target = p.resolve() if p.is_absolute() else (root / p).resolve()
        if root not in target.parents and target != root:
            data_root = (project_root() / "apps" / "data").resolve()
            reports_root = (project_root() / "reports").resolve()
            if data_root not in target.parents and reports_root not in target.parents:
                continue
        if target.is_file():
            resolved_files.append((target.name, target))
    if not resolved_files:
        return {"status": "error", "code": "NO_VALID_FILES", "error": "No existing confined files matched for export."}
    return build_share_export_bundle(
        title=params.title,
        files=resolved_files,  # type: ignore[arg-type]
        slug=params.slug,
        task_id=params.task_id,
    )


registry.register(
    ToolDefinition(
        name="export_share_bundle",
        display_name="Export Share Preview ZIP",
        description=(
            "Package built website files, rendered MP4s, and HTML/PDF reports into a self-contained ZIP "
            "plus Share Preview page logged to apps/data/exports/manifest.jsonl."
        ),
        parameters={
            "title": {"type": "string", "description": "Bundle title."},
            "files": {"type": "array", "description": "Workspace relative paths of artifacts to include."},
            "slug": {"type": "string", "description": "Optional filename slug."},
            "task_id": {"type": "string", "description": "Optional loop task ID."},
        },
        required_parameters=["title", "files"],
        is_read_only=False,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
    ),
    export_share_bundle_handler,
)
