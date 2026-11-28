from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from .manager import JobManager

router = APIRouter(tags=["jobs"])


@router.get("/v1/jobs/{job_id}")
async def get_job_status(job_id: str) -> dict[str, Any]:
    manager = JobManager.get_instance()
    job = manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.model_dump()


@router.get("/v1/jobs/{job_id}/events")
async def stream_job_events(
    job_id: str,
    request: Request,
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    from_id: int | None = Query(None, alias="from_id"),
) -> StreamingResponse:
    manager = JobManager.get_instance()
    job = manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    parsed_last_id: int | None = None
    if from_id is not None:
        parsed_last_id = from_id
    elif last_event_id and last_event_id.isdigit():
        parsed_last_id = int(last_event_id)

    stream = manager.stream_job_events(job_id, last_event_id=parsed_last_id)
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/v1/jobs/{job_id}/cancel")
async def cancel_job(job_id: str) -> dict[str, Any]:
    manager = JobManager.get_instance()
    job = manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    cancelled = await manager.cancel_job(job_id)
    return {
        "job_id": job_id,
        "cancelled": cancelled,
        "status": (manager.get_job(job_id) or job).status.value,
    }


@router.post("/v1/jobs/{job_id}/retry")
async def retry_job(job_id: str) -> dict[str, Any]:
    manager = JobManager.get_instance()
    job = manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    new_job = await manager.retry_job(job_id)
    if not new_job:
        raise HTTPException(status_code=400, detail="Cannot retry this job")

    return new_job.model_dump()
