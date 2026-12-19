"""HINA Core HTTP server. Run: python -m hina  (from the core/ folder)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from .agent import Agent
from .config import Settings, settings as default_settings
from .llm import LLMError, XKiroClient
from .memory import Store
from .tools import Toolbox

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class ChatIn(BaseModel):
    message: str
    conversation_id: str | None = None
    mode: str = "fast"


class MemoryIn(BaseModel):
    fact: str


class TtsIn(BaseModel):
    text: str


def create_app(settings: Settings | None = None, llm: XKiroClient | None = None, toolbox: Toolbox | None = None) -> FastAPI:
    s = settings or default_settings
    s.ensure_dirs()
    store = Store(s.db_path)
    client = llm or XKiroClient(s.xkiro_api_key, s.xkiro_base_url)
    tools = toolbox or Toolbox(s, store)
    agent = Agent(s, store, client, tools)
    app = FastAPI(title="HINA Core")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        out: dict[str, Any] = {
            "model_fast": s.model_fast or None,
            "model_deep": s.model_deep or None,
            "key_set": bool(s.xkiro_api_key),
            "tools": list(tools.tools),
            "voice": bool(s.elevenlabs_api_key and s.elevenlabs_voice_id),
        }
        return out

    @app.get("/api/models")
    async def models() -> dict[str, Any]:
        try:
            return {"models": await client.list_models()}
        except LLMError as exc:
            raise HTTPException(502, str(exc)) from exc

    @app.post("/api/chat")
    async def chat(body: ChatIn) -> StreamingResponse:
        text = body.message.strip()
        if not text:
            raise HTTPException(400, "message is empty")
        cid = body.conversation_id
        if not cid or not store.conversation_exists(cid):
            cid = store.new_conversation(text[:60])
        mode = "deep" if body.mode == "deep" else "fast"

        async def events():
            yield f"data: {json.dumps({'type': 'conversation', 'id': cid})}\n\n"
            async for event in agent.run(cid, text, mode):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/conversations")
    def conversations() -> list[dict[str, Any]]:
        return store.conversations()

    @app.get("/api/conversations/{cid}")
    def conversation(cid: str) -> dict[str, Any]:
        if not store.conversation_exists(cid):
            raise HTTPException(404, "not found")
        return {"id": cid, "messages": store.messages(cid)}

    @app.delete("/api/conversations/{cid}")
    def delete_conversation(cid: str) -> dict[str, bool]:
        return {"deleted": store.delete_conversation(cid)}

    @app.get("/api/memories")
    def memories() -> list[dict[str, Any]]:
        return store.memories()

    @app.post("/api/memories")
    def add_memory(body: MemoryIn) -> dict[str, Any]:
        return store.remember(body.fact)

    @app.delete("/api/memories/{mid}")
    def delete_memory(mid: str) -> dict[str, bool]:
        return {"deleted": store.forget(mid)}

    @app.post("/api/tts")
    async def tts(body: TtsIn) -> Response:
        if not (s.elevenlabs_api_key and s.elevenlabs_voice_id):
            raise HTTPException(503, "Voice is off: set ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID in core/.env")
        async with httpx.AsyncClient(timeout=60) as http:
            res = await http.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{s.elevenlabs_voice_id}",
                headers={"xi-api-key": s.elevenlabs_api_key, "Accept": "audio/mpeg"},
                json={"text": body.text[:2500], "model_id": "eleven_multilingual_v2"},
            )
        if res.status_code != 200:
            raise HTTPException(502, f"ElevenLabs error {res.status_code}: {res.text[:200]}")
        return Response(res.content, media_type="audio/mpeg")

    return app
