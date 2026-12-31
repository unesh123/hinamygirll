"""Isolated internal HTTP sandbox runner for HINA multi-file builds & tests.

Runs inside a dedicated unprivileged container with ZERO API keys (`env_file`
is NOT mounted into this container), `cap_drop: ALL`, `no-new-privileges:true`,
strict command allowlist, hard timeout, and output size caps.

Capabilities:
- Persistent per-project workspaces under `SANDBOX_WORKSPACES_DIR` when `project_id` is provided
  (preserves `node_modules`, `.venv`, and git history across incremental edits).
- Ephemeral `mkdtemp` mode when `project_id` is omitted (backwards compatible).
- Safe `git` subcommand guard (blocks destructive force-pushes or remote escapes).
- Canonical `X-Sandbox-Token` authentication header (via `hmac.compare_digest`).

Endpoints:
- GET  /health
- POST /sync         {"project_id": "...", "files": [...], "delete": [...]}
- POST /reset        {"project_id": "..."}
- POST /exec         {"project_id"?: "...", "files": [...], "cmd": [...], "timeout": 60}
- POST /exec/stream  SSE stream of {"type": "stdout"|"stderr"|"done"|"error", ...}
"""

from __future__ import annotations

import hmac
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PORT = int(os.environ.get("SANDBOX_PORT", "8090"))
SECRET = (os.environ.get("SANDBOX_SECRET") or "").strip()
WORKSPACES_ROOT = Path(
    os.environ.get("SANDBOX_WORKSPACES_DIR", "/tmp/hina-sandbox-workspaces")
).resolve()

ALLOWED_BINS = frozenset({
    "node", "npm", "npx", "tsc", "vite", "esbuild", "python3", "python", "pytest",
    "git", "ls", "pwd", "find", "cat", "head", "tail", "grep", "wc", "echo",
})
_BLOCKED_GIT_SUBCOMMANDS = frozenset({"credential", "daemon", "instaweb", "http-backend"})
_BLOCKED_GIT_ARGS = frozenset({"--force", "-f", "--mirror", "--all"})
_PROJECT_ID_RE = re.compile(r"[^A-Za-z0-9_.-]+")

# Persistent mode supports larger real full-stack repos (no 120-file / 8MB ceiling).
MAX_SYNC_FILES_PER_REQ = 500
MAX_FILE_BYTES = 2 * 1024 * 1024        # 2 MiB per file
MAX_REQ_BYTES = 32 * 1024 * 1024        # 32 MiB per sync/exec request
MAX_OUTPUT_CHARS = 64_000
MAX_TIMEOUT_SEC = 180

_SAFE_ENV = {
    "PATH": os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"),
    "HOME": "/tmp/hina-sandbox-home",
    "NODE_ENV": "development",
    "CI": "1",
    "NO_COLOR": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_AUTHOR_NAME": "HINA Agent",
    "GIT_AUTHOR_EMAIL": "agent@hina.local",
    "GIT_COMMITTER_NAME": "HINA Agent",
    "GIT_COMMITTER_EMAIL": "agent@hina.local",
    **{k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ},
}


