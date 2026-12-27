"""Single-user, loopback-only Chat film job API. No generic file or tool access."""
import asyncio
import json
import logging
import subprocess
import threading
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .planner import MODEL, analyze, direct, parse
from .export import render


def produce(prompt, source, folder, update, cancel, draft):
    start=time.monotonic()
    update("Sampling reference frames" if source else "Checking the brief")
    parse(prompt)
    try:
        features=analyze(source) if source else None
    except subprocess.CalledProcessError as exc:
        raise ValueError("Cannot decode this reference. Attach a readable local MP4.") from exc
    if cancel.is_set():
        return
    update("Planning three shots with local Spark")
    plan=direct(prompt,features,cancel)
    plan["planning_seconds"]=round(time.monotonic()-start,2)
    if cancel.is_set():
        return
    (folder/"plan.json").write_text(json.dumps(plan,indent=2),encoding="utf8")
    update("Preparing artwork and sound")
    result=render(plan,folder,update,cancel,draft)
    result.update(seconds=round(time.monotonic()-start,2),model=MODEL,setting=plan["setting"],
                  captions=plan["captions"],reference=features)
    if not cancel.is_set():
        (folder/"verified.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    return result


def film_router(root: Path):
    router=APIRouter(prefix="/api/local-film")
    jobs={}

    def lookup(key):
        if key not in jobs:
            raise HTTPException(404,"Unknown or expired local film")
        return jobs[key]

    async def worker(job, prompt, source, directory, draft):
        def update(text):
            job["progress"]=text
        try:
            result=await asyncio.to_thread(produce,prompt,source,directory,update,job["stop"],draft)
            if not job["stop"].is_set():
                job.update(status="completed",progress="Verified",output=result)
        except Exception as exc:
            if not job["stop"].is_set():
                logging.exception("Film failed")
                detail=str(exc) if isinstance(exc,(ValueError,TimeoutError)) else type(exc).__name__
                job.update(status="error",progress=f"{job['progress']} failed. {detail[:240]}")
        finally:
            if job["stop"].is_set():
                job.update(status="cancelled",progress="Stopped")
            if source:
                source.unlink(missing_ok=True)  # job-owned temporary upload only

    @router.post("")
    async def submit(request: Request, prompt:str=Form(...,min_length=3,max_length=600),
                     reference:UploadFile|None=File(None), draft:bool=Form(False)):
        if any(j["status"]=="running" for j in jobs.values()):
            raise HTTPException(409,"A local film is already running.")
        try:
            parse(prompt)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
        key=uuid.uuid4().hex
        folder=root/key
        folder.mkdir(parents=True)
        source=None
        job=jobs[key]=dict(status="running",progress="Reading brief",stop=threading.Event())
        try:
            if reference:
                if not (reference.filename or "").lower().endswith(".mp4"):
                    raise HTTPException(422,"Attach one MP4 for style analysis.")
                source=folder/"source.mp4"
                with source.open("xb") as dest:
                    while chunk:=await reference.read(1024*1024):
                        if dest.tell()+len(chunk)>200*1024**2:
                            raise HTTPException(413,"Reference exceeds 200 MiB.")
                        dest.write(chunk)
            if await request.is_disconnected():
                raise HTTPException(499,"Upload interrupted")
            job["task"]=asyncio.create_task(worker(job,prompt,source,folder,draft))
            return {"id":key}
        except BaseException:
            if source:
                source.unlink(missing_ok=True)
            del jobs[key]
            raise

    @router.get("/{key}")
    def status(key:str):
        job=lookup(key)
        return {k:v for k,v in job.items() if k in ("progress","status","output")}

    @router.post("/{key}/stop")
    def stop(key:str):
        job=lookup(key)
        if job["status"]=="running":
            job["stop"].set()
        return {"requested":job["stop"].is_set()}

    @router.get("/{key}/{name}")
    def download(key:str,name:str):
        if name not in ("film.mp4","captions.srt") or len(key)!=32 or not key.isalnum():
            raise HTTPException(404)
        folder=root/key
        if not (folder/"verified.json").is_file() or not (folder/name).is_file():
            raise HTTPException(404,"No verified export")
        return FileResponse(folder/name,filename=name,content_disposition_type="inline" if name=="film.mp4" else "attachment")

    return router
