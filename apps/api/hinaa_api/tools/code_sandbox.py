"""code_run: Hina runs a short program in a throwaway folder and reads what it printed.

The agent uses it the way an engineer uses a scratch terminal: compute, test a
snippet, parse a file, draw a chart. Each run gets a fresh empty folder, an
environment with no secrets in it (no API keys, no tokens), a time limit, and
on Linux and macOS limits on CPU time, memory, file size and open files. Files
the program writes come back as Hina documents. Running code changes things,
so a run waits for the owner's approval unless HINAA_CODE_RUN_AUTO_APPROVE=1.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import signal
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .pdf_generate import DOCS_DIR
from .registry import ToolDefinition, registry

MAX_OUTPUT = 20_000
MAX_SAVED_FILES = 20
MAX_SAVED_BYTES = 10_000_000
MEMORY_BYTES = 1_500_000_000
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


class CodeRunParams(BaseModel):
    model_config = {"extra": "ignore"}
    code: str = Field(..., min_length=1, max_length=60_000)
    language: Literal["python", "javascript"] = "python"
    stdin: str = Field(default="", max_length=20_000)
    timeout_seconds: int = Field(default=30, ge=1, le=120)
    files: dict[str, str] = Field(default_factory=dict, description="Extra text files to put next to the program")
    save_outputs: bool = True

    @field_validator("files")
    @classmethod
    def _files(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 20:
            raise ValueError("At most 20 input files.")
        for name, text in value.items():
            if not _SAFE_NAME.match(name) or name in ("main.py", "main.js"):
                raise ValueError(f"File name {name!r} is not allowed; use a plain name like data.csv.")
            if len(text) > 500_000:
                raise ValueError(f"{name} is over 500 KB.")
        return value


def auto_approved() -> bool:
    return os.environ.get("HINAA_CODE_RUN_AUTO_APPROVE", "").strip().lower() in {"1", "true", "yes"}


def _command(language: str, workdir: Path) -> list[str]:
    if language == "python":
        return [sys.executable, "-I", str(workdir / "main.py")]
    node = shutil.which("node")
    if not node:
        raise FileNotFoundError("Node.js is not installed on this machine, so JavaScript cannot run; use Python.")
    return [node, str(workdir / "main.js")]


def _clean_env(workdir: Path) -> dict[str, str]:
    """Only what a program needs to start. Nothing from Hina's own environment leaks in."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(workdir), "TMPDIR": str(workdir),
           "TEMP": str(workdir), "TMP": str(workdir), "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8",
           "PYTHONDONTWRITEBYTECODE": "1", "MPLBACKEND": "Agg", "NO_COLOR": "1"}
    for key in ("SYSTEMROOT", "WINDIR", "COMSPEC"):  # Windows needs these to start a process
        if key in os.environ:
            env[key] = os.environ[key]
    return env


def _limits(timeout: int):
    def apply():  # runs in the child before exec (POSIX only)
        import resource

        for limit, value in ((resource.RLIMIT_CPU, timeout + 1), (resource.RLIMIT_AS, MEMORY_BYTES),
                             (resource.RLIMIT_FSIZE, 50_000_000), (resource.RLIMIT_NOFILE, 256)):
            try:
                resource.setrlimit(limit, (value, value))
            except (ValueError, OSError):
                pass
    return apply


def _tail(data: bytes, limit: int) -> str:
    text = data.decode("utf-8", errors="replace")
    return text if len(text) <= limit else "…(cut)…\n" + text[-limit:]


async def code_run_handler(params: CodeRunParams) -> dict:
    workdir = Path(tempfile.mkdtemp(prefix="hina_code_"))
    started = time.monotonic()
    try:
        main = workdir / ("main.py" if params.language == "python" else "main.js")
        main.write_text(params.code, encoding="utf-8")
        for name, text in params.files.items():
            (workdir / name).write_text(text, encoding="utf-8")
        before = {p.name for p in workdir.iterdir()}
        try:
            cmd = _command(params.language, workdir)
        except FileNotFoundError as exc:
            return {"status": "error", "error": str(exc)}
        posix = os.name == "posix"
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=str(workdir), env=_clean_env(workdir),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            preexec_fn=_limits(params.timeout_seconds) if posix else None, start_new_session=posix)
        timed_out = False
        try:
            out, err = await asyncio.wait_for(proc.communicate(params.stdin.encode() or None),
                                              timeout=params.timeout_seconds)
        except asyncio.TimeoutError:
            timed_out = True
            try:
                if posix:
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except ProcessLookupError:
                pass
            out, err = await proc.communicate()
        saved: list[dict] = []
        if params.save_outputs:
            DOCS_DIR.mkdir(parents=True, exist_ok=True)
            for path in sorted(workdir.rglob("*")):
                rel = path.relative_to(workdir)
                if not path.is_file() or rel.parts[0] in before or any(p.startswith(".") for p in rel.parts):
                    continue
                if len(saved) >= MAX_SAVED_FILES:
                    break
                size = path.stat().st_size
                entry = {"name": rel.as_posix(), "bytes": size}
                if size <= MAX_SAVED_BYTES:
                    doc_id = uuid.uuid4().hex
                    shutil.copyfile(path, DOCS_DIR / f"{doc_id}_{path.name}")
                    entry.update(docId=doc_id, downloadUrl=f"/api/v1/generated-docs/{doc_id}")
                else:
                    entry["skipped"] = "over 10 MB"
                saved.append(entry)
        code = proc.returncode
        result = {
            "status": "success" if code == 0 and not timed_out else "error",
            "exitCode": code, "timedOut": timed_out,
            "stdout": _tail(out or b"", MAX_OUTPUT), "stderr": _tail(err or b"", 8_000),
            "durationSeconds": round(time.monotonic() - started, 2), "files": saved,
            "sandbox": {"limits": "cpu, memory 1.5 GB, files 50 MB" if os.name == "posix" else "time only",
                        "network": "allowed", "secrets": "none passed in"},
        }
        if timed_out:
            result["error"] = f"Stopped after {params.timeout_seconds}s."
        elif code != 0:
            result["error"] = f"Exited with code {code}; read stderr."
        return result
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


registry.register(ToolDefinition(
    name="code_run",
    display_name="Run Code",
    description=(
        "Run a short Python (or JavaScript, if Node is installed) program in a fresh, empty sandbox folder and get "
        "back stdout, stderr, the exit code and any files it wrote (as downloadable documents). Use it to calculate, "
        "test a snippet, parse or transform data you pass in `files`, or make a chart (matplotlib saves to a file). "
        "No API keys or secrets exist inside the sandbox. Print what you need to read. If it fails, read stderr, fix "
        "the code and run again."
    ),
    parameters={
        "code": {"type": "string", "description": "The whole program"},
        "language": {"type": "string", "description": "python (default) or javascript"},
        "stdin": {"type": "string", "description": "Text piped to the program's standard input"},
        "timeout_seconds": {"type": "integer", "description": "1-120, default 30"},
        "files": {"type": "object", "description": "{name: text} extra input files, e.g. {\"data.csv\": \"a,b\\n1,2\"}"},
        "save_outputs": {"type": "boolean", "description": "Return files the program writes (default true)"},
    },
    required_parameters=["code"],
    risk_level="medium",
    risk_tier=2,
    is_long_running=True,
    is_concurrency_safe=True,
    timeout_seconds=150,
    audit_category="code",
    voice_aliases=["run this code", "run python", "execute code", "calculate with code"],
), code_run_handler)
