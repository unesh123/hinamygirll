"""Google Maps Scraper FastAPI Router (Phases 93-96)."""
from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..jobs.manager import JobManager
from ..jobs.models import JobRecord, JobStatus
from ..routers.cognitive_os_router import _require_hina_token
from ..scraper import (
    export_places_artifacts,
    maps_scraper_doctor,
    parse_gosom_jsonl,
    run_maps_scrape,
)
from ..tools.workspace_coding_tools import _resolve_workspace_root
from ..trendclip.downloader import sanitize_project_slug

router = APIRouter(prefix="/scraper", tags=["Maps Scraper"], dependencies=[Depends(_require_hina_token)])

_ACTIVE_SCRAPER_TASKS: dict[str, asyncio.Task[Any]] = {}


def _ws_root(request: Request) -> Path:
    settings = getattr(getattr(request.app, "state", None), "settings", None)
    return _resolve_workspace_root(getattr(settings, "workspace_root", None))


def _scraper_base(root: Path) -> Path:
    base = root / "data" / "scraper"
    base.mkdir(parents=True, exist_ok=True)
    return base


class ScrapeJobRequest(BaseModel):
    queries: list[str] = Field(..., min_length=1, max_length=25)
    project_name: str = Field("", max_length=120)
    lang: str = Field("en", max_length=10)
    extract_emails: bool = False
    concurrency: int = Field(2, ge=1, le=4)
    max_results: int = Field(30, ge=1, le=200)
    geo: str | None = Field(None, max_length=60)
    prefer_docker: bool = False
    async_job: bool = True
    session_id: str = "default"


@router.get("/doctor")
async def get_scraper_doctor(request: Request) -> dict[str, Any]:
    return maps_scraper_doctor(_ws_root(request))


@router.post("/import-export")
async def post_scraper_import_export(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Normalize, deduplicate, and export raw gosom JSONL or place list into CSV/JSONL/SQLite."""
    root = _ws_root(request)
    project_name = str(body.get("project_name") or body.get("query") or "imported_leads")
    query = str(body.get("query") or project_name)
    slug = sanitize_project_slug(project_name)
    out_dir = _scraper_base(root) / slug

    if isinstance(body.get("raw_jsonl"), str):
        records = parse_gosom_jsonl(body["raw_jsonl"], source_engine="gosom_import")
    elif isinstance(body.get("records"), list):
        records = parse_gosom_jsonl(json.dumps(body["records"]), source_engine="gosom_import")
    else:
        raise HTTPException(status_code=400, detail="Provide 'raw_jsonl' string or 'records' array.")

    return export_places_artifacts(
        records,
        output_dir=out_dir,
        project_name=project_name,
        query=query,
        workspace_root=root,
        session_id=str(body.get("session_id") or "default"),
    )


@router.post("/jobs")
async def post_scraper_job(request: Request, body: ScrapeJobRequest) -> dict[str, Any]:
    root = _ws_root(request)
    slug = sanitize_project_slug(body.get("project_name") if isinstance(body, dict) else (body.project_name or body.queries[0]))
    out_dir = _scraper_base(root) / slug

    if not body.async_job:
        return await run_maps_scrape(
            queries=body.queries,
            output_dir=out_dir,
            project_name=slug,
            workspace_root=root,
            lang=body.lang,
            extract_emails=body.extract_emails,
            concurrency=body.concurrency,
            max_results=body.max_results,
            geo=body.geo,
            prefer_docker=body.prefer_docker,
            session_id=body.session_id,
        )

    jm = JobManager.get_instance(root / ".hina" / "jobs.db")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    jm.storage.save_job(
        JobRecord(
            job_id=job_id,
            tool_name="maps_scraper_run",
            status=JobStatus.RUNNING,
            progress=10,
            message=f"Starting Maps Scraper ({len(body.queries)} query)...",
            parameters=body.model_dump(),
            output_paths=[str(out_dir / "leads.csv"), str(out_dir / "leads.jsonl")],
        )
    )

    async def _runner() -> None:
        try:
            await jm.report_progress(job_id, 25, f"Scraping '{body.queries[0]}'...")
            res = await run_maps_scrape(
                queries=body.queries,
                output_dir=out_dir,
                project_name=slug,
                workspace_root=root,
                lang=body.lang,
                extract_emails=body.extract_emails,
                concurrency=body.concurrency,
                max_results=body.max_results,
                geo=body.geo,
                prefer_docker=body.prefer_docker,
                session_id=body.session_id,
            )
            if res.get("ok"):
                await jm.report_progress(
                    job_id,
                    100,
                    f"Exported {res.get('count', 0)} leads cleanly",
                    status=JobStatus.SUCCEEDED,
                    output_paths=[res["csv_path"], res["jsonl_path"], res["summary_path"]],
                )
            else:
                err = str(res.get("error") or "Scrape failed")
                await jm.report_progress(job_id, 100, err, status=JobStatus.FAILED, error=err)
        except Exception as exc:
            await jm.report_progress(job_id, 100, f"Scraper error: {exc}", status=JobStatus.FAILED, error=str(exc))

    _ACTIVE_SCRAPER_TASKS[job_id] = asyncio.create_task(_runner())
    return {
        "ok": True,
        "status": "running",
        "job_id": job_id,
        "project": slug,
        "statusUrl": f"/v1/jobs/{job_id}",
        "eventsUrl": f"/v1/jobs/{job_id}/events",
    }


@router.get("/projects")
async def list_scraper_projects(request: Request) -> dict[str, Any]:
    root = _ws_root(request)
    base = _scraper_base(root)
    projects: list[dict[str, Any]] = []
    for pdir in sorted(base.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not pdir.is_dir():
            continue
        jsonl_file = pdir / "leads.jsonl"
        rows = []
        if jsonl_file.is_file():
            rows = parse_gosom_jsonl(jsonl_file.read_text(encoding="utf-8", errors="replace"))
        projects.append(
            {
                "project": pdir.name,
                "count": len(rows),
                "has_csv": (pdir / "leads.csv").is_file(),
                "has_jsonl": jsonl_file.is_file(),
                "preview": rows[:5],
            }
        )
    return {"ok": True, "projects": projects}


@router.get("/projects/{project_slug}/download/{filename}")
async def download_scraper_artifact(request: Request, project_slug: str, filename: str) -> FileResponse:
    root = _ws_root(request)
    clean_slug = sanitize_project_slug(project_slug)
    clean_name = Path(filename).name
    proj_dir = (_scraper_base(root) / clean_slug).resolve()
    target = (proj_dir / clean_name).resolve()
    if not target.is_relative_to(proj_dir) or not target.is_file():
        raise HTTPException(status_code=404, detail=f"Scraper file '{clean_name}' not found.")
    mime = "text/csv" if target.suffix == ".csv" else ("application/x-ndjson" if target.suffix == ".jsonl" else "text/markdown")
    return FileResponse(target, media_type=mime, filename=clean_name)
