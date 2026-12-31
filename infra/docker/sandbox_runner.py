"""Isolated internal HTTP sandbox runner for HINA multi-file builds & tests.

Runs inside a dedicated unprivileged container with ZERO API keys (`env_file`
is NOT mounted into this container), `cap_drop: ALL`, `no-new-privileges:true`,
strict command allowlist, hard timeout, and output size caps.

Endpoints:
- GET  /health
- POST /exec   {"files": [{"path": "...", "content": "..."}], "cmd": ["npm", "run", "build"], "timeout": 60}
"""

from __future__ import annotations

import hmac
import json
import os
import shutil
import subprocess
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PORT = int(os.environ.get("SANDBOX_PORT", "8090"))
SECRET = (os.environ.get("SANDBOX_SECRET") or "").strip()
ALLOWED_BINS = frozenset({
    "node", "npm", "npx", "tsc", "vite", "esbuild", "python3", "python", "pytest",
    "ls", "pwd", "find", "cat", "head", "tail", "grep", "wc", "echo",
})
MAX_FILES = 120
MAX_FILE_BYTES = 512 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_OUTPUT_CHARS = 32_000
MAX_TIMEOUT_SEC = 120

_SAFE_ENV = {
    "PATH": os.environ.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"),
    "HOME": "/tmp/hina-sandbox-home",
    "NODE_ENV": "development",
    "CI": "1",
    "NO_COLOR": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
    **{k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ},
}


def _safe_rel_path(root: Path, rel: str) -> Path | None:
    raw = (rel or "").replace("\\", "/").lstrip("/")
    if not raw or ".." in raw.split("/") or "\x00" in raw:
        return None
    target = (root / raw).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    return target


def _write_files(root: Path, files: list[dict[str, Any]]) -> tuple[int, str | None]:
    if len(files) > MAX_FILES:
        return 0, f"Too many files (max {MAX_FILES})."
    total = 0
    written = 0
    for item in files:
        if not isinstance(item, dict):
            continue
        rel = str(item.get("path") or "")
        content = str(item.get("content") or "")
        data = content.encode("utf-8", errors="replace")
        if len(data) > MAX_FILE_BYTES:
            return written, f"File exceeds {MAX_FILE_BYTES} bytes: {rel}"
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            return written, f"Workspace payload exceeds {MAX_TOTAL_BYTES} bytes."
        dst = _safe_rel_path(root, rel)
        if dst is None:
            return written, f"Rejected unsafe path: {rel}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        written += 1
    return written, None


def execute_sandbox_job(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    cmd = payload.get("cmd")
    if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) and x for x in cmd):
        return 400, {"status": "error", "error": "cmd must be a non-empty list of strings."}
    exe = Path(cmd[0]).name
    if exe not in ALLOWED_BINS:
        return 403, {"status": "error", "error": f"Command '{exe}' is not in sandbox allowlist."}
    if exe == "python" and shutil.which("python") is None and shutil.which("python3") is not None:
        cmd = ["python3", *cmd[1:]]

    files = payload.get("files") if isinstance(payload.get("files"), list) else []
    try:
        timeout = max(1, min(MAX_TIMEOUT_SEC, int(payload.get("timeout") or 60)))
    except (TypeError, ValueError):
        timeout = 60

    os.makedirs(_SAFE_ENV["HOME"], exist_ok=True)
    ws = Path(tempfile.mkdtemp(prefix="hina_sbx_"))
    try:
        written, err = _write_files(ws, files)
        if err:
            return 400, {"status": "error", "error": err, "files_written": written}
        proc = subprocess.run(
            cmd,
            cwd=str(ws),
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
            "backend": "docker-sandbox-service",
        }
    except subprocess.TimeoutExpired:
        return 200, {
            "status": "timeout",
            "exit_code": -1,
            "stdout": "",
            "stderr": f"Sandbox command timed out after {timeout}s.",
            "backend": "docker-sandbox-service",
        }
    except Exception as exc:  # noqa: BLE001
        return 500, {"status": "error", "error": str(exc)[:400], "backend": "docker-sandbox-service"}
    finally:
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
            self._send_json(200, {"status": "ok", "service": "hina-sandbox", "allowed_bins": sorted(ALLOWED_BINS)})
            return
        self._send_json(404, {"status": "error", "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._send_json(401, {"status": "error", "error": "unauthorized"})
            return
        if self.path != "/exec":
            self._send_json(404, {"status": "error", "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0 or length > MAX_TOTAL_BYTES * 2:
                self._send_json(400, {"status": "error", "error": "invalid body size"})
                return
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("JSON object required")
        except Exception as exc:  # noqa: BLE001
            self._send_json(400, {"status": "error", "error": f"bad json: {exc}"})
            return
        code, obj = execute_sandbox_job(payload)
        self._send_json(code, obj)


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), _Handler)
    print(f"hina-sandbox listening on :{PORT}", flush=True)
    srv.serve_forever()
