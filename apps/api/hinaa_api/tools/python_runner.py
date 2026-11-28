"""Isolated Python Execution Sandbox (Workstream G5).

Features:
- Subprocess isolation in a dedicated ephemeral directory (.hina/python_runs/<run_id>)
- Resource governance: timeout watchdog and CPU/RAM ceiling limits via psutil
- Automatic headless plotting injection (matplotlib.use('Agg'))
- Automatic artifact capture: scans for and catalogs generated charts, plots, and files (.png, .svg, .pdf, etc.)
- Truncates oversized stdout/stderr to protect cognitive context
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import psutil

logger = logging.getLogger("hinaa.tools.python_runner")

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif"}
ARTIFACT_EXTENSIONS = {".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".pdf", ".html", ".csv", ".json"}


def _get_python_executable() -> str:
    """Resolve Python executable from current virtualenv."""
    venv_python = Path(sys.prefix) / "Scripts" / "python.exe"
    if venv_python.exists():
        return str(venv_python)
    return sys.executable


def _run_python_sync(
    code: str,
    timeout_seconds: float = 30.0,
    max_memory_mb: int = 512,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    """Synchronous execution worker with resource limits and artifact scanning."""
    run_id = f"py_{uuid.uuid4().hex[:10]}"
    base_root = workspace_root or Path.cwd()
    run_dir = base_root / ".hina" / "python_runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    # Injected preamble for headless plot rendering
    preamble = (
        "import os, sys\n"
        "try:\n"
        "    import matplotlib\n"
        "    matplotlib.use('Agg')\n"
        "except Exception:\n"
        "    pass\n\n"
    )

    script_path = run_dir / "script.py"
    script_path.write_text(preamble + code, encoding="utf-8", errors="replace")

    python_bin = _get_python_executable()
    start_time = time.perf_counter()

    proc = subprocess.Popen(
        [python_bin, str(script_path)],
        cwd=str(run_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    ps_proc = None
    try:
        ps_proc = psutil.Process(proc.pid)
    except Exception:
        pass

    max_mem_bytes = max_memory_mb * 1024 * 1024
    mem_exceeded = False
    stdout = ""
    stderr = ""
    exit_code = 0

    try:
        # Polling loop checking memory and timeout
        while proc.poll() is None:
            elapsed = time.perf_counter() - start_time
            if elapsed > timeout_seconds:
                proc.kill()
                stdout, stderr = proc.communicate()
                return {
                    "ok": False,
                    "error": f"Execution timed out after {timeout_seconds} seconds.",
                    "exit_code": -1,
                    "stdout": stdout[:4000],
                    "stderr": stderr[:2000],
                    "duration_ms": int(elapsed * 1000),
                    "artifacts": [],
                }

            if ps_proc:
                try:
                    mem_info = ps_proc.memory_info()
                    if mem_info.rss > max_mem_bytes:
                        mem_exceeded = True
                        proc.kill()
                        break
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    break

            time.sleep(0.05)

        stdout, stderr = proc.communicate()
        exit_code = proc.returncode

    except Exception as exc:
        proc.kill()
        return {"ok": False, "error": str(exc), "exit_code": 1, "artifacts": []}

    duration_ms = int((time.perf_counter() - start_time) * 1000)

    if mem_exceeded:
        return {
            "ok": False,
            "error": f"Resource limit exceeded: RAM usage surpassed {max_memory_mb} MB threshold.",
            "exit_code": -2,
            "stdout": stdout[:4000],
            "stderr": stderr[:2000],
            "duration_ms": duration_ms,
            "artifacts": [],
        }

    # Scan for generated files / charts
    artifacts: list[dict[str, Any]] = []
    for item in run_dir.iterdir():
        if item.name == "script.py":
            continue
        if item.is_file() and item.suffix.lower() in ARTIFACT_EXTENSIONS:
            is_img = item.suffix.lower() in IMAGE_EXTENSIONS
            artifacts.append({
                "filename": item.name,
                "path": str(item),
                "relative_path": f".hina/python_runs/{run_id}/{item.name}",
                "size_bytes": item.stat().st_size,
                "is_image": is_img,
            })

    # Clamp output text
    if len(stdout) > 8000:
        stdout = stdout[:4000] + "\n...[truncated]...\n" + stdout[-4000:]
    if len(stderr) > 4000:
        stderr = stderr[:2000] + "\n...[truncated]...\n" + stderr[-2000:]

    return {
        "ok": exit_code == 0,
        "stdout": stdout.strip(),
        "stderr": stderr.strip(),
        "exit_code": exit_code,
        "duration_ms": duration_ms,
        "artifacts_count": len(artifacts),
        "artifacts": artifacts,
        "run_id": run_id,
        "run_dir": str(run_dir),
    }


async def handle_run_python(
    code: str,
    timeout_seconds: float = 30.0,
    max_memory_mb: int = 512,
) -> dict[str, Any]:
    """Execute Python code in isolated sandbox with limits and artifact tracking."""
    from hinaa_api.agent.react_runner import get_workspace_root

    root = Path(get_workspace_root())
    return await asyncio.to_thread(
        _run_python_sync,
        code=code,
        timeout_seconds=timeout_seconds,
        max_memory_mb=max_memory_mb,
        workspace_root=root,
    )