def _safe_project_id(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    cleaned = _PROJECT_ID_RE.sub("_", raw.strip()).strip("._")[:80]
    if not cleaned or cleaned in {".", ".."}:
        return None
    return cleaned


def _project_workspace(project_id: str) -> Path:
    WORKSPACES_ROOT.mkdir(parents=True, exist_ok=True)
    ws = (WORKSPACES_ROOT / project_id).resolve()
    try:
        ws.relative_to(WORKSPACES_ROOT)
    except ValueError as exc:
        raise ValueError("Invalid project_id path escape.") from exc
    ws.mkdir(parents=True, exist_ok=True)
    return ws


def _safe_rel_path(root: Path, rel: str) -> Path | None:
    raw = (rel or "").replace("\\", "/").lstrip("/")
    if not raw or ".." in raw.split("/") or "\x00" in raw:
        return None
    if re.match(r"^[A-Za-z]:", raw):
        return None
    target = (root / raw).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    return target


def _write_files(
    root: Path,
    files: list[dict[str, Any]],
    *,
    delete_paths: list[str] | None = None,
) -> tuple[int, int, str | None]:
    if len(files) > MAX_SYNC_FILES_PER_REQ:
        return 0, 0, f"Too many files in single sync batch (max {MAX_SYNC_FILES_PER_REQ})."
    total = 0
    written = 0
    deleted = 0
    for item in files:
        if not isinstance(item, dict):
            continue
        rel = str(item.get("path") or "")
        content = str(item.get("content") or "")
        data = content.encode("utf-8", errors="replace")
        if len(data) > MAX_FILE_BYTES:
            return written, deleted, f"File exceeds {MAX_FILE_BYTES} bytes: {rel}"
        total += len(data)
        if total > MAX_REQ_BYTES:
            return written, deleted, f"Request payload exceeds {MAX_REQ_BYTES} bytes."
        dst = _safe_rel_path(root, rel)
        if dst is None:
            return written, deleted, f"Rejected unsafe path: {rel}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        written += 1

    if delete_paths:
        for rel in delete_paths:
            if not isinstance(rel, str):
                continue
            dst = _safe_rel_path(root, rel)
            if dst is None:
                return written, deleted, f"Rejected unsafe delete path: {rel}"
            if dst.is_file() or dst.is_symlink():
                dst.unlink(missing_ok=True)
                deleted += 1
    return written, deleted, None


def _validate_cmd(cmd: Any) -> tuple[list[str] | None, int, str | None]:
    if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) and x for x in cmd):
        return None, 400, "cmd must be a non-empty list of strings."
    exe = Path(cmd[0]).name
    if exe not in ALLOWED_BINS:
        return None, 403, f"Command '{exe}' is not in sandbox allowlist."
    if exe == "git" and len(cmd) >= 2:
        sub = cmd[1].strip().lower()
        if sub in _BLOCKED_GIT_SUBCOMMANDS:
            return None, 403, f"Git subcommand '{sub}' is disabled in sandbox."
        if sub == "push":
            if any(a in _BLOCKED_GIT_ARGS for a in cmd[2:]):
                return None, 403, "Force/mirror git push is blocked in sandbox."
            return None, 403, "Network git push is disabled inside isolated sandbox; use /api/v1/deploy/execute."
        if sub == "clean" and any("f" in a and a.startswith("-") and "d" in a and "x" in a for a in cmd[2:]):
            return None, 403, "Destructive 'git clean -fdx' is blocked in persistent sandbox."
    if exe == "python" and shutil.which("python") is None and shutil.which("python3") is not None:
        cmd = ["python3", *cmd[1:]]
    return cmd, 200, None


def _resolve_cwd(ws: Path, cwd_rel: str | None) -> Path:
    if not cwd_rel or cwd_rel in {".", "./"}:
        return ws
    target = (ws / cwd_rel.replace("\\", "/").lstrip("/")).resolve()
    try:
        target.relative_to(ws.resolve())
    except ValueError:
        return ws
    return target if target.is_dir() else ws


