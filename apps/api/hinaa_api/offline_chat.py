"""Opt-in local Chat application. Serve the web-v2 build on the same loopback origin."""
import os
from pathlib import Path
import asyncio

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .creative.local_film.api import film_router
from .creative.local_film.planner import MODEL,model_files


def create_app():
    root=Path(os.environ["HINAA_DATA_DIR"]).resolve()
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost","testserver"])

    @app.middleware("http")
    async def local_only(request:Request,call_next):
        if not request.client or request.client.host not in ("127.0.0.1","::1","testclient"):
            return JSONResponse({"detail":"Loopback only"},403)
        if request.method!="GET" and (request.headers.get("x-hina-film")!="1" or
                request.headers.get("origin",str(request.base_url).rstrip("/"))!=str(request.base_url).rstrip("/")):
            return JSONResponse({"detail":"Local Chat requests only"},403)
        if request.method=="POST" and (not request.headers.get("content-length","").isdigit()
                                       or int(request.headers["content-length"])>201*1024**2):
            return JSONResponse({"detail":"Use a file below 200 MiB."},413)
        response=await call_next(request)
        response.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; worker-src 'self' blob:; frame-ancestors 'none'"
        return response

    @app.get("/api/health")
    def health():
        return dict(status="ok",profile="offline-film")

    @app.get("/api/v1/providers")
    def providers():
        try:
            model_files()
        except (OSError,ValueError):
            return []
        return [dict(id="offline-film",state="ready",capabilities=["llm","primary","default-model:"+MODEL,"model:"+MODEL])]

    @app.get("/api/v1/conversations")
    def conversations():
        return []  # This profile uses web-v2 browser history exclusively.

    app.include_router(film_router(root/"films"))
    if os.environ.get("HINAA_FILM_WEB"):
        app.mount("/",StaticFiles(directory=os.environ["HINAA_FILM_WEB"],html=True))
    return app
