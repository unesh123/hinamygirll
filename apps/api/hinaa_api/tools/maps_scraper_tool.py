"""Agent Tools for gosom/google-maps-scraper (Phases 93-96)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..scraper import export_places_artifacts, maps_scraper_doctor, parse_gosom_jsonl, run_maps_scrape
from ..tools.workspace_coding_tools import _resolve_inside_workspace, _resolve_workspace_root
from ..trendclip.downloader import sanitize_project_slug
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class MapsScraperDoctorParams(BaseModel):
    model_config = {"extra": "ignore"}
    workspace_root: str | None = Field(None, max_length=500)


async def maps_scraper_doctor_handler(params: MapsScraperDoctorParams) -> dict[str, Any]:
    root = _resolve_workspace_root(params.workspace_root)
    return maps_scraper_doctor(root)


registry.register(
    ToolDefinition(
        name="maps_scraper_doctor",
        display_name="Scraper: Google Maps Scraper Toolchain Doctor",
        description="Check availability of gosom/google-maps-scraper Go binary, Docker daemon, Go compiler, and Playwright fallback.",
        parameters={"workspace_root": {"type": "string", "description": "Optional workspace root override."}},
        required_parameters=[],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
    ),
    maps_scraper_doctor_handler,
)


class MapsScraperRunParams(BaseModel):
    model_config = {"extra": "ignore"}

    queries: list[str] = Field(..., min_length=1, max_length=25, description="Google Maps queries e.g. ['coffee shops in Kathmandu'].")
    output_folder: str = Field("data/scraper/latest", min_length=1, max_length=240, description="Relative folder inside workspace root.")
    lang: str = Field("en", max_length=10)
    extract_emails: bool = Field(False, description="Optionally crawl place websites for public contact emails.")
    max_results: int = Field(30, ge=1, le=200)
    geo: str | None = Field(None, max_length=60, description="Optional 'lat,lon' center coordinate.")
    prefer_docker: bool = Field(False)
    session_id: str = Field("default", max_length=120)
    workspace_root: str | None = Field(None, max_length=500)


async def maps_scraper_run_handler(params: MapsScraperRunParams) -> dict[str, Any]:
    root = _resolve_workspace_root(params.workspace_root)
    out_dir = _resolve_inside_workspace(root, params.output_folder)
    return await run_maps_scrape(
        queries=params.queries,
        output_dir=out_dir,
        project_name=sanitize_project_slug(params.output_folder),
        workspace_root=root,
        lang=params.lang,
        extract_emails=params.extract_emails,
        max_results=params.max_results,
        geo=params.geo,
        prefer_docker=params.prefer_docker,
        session_id=params.session_id,
    )


registry.register(
    ToolDefinition(
        name="maps_scraper_run",
        display_name="Scraper: Run Google Maps Place Extractor",
        description="Run gosom/google-maps-scraper (or Docker / structured Playwright fallback) for structured leads and export deduplicated CSV/JSONL/SQLite.",
        parameters={
            "queries": {"type": "array", "description": "List of search queries."},
            "output_folder": {"type": "string", "description": "Output folder inside workspace."},
            "lang": {"type": "string", "description": "Language code (default en)."},
            "extract_emails": {"type": "boolean", "description": "Extract public business emails when available."},
            "max_results": {"type": "integer", "description": "Maximum places to export."},
            "geo": {"type": "string", "description": "Optional 'lat,lon' center coordinate."},
            "prefer_docker": {"type": "boolean", "description": "Prefer gosom Docker image when binary not found."},
            "session_id": {"type": "string", "description": "Continuity session ID."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["queries"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        is_long_running=True,
        timeout_seconds=420.0,
        risk_tier=RiskTier.TIER_2_EXTERNAL,
        risk_level="medium",
        tool_effect=ToolEffect.EXTERNAL_NETWORK,
    ),
    maps_scraper_run_handler,
)


class MapsScraperExportParams(BaseModel):
    model_config = {"extra": "ignore"}

    raw_jsonl: str = Field(..., min_length=1, max_length=2_000_000)
    project_name: str = Field("maps_leads", min_length=1, max_length=120)
    query: str = Field("imported", max_length=240)
    output_folder: str = Field("data/scraper/imported", max_length=240)
    session_id: str = Field("default", max_length=120)
    workspace_root: str | None = Field(None, max_length=500)


async def maps_scraper_export_handler(params: MapsScraperExportParams) -> dict[str, Any]:
    root = _resolve_workspace_root(params.workspace_root)
    out_dir = _resolve_inside_workspace(root, params.output_folder)
    records = parse_gosom_jsonl(params.raw_jsonl, source_engine="gosom_import")
    return export_places_artifacts(
        records,
        output_dir=out_dir,
        project_name=params.project_name,
        query=params.query,
        workspace_root=root,
        session_id=params.session_id,
    )


registry.register(
    ToolDefinition(
        name="maps_scraper_export",
        display_name="Scraper: Normalize & Export Maps Leads CSV/JSONL",
        description="Normalize, deduplicate, and export gosom/google-maps-scraper JSONL into CSV, JSONL, SQLite, and SUMMARY.md.",
        parameters={
            "raw_jsonl": {"type": "string", "description": "JSONL or JSON array output from scraper."},
            "project_name": {"type": "string", "description": "Project slug."},
            "query": {"type": "string", "description": "Source query string."},
            "output_folder": {"type": "string", "description": "Relative output folder."},
            "session_id": {"type": "string", "description": "Continuity session ID."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["raw_jsonl"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
    ),
    maps_scraper_export_handler,
)
