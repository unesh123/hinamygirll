"""HINA's tools. Each one returns a receipt: {"ok": bool, ...}. HINA may only claim
success when ok is True; the UI shows every receipt."""
from __future__ import annotations

import asyncio
import html
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from .config import Settings
from .memory import Store

MAX_RESULT_CHARS = 12000
UA = "Mozilla/5.0 (HINA Core; +https://github.com/unesh123/hinamygirll)"

Handler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Handler

    def schema(self) -> dict[str, Any]:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


def _obj(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def _clip(text: str, limit: int = MAX_RESULT_CHARS) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n...[cut, {len(text) - limit} more chars]"


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|svg|head)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|section|article)>", "\n", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    raw = html.unescape(raw)
    raw = re.sub(r"[ \t\r\f\v]+", " ", raw)
    raw = re.sub(r"\n\s*\n+", "\n\n", raw)
    return raw.strip()


class Toolbox:
    def __init__(self, settings: Settings, store: Store, transport: httpx.AsyncBaseTransport | None = None):
        self.s = settings
        self.store = store
        self.transport = transport
        self.tools: dict[str, Tool] = {}
        self._register()

    # ---- plumbing -------------------------------------------------------
    def _http(self, **kw: Any) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=25, follow_redirects=True, transport=self.transport, headers={"User-Agent": UA}, **kw)

    def add(self, name: str, description: str, parameters: dict[str, Any], handler: Handler) -> None:
        self.tools[name] = Tool(name, description, parameters, handler)

    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self.tools.values()]

    async def run(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        tool = self.tools.get(name)
        if not tool:
            return {"ok": False, "error": f"unknown tool '{name}'"}
        started = time.monotonic()
        try:
            result = await tool.handler(args)
        except Exception as exc:  # every failure becomes an honest receipt
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        result.setdefault("ok", False)
        result["ms"] = round((time.monotonic() - started) * 1000)
        return result

    def _safe_path(self, rel: str) -> Path:
        root = self.s.workspace.resolve()
        target = (root / rel.lstrip("/\\")).resolve()
        if target != root and root not in target.parents:
            raise PermissionError("path is outside HINA's workspace")
        return target

    # ---- registry -------------------------------------------------------
    def _register(self) -> None:
        self.add("web_search", "Search the web. Use for anything current, factual or that you're not sure of.",
                 _obj({"query": {"type": "string"}, "max_results": {"type": "integer", "minimum": 1, "maximum": 10}}, ["query"]), self.web_search)
        self.add("fetch_url", "Read a web page and return its text. Use after web_search to read a source properly.",
                 _obj({"url": {"type": "string"}}, ["url"]), self.fetch_url)
        self.add("remember", "Save a lasting fact about the user or a standing instruction, so you know it in every future chat.",
                 _obj({"fact": {"type": "string", "description": "One short self-contained sentence."}}, ["fact"]), self.remember)
        self.add("update_memory", "Correct a saved memory by id when it changed.",
                 _obj({"id": {"type": "string"}, "fact": {"type": "string"}}, ["id", "fact"]), self.update_memory)
        self.add("forget", "Delete a saved memory by id when the user asks or it's wrong.",
                 _obj({"id": {"type": "string"}}, ["id"]), self.forget)
        self.add("list_files", "List files in your workspace folder.",
                 _obj({"path": {"type": "string", "description": "Folder inside the workspace, default root."}}, []), self.list_files)
        self.add("read_file", "Read a text file from your workspace.",
                 _obj({"path": {"type": "string"}}, ["path"]), self.read_file)
        self.add("write_file", "Create or overwrite a text file in your workspace.",
                 _obj({"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]), self.write_file)
        if self.s.allow_code:
            self.add("run_python", "Run Python 3 code and get stdout/stderr. Use for math, data, checking your own work. Working dir is your workspace. Print what you need.",
                     _obj({"code": {"type": "string"}}, ["code"]), self.run_python)
        self.add("github", "Read from GitHub's REST API (GET only): repos, files, issues, PRs, commits. Example path: /repos/unesh123/hinamygirll/issues",
                 _obj({"path": {"type": "string"}}, ["path"]), self.github)

    # ---- web ------------------------------------------------------------
    async def web_search(self, a: dict[str, Any]) -> dict[str, Any]:
        query = str(a.get("query", "")).strip()
        n = int(a.get("max_results") or 6)
        if not query:
            return {"ok": False, "error": "empty query"}
        errors = []
        if self.s.exa_api_key:
            exa = await self._exa_search(query, n)
            if exa["ok"]:
                return exa
            errors.append(exa["error"])
        free = await self._ddg_search(query, n)
        if not free["ok"] and errors:
            free["error"] = "; ".join([*errors, free["error"]])
        return free

    async def _exa_search(self, query: str, n: int) -> dict[str, Any]:
        async with self._http() as client:
            res = await client.post(
                "https://api.exa.ai/search",
                headers={"x-api-key": self.s.exa_api_key, "Content-Type": "application/json"},
                json={"query": query, "numResults": n, "contents": {"highlights": True}},
            )
        if res.status_code != 200:
            return {"ok": False, "error": f"Exa HTTP {res.status_code}: {res.text[:200]}"}
        results = [
            {"title": r.get("title") or "", "url": r.get("url"), "published": r.get("publishedDate"),
             "snippet": " … ".join(r.get("highlights") or [])[:600]}
            for r in res.json().get("results", []) if r.get("url")
        ]
        if not results:
            return {"ok": False, "error": "Exa returned no results"}
        return {"ok": True, "engine": "exa", "query": query, "results": results}

    async def _ddg_search(self, query: str, n: int) -> dict[str, Any]:
        async with self._http() as client:
            res = await client.post("https://html.duckduckgo.com/html/", data={"q": query})
        if res.status_code != 200:
            return {"ok": False, "error": f"free search blocked (DuckDuckGo HTTP {res.status_code}). Add EXA_API_KEY for reliable search."}
        results = []
        for m in re.finditer(r'(?s)<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?(?:class="result__snippet"[^>]*>(.*?)</a>)?', res.text):
            href = html.unescape(m.group(1))
            if "uddg=" in href:
                href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
            if "duckduckgo.com/y.js" in href:
                continue  # ads
            results.append({"title": html_to_text(m.group(2)), "url": href, "snippet": html_to_text(m.group(3) or "")})
            if len(results) >= n:
                break
        if not results:
            return {"ok": False, "error": "no results (free search may be blocking requests). Add EXA_API_KEY for reliable search.", "query": query}
        return {"ok": True, "engine": "duckduckgo", "query": query, "results": results}

    async def fetch_url(self, a: dict[str, Any]) -> dict[str, Any]:
        url = str(a.get("url", "")).strip()
        if not re.match(r"^https?://", url):
            return {"ok": False, "error": "url must start with http:// or https://"}
        async with self._http() as client:
            res = await client.get(url)
        ctype = res.headers.get("content-type", "")
        if res.status_code >= 400:
            return {"ok": False, "error": f"HTTP {res.status_code}", "url": str(res.url)}
        text = html_to_text(res.text) if "html" in ctype or res.text.lstrip().startswith("<") else res.text
        return {"ok": True, "url": str(res.url), "status": res.status_code, "text": _clip(text)}

    # ---- memory ---------------------------------------------------------
    async def remember(self, a: dict[str, Any]) -> dict[str, Any]:
        saved = self.store.remember(str(a.get("fact", "")))
        return {"ok": True, **saved}

    async def update_memory(self, a: dict[str, Any]) -> dict[str, Any]:
        ok = self.store.update_memory(str(a.get("id", "")), str(a.get("fact", "")))
        return {"ok": ok, **({} if ok else {"error": "no memory with that id"})}

    async def forget(self, a: dict[str, Any]) -> dict[str, Any]:
        ok = self.store.forget(str(a.get("id", "")))
        return {"ok": ok, **({} if ok else {"error": "no memory with that id"})}

    # ---- files ----------------------------------------------------------
    async def list_files(self, a: dict[str, Any]) -> dict[str, Any]:
        folder = self._safe_path(str(a.get("path") or ""))
        if not folder.exists():
            return {"ok": False, "error": "folder doesn't exist"}
        root = self.s.workspace.resolve()
        items = []
        for p in sorted(folder.rglob("*"))[:500]:
            if p.is_file():
                items.append({"path": str(p.relative_to(root)).replace("\\", "/"), "bytes": p.stat().st_size})
        return {"ok": True, "files": items}

    async def read_file(self, a: dict[str, Any]) -> dict[str, Any]:
        p = self._safe_path(str(a.get("path", "")))
        if not p.is_file():
            return {"ok": False, "error": "file not found"}
        return {"ok": True, "path": a["path"], "content": _clip(p.read_text(encoding="utf-8", errors="replace"))}

    async def write_file(self, a: dict[str, Any]) -> dict[str, Any]:
        p = self._safe_path(str(a.get("path", "")))
        content = str(a.get("content", ""))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        written = p.read_text(encoding="utf-8")  # verify, don't assume
        return {"ok": written == content, "path": a["path"], "bytes": len(content.encode("utf-8"))}

    # ---- code -----------------------------------------------------------
    async def run_python(self, a: dict[str, Any]) -> dict[str, Any]:
        code = str(a.get("code", ""))
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-c", code, cwd=str(self.s.workspace),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=self.s.code_timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return {"ok": False, "error": f"timed out after {self.s.code_timeout}s"}
        return {
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "stdout": _clip(out.decode("utf-8", "replace"), 8000),
            "stderr": _clip(err.decode("utf-8", "replace"), 4000),
        }

    # ---- github ---------------------------------------------------------
    async def github(self, a: dict[str, Any]) -> dict[str, Any]:
        path = "/" + str(a.get("path", "")).lstrip("/")
        if path.startswith("/https:"):
            return {"ok": False, "error": "pass the API path only, like /repos/owner/name"}
        headers = {"Accept": "application/vnd.github+json"}
        if self.s.github_token:
            headers["Authorization"] = f"Bearer {self.s.github_token}"
        async with self._http() as client:
            res = await client.get("https://api.github.com" + path, headers=headers)
        body: Any
        try:
            body = res.json()
        except json.JSONDecodeError:
            body = res.text
        if res.status_code >= 400:
            return {"ok": False, "error": f"HTTP {res.status_code}", "body": _clip(json.dumps(body), 1500)}
        return {"ok": True, "status": res.status_code, "data": _clip(json.dumps(body, ensure_ascii=False))}
