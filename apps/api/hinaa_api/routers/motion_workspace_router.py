"""Stage M REST/SSE endpoints for Remotion Motion Code Mode."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..config import Settings, get_settings
from ..errors import HinaaError
from ..motion_code_mode.orchestrator import run_motion_code_job
from ..motion_code_mode.workspace import resolve_job_dir


class MotionCodeModeRunIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    brief: str = Field(..., min_length=1, max_length=8000)
    job_id: str | None = None
    audio_path: str | None = None
    lyrics: str | list[dict[str, Any]] | None = None
    width: int = Field(default=1080, ge=320, le=3840)
    height: int = Field(default=1920, ge=320, le=3840)
    fps: int = Field(default=60, ge=24, le=60)
    duration: float = Field(default=15.0, ge=2.0, le=60.0)
    model: str | None = None


def create_motion_workspace_router(settings: Settings | None = None) -> APIRouter:
    router = APIRouter(tags=["motion-code-mode"])
    active_settings = settings or get_settings()

    @router.post("/api/v1/motion/code-mode/run")
    @router.post("/v1/motion/code-mode/run")
    async def run_code_mode(body: MotionCodeModeRunIn) -> StreamingResponse:
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def _sink(ev_type: str, payload: dict[str, Any]) -> None:
            await queue.put({"type": ev_type, "payload": payload})

        async def _driver() -> None:
            try:
                receipt = await run_motion_code_job(
                    job_id=body.job_id,
                    brief=body.brief,
                    audio_path=body.audio_path,
                    lyrics=body.lyrics,
                    width=body.width,
                    height=body.height,
                    fps=body.fps,
                    duration=body.duration,
                    model=body.model,
                    event_sink=_sink,
                    settings=active_settings,
                )
                await queue.put({"type": "done", "receipt": receipt})
            except HinaaError as exc:
                await queue.put({"type": "error", "code": exc.code, "message": exc.message})
            except Exception as exc:
                await queue.put({"type": "error", "code": "STAGE_M_ERROR", "message": str(exc)})
            finally:
                await queue.put(None)

        async def _sse():
            task = asyncio.create_task(_driver())
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
            finally:
                if not task.done():
                    task.cancel()

        return StreamingResponse(_sse(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @router.get("/api/v1/motion/code-mode/jobs/{job_id}/receipt")
    @router.get("/v1/motion/code-mode/jobs/{job_id}/receipt")
    def get_job_receipt(job_id: str) -> dict[str, Any]:
        try:
            job_dir = resolve_job_dir(job_id)
        except HinaaError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        fp = job_dir / "out" / "receipt.json"
        if not fp.is_file():
            raise HTTPException(status_code=404, detail="Receipt not found")
        return json.loads(fp.read_text(encoding="utf-8"))

    @router.get("/api/v1/motion/code-mode/jobs/{job_id}/video")
    @router.get("/v1/motion/code-mode/jobs/{job_id}/video")
    def get_job_video(job_id: str) -> FileResponse:
        try:
            job_dir = resolve_job_dir(job_id)
        except HinaaError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        fp = job_dir / "out" / "final.mp4"
        if not fp.is_file():
            raise HTTPException(status_code=404, detail="Final video not found")
        return FileResponse(str(fp), media_type="video/mp4", filename=f"{job_id}_final.mp4")

    return router