def sync_project_files(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    pid = _safe_project_id(payload.get("project_id"))
    if not pid:
        return 400, {"status": "error", "error": "project_id is required for /sync."}
    files = payload.get("files") if isinstance(payload.get("files"), list) else []
    delete_paths = payload.get("delete") if isinstance(payload.get("delete"), list) else []
    ws = _project_workspace(pid)
    written, deleted, err = _write_files(ws, files, delete_paths=delete_paths)
    if err:
        return 400, {"status": "error", "error": err, "files_written": written, "files_deleted": deleted}
    total_files = sum(1 for p in ws.rglob("*") if p.is_file() and "node_modules" not in p.parts and ".git" not in p.parts)
    return 200, {
        "status": "ok",
        "project_id": pid,
        "persistent": True,
        "files_written": written,
        "files_deleted": deleted,
        "total_files": total_files,
        "backend": "docker-sandbox-service",
    }


def reset_project_workspace(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    pid = _safe_project_id(payload.get("project_id"))
    if not pid:
        return 400, {"status": "error", "error": "project_id is required for /reset."}
    ws = (WORKSPACES_ROOT / pid).resolve()
    try:
        ws.relative_to(WORKSPACES_ROOT)
    except ValueError:
        return 400, {"status": "error", "error": "Invalid project_id."}
    if ws.exists():
        shutil.rmtree(ws, ignore_errors=True)
    return 200, {"status": "ok", "project_id": pid, "reset": True}


def execute_sandbox_job(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    cmd, status_code, err_msg = _validate_cmd(payload.get("cmd"))
    if cmd is None:
        return status_code, {"status": "error", "error": err_msg}

    files = payload.get("files") if isinstance(payload.get("files"), list) else []
    delete_paths = payload.get("delete") if isinstance(payload.get("delete"), list) else []
    pid = _safe_project_id(payload.get("project_id"))
    try:
        timeout = max(1, min(MAX_TIMEOUT_SEC, int(payload.get("timeout") or 60)))
    except (TypeError, ValueError):
        timeout = 60

    os.makedirs(_SAFE_ENV["HOME"], exist_ok=True)
    persistent = pid is not None
    ws = _project_workspace(pid) if persistent else Path(tempfile.mkdtemp(prefix="hina_sbx_"))
    try:
        written = 0
        deleted = 0
        if files or delete_paths:
            written, deleted, err = _write_files(ws, files, delete_paths=delete_paths)
            if err:
                return 400, {"status": "error", "error": err, "files_written": written}
        run_cwd = _resolve_cwd(ws, str(payload.get("cwd") or "."))
        t0 = time.monotonic()
        proc = subprocess.run(
            cmd,
            cwd=str(run_cwd),
            env=_SAFE_ENV,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return 200, {
            "status": "ok" if proc.returncode == 0 else "failed",
            "exit_code": proc.returncode,
            "stdout": (proc.stdout or "")[:MAX_OUTPUT_CHARS],
            "stderr": (proc.stderr or "")[:MAX_OUTPUT_CHARS],
            "files_written": written,
            "files_deleted": deleted,
            "persistent": persistent,
            "project_id": pid,
            "duration_ms": round((time.monotonic() - t0) * 1000.0, 2),
            "backend": "docker-sandbox-service",
        }
    except subprocess.TimeoutExpired:
        return 200, {
            "status": "timeout",
            "exit_code": -1,
            "stdout": "",
            "stderr": f"Sandbox command timed out after {timeout}s.",
            "persistent": persistent,
            "project_id": pid,
            "backend": "docker-sandbox-service",
        }
    except Exception as exc:  # noqa: BLE001
        return 500, {"status": "error", "error": str(exc)[:400], "backend": "docker-sandbox-service"}
    finally:
        if not persistent:
            shutil.rmtree(ws, ignore_errors=True)


def stream_sandbox_job(payload: dict[str, Any], emit) -> None:
    """Run a sandbox command and emit SSE events via `emit(event_dict)`."""
    cmd, _status_code, err_msg = _validate_cmd(payload.get("cmd"))
    if cmd is None:
        emit({"type": "error", "message": err_msg or "invalid command"})
        emit({"type": "done", "exit_code": -1, "status": "error"})
        return

    files = payload.get("files") if isinstance(payload.get("files"), list) else []
    delete_paths = payload.get("delete") if isinstance(payload.get("delete"), list) else []
    pid = _safe_project_id(payload.get("project_id"))
    try:
        timeout = max(1, min(MAX_TIMEOUT_SEC, int(payload.get("timeout") or 60)))
    except (TypeError, ValueError):
        timeout = 60

    os.makedirs(_SAFE_ENV["HOME"], exist_ok=True)
    persistent = pid is not None
    ws = _project_workspace(pid) if persistent else Path(tempfile.mkdtemp(prefix="hina_sbx_"))
    t0 = time.monotonic()
    try:
        if files or delete_paths:
            written, _deleted, err = _write_files(ws, files, delete_paths=delete_paths)
            if err:
                emit({"type": "error", "message": err})
                emit({"type": "done", "exit_code": -1, "status": "error"})
                return
            emit({"type": "meta", "files_written": written, "persistent": persistent, "project_id": pid})

        run_cwd = _resolve_cwd(ws, str(payload.get("cwd") or "."))
        proc = subprocess.Popen(
            cmd,
            cwd=str(run_cwd),
            env=_SAFE_ENV,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        lock = threading.Lock()
        sent_chars = {"n": 0}
        timed_out = {"v": False}

        def _kill_on_timeout() -> None:
            if proc.poll() is None:
                timed_out["v"] = True
                try:
                    proc.kill()
                except OSError:
                    pass

        timer = threading.Timer(timeout, _kill_on_timeout)
        timer.daemon = True
        timer.start()

        def _pump(pipe, stream_name: str) -> None:
            if pipe is None:
                return
            try:
                for line in iter(pipe.readline, ""):
                    if not line:
                        break
                    with lock:
                        if sent_chars["n"] < MAX_OUTPUT_CHARS:
                            chunk = line[: MAX_OUTPUT_CHARS - sent_chars["n"]]
                            sent_chars["n"] += len(chunk)
                            emit({"type": stream_name, "line": chunk.rstrip("\r\n")})
            finally:
                try:
                    pipe.close()
                except OSError:
                    pass

        t_out = threading.Thread(target=_pump, args=(proc.stdout, "stdout"), daemon=True)
        t_err = threading.Thread(target=_pump, args=(proc.stderr, "stderr"), daemon=True)
        t_out.start()
        t_err.start()
        rc = proc.wait()
        timer.cancel()
        t_out.join(timeout=2.0)
        t_err.join(timeout=2.0)

        if timed_out["v"]:
            emit({"type": "stderr", "line": f"Sandbox command timed out after {timeout}s."})
            emit({"type": "done", "exit_code": -1, "status": "timeout", "duration_ms": round((time.monotonic() - t0) * 1000.0, 2)})
        else:
            emit({
                "type": "done",
                "exit_code": int(rc),
                "status": "ok" if rc == 0 else "failed",
                "persistent": persistent,
                "project_id": pid,
                "duration_ms": round((time.monotonic() - t0) * 1000.0, 2),
            })
    except Exception as exc:  # noqa: BLE001
        emit({"type": "error", "message": str(exc)[:400]})
        emit({"type": "done", "exit_code": -1, "status": "error"})
    finally:
        if not persistent:
            shutil.rmtree(ws, ignore_errors=True)


class _Handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, obj: dict[str, Any]) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        if not SECRET:
            return True
        got = (self.headers.get("X-Sandbox-Token") or "").strip()
        return bool(got) and hmac.compare_digest(got, SECRET)

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._send_json(200, {
                "status": "ok",
                "service": "hina-sandbox",
                "persistentWorkspaces": True,
                "streaming": True,
                "authHeader": "X-Sandbox-Token",
                "authRequired": bool(SECRET),
                "allowed_bins": sorted(ALLOWED_BINS),
            })
            return
        self._send_json(404, {"status": "error", "error": "not found"})

    def _read_json_body(self) -> tuple[dict[str, Any] | None, str | None]:
        try:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0 or length > MAX_REQ_BYTES * 2:
                return None, "invalid body size"
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                return None, "JSON object required"
            return payload, None
        except Exception as exc:  # noqa: BLE001
            return None, f"bad json: {exc}"

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._send_json(401, {"status": "error", "error": "unauthorized (expected X-Sandbox-Token)"})
            return
        if self.path not in {"/exec", "/exec/stream", "/sync", "/reset"}:
            self._send_json(404, {"status": "error", "error": "not found"})
            return
        payload, err = self._read_json_body()
        if payload is None:
            self._send_json(400, {"status": "error", "error": err})
            return
        if self.path == "/sync":
            code, obj = sync_project_files(payload)
            self._send_json(code, obj)
            return
        if self.path == "/reset":
            code, obj = reset_project_workspace(payload)
            self._send_json(code, obj)
            return
        if self.path == "/exec/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            def _emit(ev: dict[str, Any]) -> None:
                chunk = f"data: {json.dumps(ev)}\n\n".encode("utf-8")
                self.wfile.write(chunk)
                self.wfile.flush()

            try:
                stream_sandbox_job(payload, _emit)
            except (BrokenPipeError, ConnectionResetError):
                return
            return
        code, obj = execute_sandbox_job(payload)
        self._send_json(code, obj)


if __name__ == "__main__":
    WORKSPACES_ROOT.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), _Handler)
    print(f"hina-sandbox listening on :{PORT}", flush=True)
    srv.serve_forever()
