"""Storage and workspace step endpoints for apps/web-v2 (ported from HINACODEX /api/local-db/*)."""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from ..config import Settings, get_settings
from ..errors import HinaaError
from ..routing_policy import resolve_user_facing_primary

_LOCK = threading.Lock()
_SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,60}$")
_MAX_PUBLISH_BYTES = 5 * 1024 * 1024


def _published_root() -> Path:
    data_dir = (os.getenv("DATA_DIR") or os.getenv("HINAA_DATA_DIR") or "").strip()
    base = Path(data_dir) if data_dir else (Path(__file__).resolve().parents[3] / "data")
    p = base / "published_sites"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _slugify_preview(title: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", (title or "hina-site").lower()).strip("-")[:36] or "hina-site"
    return f"{clean}-{uuid.uuid4().hex[:6]}"


def _publish_site_files(files: list[dict[str, Any]], *, title: str = "hina-site", slug: str = "") -> dict[str, Any]:
    """Persist a built website safely under `published_sites/<slug>/` for live `/p/<slug>/` hosting."""
    raw_slug = (slug or "").strip().lower()
    if raw_slug and not _SAFE_SLUG_RE.match(raw_slug):
        raw_slug = ""
    chosen = raw_slug or _slugify_preview(title)
    root = _published_root().resolve()
    site_dir = (root / chosen).resolve()
    try:
        site_dir.relative_to(root)
    except ValueError as exc:
        raise ValueError("Invalid preview slug.") from exc
    existing_idx = site_dir / "index.html"
    incoming_total = sum(len(str(f.get("content") or "").encode("utf-8")) for f in files[:60])
    if existing_idx.is_file() and existing_idx.stat().st_size > 1500 and incoming_total < 900:
        raise ValueError("Refusing to overwrite an existing full site with a tiny stub (<900 bytes).")
    site_dir.mkdir(parents=True, exist_ok=True)

    total_bytes = 0
    written = 0
    for f in files[:60]:
        raw_rel = str(f.get("path") or "").strip().replace("\\", "/")
        if not raw_rel or raw_rel.startswith("/") or ".." in raw_rel.split("/") or ":" in raw_rel:
            continue
        rel = raw_rel[2:] if raw_rel.startswith("./") else raw_rel
        if not rel or rel.startswith("/") or ".." in rel.split("/"):
            continue
        content = str(f.get("content") or "")
        enc = content.encode("utf-8")
        total_bytes += len(enc)
        if total_bytes > _MAX_PUBLISH_BYTES:
            raise ValueError("Published site exceeds 5 MB limit.")
        target = (site_dir / rel).resolve()
        try:
            target.relative_to(site_dir)
        except ValueError:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(enc)
        written += 1

    if written == 0:
        raise ValueError("No valid files to publish.")
    # Build public URL using API origin (routes straight to FastAPI /p/<slug>/ without needing extra Caddy SPA rules).
    pub_origin = (os.getenv("PUBLIC_API_URL") or os.getenv("HINAA_PUBLIC_API_URL") or "").strip().rstrip("/")
    rel_url = f"/p/{chosen}/"
    zip_rel = f"/api/v1/preview/{chosen}/download.zip"
    return {
        "ok": True,
        "slug": chosen,
        "url": rel_url,
        "liveUrl": f"{pub_origin}{rel_url}" if pub_origin else rel_url,
        "zipUrl": f"{pub_origin}{zip_rel}" if pub_origin else zip_rel,
        "bytes": total_bytes,
        "fileCount": written,
    }


def _storage_path(settings: Settings) -> Path:
    base = Path(os.environ.get("HINAA_WEB_V2_STORAGE_DIR") or Path(__file__).resolve().parents[3] / "data")
    base.mkdir(parents=True, exist_ok=True)
    return base / "web_v2_storage.json"


def _load_db(path: Path) -> dict[str, list[dict[str, Any]]]:
    empty: dict[str, list[dict[str, Any]]] = {
        "cinema_favorites": [],
        "cinema_presets": [],
        "canvas_runs": [],
    }
    if not path.exists():
        return empty
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return empty
        return {
            "cinema_favorites": list(raw.get("cinema_favorites") or []),
            "cinema_presets": list(raw.get("cinema_presets") or []),
            "canvas_runs": list(raw.get("canvas_runs") or []),
        }
    except Exception:
        return empty


def _save_db(path: Path, data: dict[str, list[dict[str, Any]]]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_json_obj(text: str) -> dict[str, Any]:
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    src = fenced.group(1) if fenced else text
    a = src.find("{")
    b = src.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("Model output did not contain a JSON object")
    parsed = json.loads(src[a : b + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Model output JSON was not an object")
    return parsed


def _is_complete_html(html: str) -> bool:
    """Reject truncated <style>-only blank documents that cut off before <body> or </html>."""
    s = (html or "").strip()
    return (
        len(s) >= 600
        and bool(re.search(r"<body[\s>]", s, re.I))
        and bool(re.search(r"</html>", s, re.I))
    )


def _extract_multifile_blocks(text: str) -> list[dict[str, str]]:
    """Parse multi-file <<<FILE: relative/path>>> ... <<<END>>> blocks (zero JSON escaping)."""
    files: list[dict[str, str]] = []
    seen: set[str] = set()
    for m in re.finditer(r"<<<\s*FILE\s*:\s*([^\r\n>]+?)\s*>>>\s*\r?\n([\s\S]*?)\r?\n<<<\s*END(?:\s+FILE)?\s*>>>", text, re.I):
        raw_rel = m.group(1).strip().replace("\\", "/")
        if not raw_rel or raw_rel.startswith("/") or ".." in raw_rel.split("/") or ":" in raw_rel or len(raw_rel) > 160:
            continue
        rel = raw_rel[2:] if raw_rel.startswith("./") else raw_rel
        if not rel or rel.startswith("/") or ".." in rel.split("/"):
            continue
        body = re.sub(r"^```[a-zA-Z0-9_-]*\s*\r?\n", "", m.group(2))
        body = re.sub(r"\r?\n```\s*$", "", body)
        if rel in seen:
            files = [f for f in files if f["path"] != rel]
        seen.add(rel)
        files.append({"path": rel, "content": body})
    return files


def _verify_generated_files(files: list[dict[str, Any]]) -> dict[str, Any]:
    """Fast static & syntax verification across multi-file TypeScript/Python/HTML/JSON outputs."""
    import ast

    issues: list[dict[str, str]] = []
    checked = 0
    secret_re = re.compile(r"\b(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b")
    for f in files[:40]:
        path = str(f.get("path") or "").strip()
        content = str(f.get("content") or "")
        if not path:
            continue
        checked += 1
        if secret_re.search(content):
            issues.append({"path": path, "kind": "secret", "message": "Potential hardcoded secret detected."})
        low = path.lower()
        if low.endswith(".py"):
            try:
                ast.parse(content, filename=path)
            except SyntaxError as exc:
                issues.append({"path": path, "kind": "syntax", "message": f"Python syntax error at line {exc.lineno}: {exc.msg}"})
        elif low.endswith(".json"):
            try:
                json.loads(content)
            except json.JSONDecodeError as exc:
                issues.append({"path": path, "kind": "syntax", "message": f"Invalid JSON at line {exc.lineno}: {exc.msg}"})
        elif low.endswith(".html") and not _is_complete_html(content):
            issues.append({"path": path, "kind": "html", "message": "Incomplete HTML (missing <body> or </html>)."})
        elif low.endswith((".ts", ".tsx", ".js", ".jsx", ".mjs")):
            # Fast brace/paren balance heuristic (ignoring strings/comments roughly)
            stripped = re.sub(r"//.*|/\*[\s\S]*?\*/", "", content)
            opens = stripped.count("{") - stripped.count("}")
            if abs(opens) > 0:
                issues.append({"path": path, "kind": "brace", "message": f"Unbalanced curly braces (delta={opens})."})
    return {"ok": len(issues) == 0, "checkedCount": checked, "issues": issues}


def _extract_build_result(text: str) -> dict[str, Any]:
    """Parse multi-file <<<FILE: ...>>>, raw <<<HTML>>>, fenced HTML, or Build Agent JSON.

    Rejects truncated partial HTML missing <body> or </html> so blank white
    drafts are never silently shipped to the live preview.
    """
    raw = re.sub(r"<think>[\s\S]*?</think>", "", (text or "").lstrip("\ufeff")).strip()

    # Multi-file repo path: <<<FILE: path/to/file>>> ... <<<END>>>
    mf = _extract_multifile_blocks(raw)
    if mf:
        check = _verify_generated_files(mf)
        total_lines = sum(f["content"].count("\n") + 1 for f in mf)
        summary = f"Built {len(mf)} files ({total_lines:,} lines)"
        if not check["ok"]:
            summary += f" · {len(check['issues'])} check warning(s)"
        return {
            "thought": f"Generated {len(mf)} project files cleanly.",
            "plan": [],
            "summary": summary,
            "files": mf,
            "verification": check,
            "done": check["ok"],
        }

    # Primary fast path: explicit <<<HTML ... HTML>>> raw block (zero JSON escaping!)
    marker_m = re.search(r"<<<\s*HTML\s*:?\s*([\s\S]*?)\s*(?:HTML\s*>>>|END\s*>>>|$)", raw, re.I)
    if marker_m:
        cand = re.sub(r"^```(?:html|htm)?\s*", "", marker_m.group(1).strip(), flags=re.I)
        cand = re.sub(r"\s*```$", "", cand).strip()
        if _is_complete_html(cand):
            return {
                "thought": "Built complete interactive index.html.",
                "plan": [],
                "summary": f"Built interactive index.html ({len(cand):,} chars)",
                "files": [{"path": "index.html", "content": cand}],
                "done": True,
            }
        if len(cand) >= 100 and re.search(r"<!doctype|<html", cand, re.I):
            raise ValueError(f"HTML truncated at {len(cand)} chars before <body>/</html>.")

    try:
        parsed = _extract_json_obj(raw)
        if isinstance(parsed.get("files"), list) and parsed["files"]:
            return parsed
        for k in ("html", "content", "code"):
            val = parsed.get(k)
            if isinstance(val, str) and re.search(r"<!doctype|<html|<body|<canvas|<script", val, re.I):
                return {
                    "thought": str(parsed.get("thought") or "Extracted HTML from model response."),
                    "plan": parsed.get("plan") if isinstance(parsed.get("plan"), list) else [],
                    "summary": str(parsed.get("summary") or "Built interactive web page"),
                    "files": [{"path": "index.html", "content": val}],
                    "done": True,
                }
        return parsed
    except Exception:
        pass

    # Fallback 1: fenced ```html ... ``` block (must contain <body> and </html>)
    html_fence = re.search(r"```(?:html|htm)\s*([\s\S]*?)(?:```|$)", raw, re.I)
    if html_fence:
        candidate = html_fence.group(1).strip()
        if _is_complete_html(candidate):
            return {
                "thought": "Salvaged complete HTML directly from fenced code block.",
                "plan": [],
                "summary": f"Built interactive index.html ({len(candidate):,} chars)",
                "files": [{"path": "index.html", "content": candidate}],
                "done": True,
            }

    # Fallback 2: bare <!doctype html>...</html> or <html>...</html> anywhere in output
    bare_html = re.search(r"(<!doctype\s+html[\s\S]*?</html>)", raw, re.I) or re.search(
        r"(<html[\s\S]*?</html>)", raw, re.I
    )
    if bare_html and _is_complete_html(bare_html.group(1)):
        candidate = bare_html.group(1).strip()
        return {
            "thought": "Salvaged raw HTML document directly from model output.",
            "plan": [],
            "summary": f"Built interactive index.html ({len(candidate):,} chars)",
            "files": [{"path": "index.html", "content": candidate}],
            "done": True,
        }

    # Fallback 3: escaped HTML inside a truncated JSON string
    esc_match = re.search(r'"content"\s*:\s*"(<!doctype[\s\S]+)', raw, re.I)
    if esc_match:
        chunk = esc_match.group(1)
        end_idx = chunk.rfind("</html>")
        if end_idx < 0:
            end_idx = chunk.rfind("<\\/html>")
        if end_idx > 100:
            snippet = chunk[: end_idx + 7]
            try:
                decoded = json.loads('"' + snippet.replace('"', '\\"') + '"')
            except Exception:
                decoded = snippet.replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"').replace("\\/", "/")
            return {
                "thought": "Salvaged index.html from truncated JSON response.",
                "plan": [],
                "summary": "Built interactive index.html (salvaged from JSON stream)",
                "files": [{"path": "index.html", "content": decoded}],
                "done": True,
            }

    raise ValueError("Model output did not contain a JSON object or valid HTML document")


class FavoriteIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    resource_id: str = Field(..., min_length=1, max_length=200)
    kind: Literal["transition", "title", "look", "stack", "stock"]


class PresetIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: Literal["title", "finish"]
    name: str = Field(..., min_length=1, max_length=80)
    data: Any


class CanvasRunCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    workflow: str = Field(default="Workflow", max_length=160)
    trigger: Literal["manual", "schedule"] = "manual"
    status: Literal["running", "success", "error", "cancelled"] = "running"
    steps: list[dict[str, Any]] = Field(default_factory=list)
    started_at: str | None = None


class CanvasRunPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: Literal["running", "success", "error", "cancelled"] | None = None
    steps: list[dict[str, Any]] | None = None
    finished_at: str | None = None


class BuildAgentStepIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    goal: str = Field(..., min_length=1, max_length=6000)
    files: list[dict[str, Any]] = Field(default_factory=list)
    plan: list[dict[str, Any]] = Field(default_factory=list)
    log: list[str] = Field(default_factory=list)
    console: list[str] = Field(default_factory=list)
    step: int = Field(default=1, ge=1, le=500)
    maxSteps: int = Field(default=8, ge=1, le=500)
    model: str | None = None


class WorkflowStepIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    prompt: str = Field(..., min_length=1, max_length=8000)
    input: str = Field(default="", max_length=24000)
    model: str | None = None


def create_web_v2_storage_router(settings: Settings | None = None) -> APIRouter:
    router = APIRouter(tags=["web-v2-storage"])
    active_settings = settings or get_settings()

    # ── Cinema Favorites ──────────────────────────────────────────────────────
    @router.get("/api/v1/storage/cinema/favorites")
    @router.get("/v1/storage/cinema/favorites")
    async def list_cinema_favorites(limit: int = Query(default=5000, ge=1, le=5000)) -> dict[str, Any]:
        path = _storage_path(active_settings)
        with _LOCK:
            items = _load_db(path)["cinema_favorites"][:limit]
        return {"items": items}

    @router.post("/api/v1/storage/cinema/favorites")
    @router.post("/v1/storage/cinema/favorites")
    async def upsert_cinema_favorite(body: FavoriteIn) -> dict[str, Any]:
        path = _storage_path(active_settings)
        with _LOCK:
            db = _load_db(path)
            favs = db["cinema_favorites"]
            existing = next((r for r in favs if r.get("resource_id") == body.resource_id), None)
            if existing is not None:
                existing["kind"] = body.kind
                item = existing
            else:
                item = {
                    "id": str(uuid.uuid4()),
                    "resource_id": body.resource_id,
                    "kind": body.kind,
                    "created_at": _now_iso(),
                }
                favs.insert(0, item)
            _save_db(path, db)
        return {"item": item}

    @router.delete("/api/v1/storage/cinema/favorites/{resource_id:path}")
    @router.delete("/v1/storage/cinema/favorites/{resource_id:path}")
    async def delete_cinema_favorite(resource_id: str) -> dict[str, Any]:
        path = _storage_path(active_settings)
        with _LOCK:
            db = _load_db(path)
            before = len(db["cinema_favorites"])
            db["cinema_favorites"] = [r for r in db["cinema_favorites"] if r.get("resource_id") != resource_id]
            _save_db(path, db)
        return {"ok": True, "deleted": before - len(db["cinema_favorites"])}

    # ── Cinema Presets ────────────────────────────────────────────────────────
    @router.get("/api/v1/storage/cinema/presets")
    @router.get("/v1/storage/cinema/presets")
    async def list_cinema_presets(limit: int = Query(default=500, ge=1, le=1000)) -> dict[str, Any]:
        path = _storage_path(active_settings)
        with _LOCK:
            items = sorted(
                _load_db(path)["cinema_presets"],
                key=lambda r: str(r.get("created_at") or ""),
                reverse=True,
            )[:limit]
        return {"items": items}

    @router.post("/api/v1/storage/cinema/presets")
    @router.post("/v1/storage/cinema/presets")
    async def create_cinema_preset(body: PresetIn) -> dict[str, Any]:
        encoded_size = len(json.dumps(body.data, ensure_ascii=False).encode("utf-8"))
        if encoded_size >= 20000:
            raise HTTPException(status_code=422, detail="Preset data exceeds 20KB limit.")
        path = _storage_path(active_settings)
        item = {
            "id": str(uuid.uuid4()),
            "kind": body.kind,
            "name": body.name.strip()[:80] or "Untitled preset",
            "data": body.data,
            "created_at": _now_iso(),
        }
        with _LOCK:
            db = _load_db(path)
            db["cinema_presets"].insert(0, item)
            _save_db(path, db)
        return {"item": item}

    @router.delete("/api/v1/storage/cinema/presets/{preset_id}")
    @router.delete("/v1/storage/cinema/presets/{preset_id}")
    async def delete_cinema_preset(preset_id: str) -> dict[str, Any]:
        path = _storage_path(active_settings)
        with _LOCK:
            db = _load_db(path)
            before = len(db["cinema_presets"])
            db["cinema_presets"] = [r for r in db["cinema_presets"] if r.get("id") != preset_id]
            _save_db(path, db)
        return {"ok": True, "deleted": before - len(db["cinema_presets"])}

    # ── Canvas Workflow Runs ──────────────────────────────────────────────────
    @router.get("/api/v1/storage/canvas/runs")
    @router.get("/v1/storage/canvas/runs")
    async def list_canvas_runs(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
        path = _storage_path(active_settings)
        with _LOCK:
            items = sorted(
                _load_db(path)["canvas_runs"],
                key=lambda r: str(r.get("started_at") or ""),
                reverse=True,
            )[:limit]
        return {"items": items}

    @router.post("/api/v1/storage/canvas/runs")
    @router.post("/v1/storage/canvas/runs")
    async def create_canvas_run(body: CanvasRunCreate) -> dict[str, Any]:
        path = _storage_path(active_settings)
        item = {
            "id": str(uuid.uuid4()),
            "workflow": body.workflow[:160],
            "trigger": body.trigger,
            "status": body.status,
            "steps": body.steps,
            "started_at": body.started_at or _now_iso(),
            "finished_at": None,
        }
        with _LOCK:
            db = _load_db(path)
            db["canvas_runs"].insert(0, item)
            db["canvas_runs"] = db["canvas_runs"][:100]
            _save_db(path, db)
        return {"item": item}

    @router.patch("/api/v1/storage/canvas/runs/{run_id}")
    @router.patch("/v1/storage/canvas/runs/{run_id}")
    async def update_canvas_run(run_id: str, body: CanvasRunPatch) -> dict[str, Any]:
        path = _storage_path(active_settings)
        with _LOCK:
            db = _load_db(path)
            hit = next((r for r in db["canvas_runs"] if r.get("id") == run_id), None)
            if hit is None:
                raise HTTPException(status_code=404, detail="Run not found")
            if body.status is not None:
                hit["status"] = body.status
            if body.steps is not None:
                hit["steps"] = body.steps
            if body.finished_at is not None:
                hit["finished_at"] = body.finished_at
            _save_db(path, db)
        return {"item": hit}

    @router.delete("/api/v1/storage/canvas/runs/{run_id}")
    @router.delete("/v1/storage/canvas/runs/{run_id}")
    async def delete_canvas_run(run_id: str) -> dict[str, Any]:
        path = _storage_path(active_settings)
        with _LOCK:
            db = _load_db(path)
            before = len(db["canvas_runs"])
            db["canvas_runs"] = [r for r in db["canvas_runs"] if r.get("id") != run_id]
            _save_db(path, db)
        return {"ok": True, "deleted": before - len(db["canvas_runs"])}

    # ── Single-engine adapters for Build Agent & Canvas Workflow AI steps ───────
    @router.post("/api/v1/preview/publish")
    @router.post("/v1/preview/publish")
    async def preview_publish(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        """Publish any HINA-built single-file or multi-file site to a real live `/p/<slug>/` URL."""
        raw_files = body.get("files") if isinstance(body.get("files"), list) else []
        html = str(body.get("html") or "")
        if not raw_files and html:
            raw_files = [{"path": "index.html", "content": html}]
        title = str(body.get("title") or "hina-site")[:80]
        slug = str(body.get("slug") or "")[:64]
        try:
            pub = _publish_site_files(raw_files, title=title, slug=slug)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if pub["liveUrl"].startswith("/"):
            origin = str(request.base_url).rstrip("/")
            pub["liveUrl"] = f"{origin}{pub['url']}"
            if str(pub.get("zipUrl") or "").startswith("/"):
                pub["zipUrl"] = f"{origin}{pub['zipUrl']}"
        return pub

    @router.get("/api/v1/preview/{slug}/download.zip")
    @router.get("/v1/preview/{slug}/download.zip")
    @router.get("/p/{slug}/download.zip")
    async def download_published_zip(slug: str) -> Response:
        """Stream a real downloadable ZIP archive of any HINA-published site."""
        clean_slug = (slug or "").strip().lower()
        if not _SAFE_SLUG_RE.match(clean_slug):
            raise HTTPException(status_code=404, detail="Published site not found.")
        root = _published_root().resolve()
        site_dir = (root / clean_slug).resolve()
        try:
            site_dir.relative_to(root)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail="Forbidden.") from exc
        if not site_dir.is_dir():
            raise HTTPException(status_code=404, detail="Published site not found.")
        buf = io.BytesIO()
        added = 0
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fp in sorted(site_dir.rglob("*")):
                if not fp.is_file() or fp.is_symlink():
                    continue
                rel = fp.relative_to(site_dir).as_posix()
                zf.write(fp, arcname=f"{clean_slug}/{rel}")
                added += 1
        if added == 0:
            raise HTTPException(status_code=404, detail="Published site is empty.")
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{clean_slug}.zip"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/p/{slug}")
    @router.get("/p/{slug}/")
    async def serve_published_index(slug: str) -> FileResponse:
        if not _SAFE_SLUG_RE.match((slug or "").lower()):
            raise HTTPException(status_code=404, detail="Preview not found.")
        root = _published_root().resolve()
        target = (root / slug.lower() / "index.html").resolve()
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail="Forbidden.") from exc
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Preview not found.")
        return FileResponse(
            path=target,
            media_type="text/html; charset=utf-8",
            headers={
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "sandbox allow-scripts allow-forms allow-same-origin allow-popups allow-modals; default-src 'self' https: data: blob: 'unsafe-inline' 'unsafe-eval'",
                "Cache-Control": "public, max-age=60",
            },
        )

    @router.get("/p/{slug}/{asset_path:path}")
    async def serve_published_asset(slug: str, asset_path: str) -> FileResponse:
        if not _SAFE_SLUG_RE.match((slug or "").lower()):
            raise HTTPException(status_code=404, detail="Preview not found.")
        clean_rel = (asset_path or "").replace("\\", "/")
        if not clean_rel or clean_rel.startswith("/") or ".." in clean_rel.split("/"):
            raise HTTPException(status_code=400, detail="Invalid asset path.")
        root = _published_root().resolve()
        site_dir = (root / slug.lower()).resolve()
        target = (site_dir / clean_rel).resolve()
        try:
            target.relative_to(site_dir)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail="Forbidden.") from exc
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Asset not found.")
        return FileResponse(
            path=target,
            headers={
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "public, max-age=300",
            },
        )

    @router.post("/api/v1/build/verify-files")
    @router.post("/v1/build/verify-files")
    async def build_verify_files(body: dict[str, Any]) -> dict[str, Any]:
        """Fast multi-file static & AST/JSON/HTML/secret verification."""
        files = body.get("files") if isinstance(body.get("files"), list) else []
        return _verify_generated_files(files)

    @router.post("/api/v1/build/agent-step")
    @router.post("/v1/build/agent-step")
    async def build_agent_step(request: Request, body: BuildAgentStepIn) -> dict[str, Any]:
        from ..services import ProviderRouter
        from .admin_router import resolve_customer_dedicated_key

        try:
            mode, resolved_model, _ = resolve_user_facing_primary(
                None,
                body.model,
                active_settings,
                lambda _m, _req: None,
            )
            llm = ProviderRouter(active_settings).llm(mode, resolved_model)
            # Route paid Google-signed-in customer onto their own dedicated encrypted key if assigned!
            ded_creds = resolve_customer_dedicated_key(request)
            if ded_creds and ded_creds[0]:
                from ..providers.openai_llm import OpenAILLMProvider

                ded_key, ded_base = ded_creds
                eff_base = ded_base or getattr(llm, "base_url", None) or "https://api.xkiro.com/v1"
                eff_model = str(resolved_model or getattr(llm, "model", None) or "openai/gpt-6.2-sol")
                llm = OpenAILLMProvider(ded_key, model=eff_model, base_url=eff_base)
            if not hasattr(llm, "complete_raw_agentic"):
                raise HinaaError("PROVIDER_UNAVAILABLE", "Active primary lacks completion adapter.", 503)

            budget = 80000
            file_blocks: list[str] = []
            for f in body.files[:16]:
                p = str(f.get("path") or "")[:60]
                c = str(f.get("content") or "")[: max(0, budget)]
                if p:
                    budget -= len(c)
                    file_blocks.append(f"--- {p} ---\n{c}")

            plan_txt = "\n".join(
                f"- [{'x' if p.get('done') else ' '}] {str(p.get('title') or '')[:80]}"
                for p in body.plan[:12]
            )
            log_txt = "\n".join(f"{i + 1}. {s[:300]}" for i, s in enumerate(body.log[-12:]))
            console_txt = "\n".join(line[:300] for line in body.console[-30:])

            from ..memory.auto_learn import format_lessons_block, record_auto_lesson
            from ..skills_registry import load_craft_skills_for_task

            if body.console:
                for line in body.console[-6:]:
                    txt = str(line or "").strip()
                    if any(tok in txt.lower() for tok in ("error", "typeerror", "referenceerror", "syntaxerror", "failed")):
                        record_auto_lesson(
                            topic="web-build-console",
                            failure_pattern=f"Build console error: {txt[:200]}",
                            fix_pattern="Fix runtime/syntax error cleanly before declaring done and verify zero console errors.",
                        )

            skills_block = load_craft_skills_for_task("build", query=body.goal, max_chars=5500)
            lessons_block = format_lessons_block(body.goal, k=4) + skills_block
            system_prompt = (
                "You are HINA Build Agent crafting an award-worthy, production-grade interactive web prototype "
                "(self-contained HTML5, modern CSS custom properties, and clean vanilla JS in entry file index.html). "
                "CRITICAL CRAFT & ARCHITECTURE RULES:\n"
                "1. Single-bundle multi-page support: when the brief asks for multiple pages (e.g. Home, Programmes, Admissions, Student Life, About, Contact), "
                "implement all pages inside index.html using accessible client-side route/view switching (URL hash routes like #home, #programmes, #admissions "
                "with sticky navigation, active nav state, mobile drawer/menu toggle, and internal CTA buttons like 'Explore Programmes' or 'How to Apply' that switch views smoothly).\n"
                "2. Real interactivity & honest state: implement working search/category/level filters, accordions/steppers, and client-side form validation "
                "with accessible inline error states. Every enquiry/contact/checkout/newsletter form MUST display a visible persistent badge reading "
                "'Demo prototype · saved locally in your browser (not emailed or sent to a live database)', save submissions via localStorage, and show a clear local-only confirmation banner (never fake server submission or invent official institutional claims).\n"
                "3. Mobile-first & accessible: use semantic landmarks (<header>, <nav>, <main>, <section>, <footer>), distinct editorial typography, >= 4.5:1 text contrast, "
                "visible :focus-visible outlines, subtle motion wrapped in @media (prefers-reduced-motion: no-preference), and explicit [Placeholder] badges wherever real photos, fees, deadlines, or accreditations belong.\n"
                "4. Self-contained reliability & STRICT CSS BUDGET: NEVER rely on cdn.tailwindcss.com, broken external image URLs, or alert(); draw crisp inline SVG/CSS editorial graphics. "
                "CRITICAL: Keep <style> COMPACT (<= 220 lines / <= 6,000 chars, zero repetitive gradients or huge unused rules) so you ALWAYS reach <body> within the first 25% of output and finish cleanly all the way to </body></html>! Target 18KB–30KB total.\n"
                "Fix console errors first, otherwise complete the entire build cleanly.\n"
                "OUTPUT FORMAT (STRICT — NEVER put huge HTML or code inside a JSON string!):\n"
                "- Single-file interactive site: wrap ONLY in:\n"
                "<<<HTML\n<!doctype html>\n<html lang=\"en\">...</html>\nHTML>>>\n"
                "- Multi-file React/TS/Python/SQL project (when asked for multi-file/full-stack/backend+frontend): emit each file cleanly as:\n"
                "<<<FILE: relative/path.tsx>>>\n...\n<<<END>>>\n"
                "Jump straight to <<<HTML or <<<FILE: with zero prose before it. Output COMPLETE finished code."
                + lessons_block
            )
            user_prompt = (
                f"GOAL:\n{body.goal}\n\nSTEP {body.step} of at most {body.maxSteps}.\n\n"
                f"PLAN:\n{plan_txt or '(none yet: write one)'}\n\n"
                f"PREVIOUS STEPS:\n{log_txt or '(none)'}\n\n"
                f"CONSOLE AFTER LAST RUN:\n{console_txt or '(no errors or warnings)'}\n\n"
                f"CURRENT FILES:\n\n{chr(10).join(file_blocks) or '(empty project)'}"
            )
            # Attempt 1 (tight 75s on non-sol models so slow thinking models fail over fast!)
            cur_name = str(resolved_model or getattr(llm, "model", "") or "").lower()
            first_timeout = 140.0 if "gpt-6.2-sol" in cur_name else 75.0
            first_err: Exception | None = None
            result: dict[str, Any] | None = None
            try:
                raw = await asyncio.wait_for(
                    llm.complete_raw_agentic(
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        max_tokens=24000,
                        reasoning_effort="low",
                    ),
                    timeout=first_timeout,
                )
                result = _extract_build_result(raw)
            except (ValueError, asyncio.TimeoutError) as err:
                first_err = err

            if result is None:
                # Smart model fallback: if attempt 1 timed out or truncated CSS, automatically fail over
                # to our proven fast reliable builder (openai/gpt-6.2-sol) with 140s headroom!
                retry_llm = llm
                fallback_used = False
                if "gpt-6.2-sol" not in cur_name and not ded_creds:
                    try:
                        fb_mode, fb_model, _ = resolve_user_facing_primary(
                            None, "openai/gpt-6.2-sol", active_settings, lambda _m, _req: None
                        )
                        cand_llm = ProviderRouter(active_settings).llm(fb_mode, fb_model)
                        if hasattr(cand_llm, "complete_raw_agentic"):
                            retry_llm = cand_llm
                            fallback_used = True
                    except Exception:
                        pass
                retry_prompt = (
                    f"Previous attempt failed: {first_err}\n"
                    f"Output ONE complete, clean, responsive HTML5 website for:\n{body.goal[:1800]}\n\n"
                    "STRICT SIZE BUDGET: <= 160 lines of CSS (~4,000 chars), clean semantic sections, inline SVG art, working JS filters/forms/hash routing. "
                    "Finish ALL the way to </body></html> within ~18,000 chars total.\n"
                    "Return ONLY:\n<<<HTML\n<!doctype html>\n<html lang=\"en\">...<body>...</body></html>\nHTML>>>\n"
                    "Zero prose, zero JSON wrapping."
                )
                repaired = await asyncio.wait_for(
                    retry_llm.complete_raw_agentic(
                        system_prompt=system_prompt,
                        user_prompt=retry_prompt,
                        max_tokens=20000,
                        reasoning_effort="low",
                    ),
                    timeout=140.0,
                )
                result = _extract_build_result(repaired)
                if fallback_used:
                    llm = retry_llm
            used_model = str(getattr(llm, "_observed_model", None) or getattr(llm, "model", None) or resolved_model or "")
            preview_info: dict[str, Any] | None = None
            gen_files = result.get("files") if isinstance(result, dict) else None
            if isinstance(gen_files, list) and any(str(f.get("path", "")).endswith(".html") for f in gen_files):
                try:
                    preview_info = _publish_site_files(gen_files, title=body.goal[:40])
                    if preview_info["liveUrl"].startswith("/"):
                        preview_info["liveUrl"] = f"{str(request.base_url).rstrip('/')}{preview_info['url']}"
                    result["previewUrl"] = preview_info["liveUrl"]
                    result["summary"] = f"{result.get('summary') or 'Built site'} · Live: {preview_info['liveUrl']}"
                except Exception:
                    preview_info = None
            return {
                "result": result,
                "model": used_model,
                "dedicatedKeyActive": bool(ded_creds),
                "previewUrl": preview_info["liveUrl"] if preview_info else "",
            }
        except HinaaError as exc:
            raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @router.post("/api/v1/workflow/step")
    @router.post("/v1/workflow/step")
    async def workflow_step(body: WorkflowStepIn) -> dict[str, Any]:
        from ..services import ProviderRouter

        try:
            mode, resolved_model, _ = resolve_user_facing_primary(
                None,
                body.model,
                active_settings,
                lambda _m, _req: None,
            )
            llm = ProviderRouter(active_settings).llm(mode, resolved_model)
            if not hasattr(llm, "complete_raw_agentic"):
                raise HinaaError("PROVIDER_UNAVAILABLE", "Active primary lacks completion adapter.", 503)

            system_prompt = (
                "You are one step inside an automated HINA workflow. "
                "Do exactly what the instruction asks with the given input. "
                "Reply with only the result: no preamble, no follow-up questions."
            )
            raw = await llm.complete_raw_agentic(
                system_prompt=system_prompt,
                user_prompt=f"INSTRUCTION:\n{body.prompt}\n\nINPUT:\n{body.input or '(none)'}",
                max_tokens=4000,
            )
            used_model = str(getattr(llm, "_observed_model", None) or getattr(llm, "model", None) or resolved_model or "")
            return {"result": raw.strip(), "model": used_model}
        except HinaaError as exc:
            raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    return router
