"""Owner-scoped canonical snapshots and resumable event streams."""

import asyncio
from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from ..errors import HinaaError
from .contracts import Budget, RunStatus, TERMINAL


class CreateRun(BaseModel):
    goal: str = Field(min_length=1, max_length=200000)
    budget: Budget = Field(default_factory=Budget)
    parentRunId: str | None = None


def create_router(store, auth_dependency):
    router = APIRouter(tags=["runs"])

    def owner(auth):
        if auth is None:
            raise HinaaError("AUTH_REQUIRED", "Authentication required.", 401)
        return auth.user_id

    @router.post("/v1/runs", status_code=201)
    async def create(body: CreateRun, auth=Depends(auth_dependency)):
        uid = owner(auth)
        run_id = store.create(uid, body.goal, budget=body.budget, parent=body.parentRunId)
        store.append(uid, run_id, "run.started", {"status": "queued"})
        return store.get(uid, run_id)

    @router.get("/v1/runs/{run_id}")
    async def get_run(run_id: str, auth=Depends(auth_dependency)):
        return store.get(owner(auth), run_id)

    @router.get("/v1/runs/{run_id}/events")
    async def events(
        request: Request,
        run_id: str,
        after: int = Query(0, ge=0),
        follow: bool = True,
        last_event_id: str | None = Header(None),
        auth=Depends(auth_dependency),
    ):
        uid = owner(auth)
        store.get(uid, run_id)  # Plain typed 404 before SSE headers.
        if not store.verify_chain(uid, run_id):
            raise HinaaError(
                "RUN_EVENT_CHAIN_INVALID", "Run event hash chain failed verification.", 409
            )
        if last_event_id:
            try:
                after = max(after, int(last_event_id))
            except ValueError:
                raise HinaaError(
                    "INVALID_EVENT_CURSOR", "Event cursor must be a sequence number.", 422
                )

        async def generate():
            cursor = after
            while True:
                rows = store.events(uid, run_id, cursor)
                for event in rows:
                    cursor = event.seq
                    yield f"id: {event.seq}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"
                if not follow or RunStatus(store.get(uid, run_id)["status"]) in TERMINAL:
                    if len(rows) == 1000:
                        continue
                    yield "event: end\ndata: [DONE]\n\n"
                    return
                if await request.is_disconnected():
                    return
                yield ": keepalive\n\n"
                await asyncio.sleep(0.2)

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return router
