"""Antigravity-grade DevOps & Repo Bootstrapping Tools (Phases 41-58).

Extends Hina's bounded coding sandbox with:
- workspace_toolchain_doctor: non-mutating environment & binary probes
- workspace_bootstrap_repo: async HTTPS git clone + venv + dependency setup
- workspace_async_command: long-running (>120s) tracked DevOps commands via JobManager
- workspace_async_job_status: non-blocking job + continuity status check
- workspace_continuity_state: read/update persistent multi-turn workspace continuity
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from ..cognitive.workspace_continuity import get_workspace_continuity_store
from ..jobs.manager import JobManager
from ..jobs.models import JobRecord, JobStatus
from .registry import RiskTier, ToolDefinition, ToolEffect, registry
from .workspace_coding_tools import (
    _parse_command_argv,
    _resolve_command_executable,
    _resolve_inside_workspace,
    _resolve_workspace_root,
    _sanitized_command_env,
)

logger = logging.getLogger("hinaa.tools.workspace_devops")

_HTTPS_REPO_RE = re.compile(r"^https://[A-Za-z0-9._-]+/[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*(?:\.git)?/?$")
_SAFE_DIR_SLUG_RE = re.compile(r"^[A-Za-z0-9._/-]+$")

_ALLOWED_DEVOPS_BINARIES = frozenset({
    "git",
    "python",
    "python3",
    "py",
    "uv",
    "pip",
    "pip3",
    "npm",
    "pnpm",
    "node",
    "pytest",
    "ruff",
    "tsc",
    "go",
})

_BACKGROUND_DEVOPS_TASKS: dict[str, asyncio.Task[Any]] = {}


def _validate_https_repo_url(repo_url: str) -> str:
    clean = (repo_url or "").strip()
    parsed = urlparse(clean)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("Repository URL must be a valid https:// URL.")
    if parsed.username or parsed.password or "@" in parsed.netloc:
        raise ValueError("Repository URL must not embed credentials.")
    if not _HTTPS_REPO_RE.match(clean):
        raise ValueError("Repository URL contains unsupported characters or query parameters.")
    return clean


def _validate_devops_argv(argv: list[str], root: Path, cwd: Path) -> list[str]:
    if not argv:
        raise ValueError("Command cannot be empty.")

    raw_bin = Path(argv[0]).name.lower()
    if raw_bin.endswith(".exe"):
        raw_bin = raw_bin[:-4]
    if raw_bin not in _ALLOWED_DEVOPS_BINARIES:
        raise ValueError(
            f"Binary '{raw_bin}' is not permitted in workspace_async_command. "
            f"Allowed: {', '.join(sorted(_ALLOWED_DEVOPS_BINARIES))}"
        )

    sub = argv[1].lower() if len(argv) > 1 else ""
    if raw_bin == "git":
        if sub not in {"clone", "fetch", "pull", "status", "diff", "log", "branch", "rev-parse", "checkout"}:
            raise ValueError(f"git subcommand '{sub}' is not permitted.")
        if sub == "clone":
            urls = [a for a in argv[2:] if a.startswith("http") or "://" in a]
            if not urls:
                raise ValueError("git clone requires an explicit https:// repository URL.")
            for u in urls:
                _validate_https_repo_url(u)
            for a in argv[2:]:
                if not a.startswith("-") and not a.startswith("https://"):
                    _resolve_inside_workspace(root, str((cwd / a).relative_to(root)) if (cwd / a).resolve().is_relative_to(root) else a)
    elif raw_bin in {"python", "python3", "py"}:
        if len(argv) < 2 or argv[1] in {"-c", "-e"}:
            raise ValueError("Inline python -c execution is blocked; run scripts or approved -m modules.")
        if argv[1] == "-m" and len(argv) >= 3:
            mod = argv[2].lower()
            allowed_mods = {
                "venv",
                "pip",
                "pytest",
                "unittest",
                "ruff",
                "compileall",
                "py_compile",
                "trendclip",
                "yt_dlp",
            }
            if mod not in allowed_mods:
                raise ValueError(f"Module 'python -m {mod}' is outside DevOps allowlist.")
    elif raw_bin == "node":
        if "-e" in argv[1:] or "--eval" in argv[1:]:
            raise ValueError("Inline node -e execution is blocked.")
    elif raw_bin == "go":
        if sub not in {"build", "test", "version", "mod"}:
            raise ValueError(f"go subcommand '{sub}' is not permitted.")

    return _resolve_command_executable(argv, cwd if (cwd / ".venv").exists() else root)


def _probe_binary_version(cmd: list[str], cwd: Path) -> dict[str, Any]:
    exe_path = shutil.which(cmd[0]) or (cmd[0] if Path(cmd[0]).is_file() else "")
    if not exe_path:
        return {"available": False, "path": None, "version": None}
    try:
        proc = subprocess.run(
            [exe_path, *cmd[1:]],
            cwd=str(cwd),
            env=_sanitized_command_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
            shell=False,
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        return {
            "available": proc.returncode == 0,
            "path": exe_path,
            "version": out[0][:120] if out else "",
        }
    except Exception as exc:
        return {"available": False, "path": exe_path, "version": str(exc)[:120]}


def collect_toolchain_doctor(
    workspace_root: Path,
    repo_rel_dir: str | None = None,
) -> dict[str, Any]:
    """Run non-mutating environment checks for Python, Node, Git, FFmpeg, yt-dlp, Go."""
    target_dir = workspace_root
    if repo_rel_dir:
        target_dir = _resolve_inside_workspace(workspace_root, repo_rel_dir)
    if not target_dir.exists():
        target_dir = workspace_root

    venv_py_candidates = [
        target_dir / ".venv" / "Scripts" / "python.exe",
        target_dir / ".venv" / "bin" / "python",
        workspace_root / ".venv" / "Scripts" / "python.exe",
        workspace_root / ".venv" / "bin" / "python",
        workspace_root / "apps" / "api" / ".venv" / "Scripts" / "python.exe",
        workspace_root / "apps" / "api" / ".venv" / "bin" / "python",
    ]
    venv_py = next((p for p in venv_py_candidates if p.is_file()), None)
    py_exe = str(venv_py) if venv_py else "python"

    checks: dict[str, dict[str, Any]] = {
        "python": _probe_binary_version([py_exe, "--version"], target_dir),
        "git": _probe_binary_version(["git", "--version"], target_dir),
        "node": _probe_binary_version(["node", "--version"], target_dir),
        "pnpm": _probe_binary_version(["pnpm", "--version"], target_dir),
        "ffmpeg": _probe_binary_version(["ffmpeg", "-version"], target_dir),
        "ffprobe": _probe_binary_version(["ffprobe", "-version"], target_dir),
        "yt_dlp": _probe_binary_version([py_exe, "-m", "yt_dlp", "--version"], target_dir),
        "go": _probe_binary_version(["go", "version"], target_dir),
        "docker": _probe_binary_version(["docker", "--version"], target_dir),
    }
    if not checks["yt_dlp"]["available"]:
        cli_probe = _probe_binary_version(["yt-dlp", "--version"], target_dir)
        if cli_probe["available"]:
            checks["yt_dlp"] = cli_probe

    checks["faster_whisper"] = _probe_binary_version(
        [py_exe, "-m", "pip", "show", "faster-whisper"],
        target_dir,
    ) if venv_py or shutil.which("python") else {"available": False, "path": None, "version": "missing"}
    if not checks["faster_whisper"].get("available"):
        checks["faster_whisper"]["version"] = "missing"

    get_workspace_continuity_store(workspace_root).update_toolchains(checks)
    return {
        "status": "success",
        "workspaceRoot": str(workspace_root),
        "targetDir": str(target_dir),
        "venvPython": str(venv_py) if venv_py else None,
        "checks": checks,
    }


async def _run_subproc_step(
    argv: list[str],
    cwd: Path,
    timeout_seconds: float,
) -> tuple[int, str, str, float]:
    from ..agent.runtime import _sanitize_value

    t0 = time.perf_counter()
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(cwd),
        env=_sanitized_command_env(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except Exception:
            pass
        elapsed = round((time.perf_counter() - t0) * 1000, 2)
        return 124, "", f"Timed out after {timeout_seconds}s", elapsed

    elapsed = round((time.perf_counter() - t0) * 1000, 2)
    out = _sanitize_value(stdout_b.decode("utf-8", errors="replace")[-16_000:])
    err = _sanitize_value(stderr_b.decode("utf-8", errors="replace")[-8_000:])
    return int(proc.returncode or 0), out, err, elapsed


# ── Tool 1: workspace_toolchain_doctor ──────────────────────────────────────


class WorkspaceToolchainDoctorParams(BaseModel):
    model_config = {"extra": "ignore"}

    repo_dir: str | None = Field(None, max_length=400, description="Optional repo subdirectory inside workspace root.")
    workspace_root: str | None = Field(None, max_length=500, description="Optional workspace root override.")


async def workspace_toolchain_doctor_handler(params: WorkspaceToolchainDoctorParams) -> dict[str, Any]:
    try:
        root = _resolve_workspace_root(params.workspace_root)
        return await asyncio.to_thread(collect_toolchain_doctor, root, params.repo_dir)
    except Exception as exc:
        return {"status": "error", "code": "DOCTOR_FAILED", "error": str(exc)}


registry.register(
    ToolDefinition(
        name="workspace_toolchain_doctor",
        display_name="Workspace: Toolchain & Dependency Doctor",
        description="Inspect installed Python/.venv, Git, Node, pnpm, FFmpeg, ffprobe, yt-dlp, faster-whisper, Go, and Docker versions cleanly.",
        parameters={
            "repo_dir": {"type": "string", "description": "Optional repo subdirectory inside workspace root."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=[],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
    ),
    workspace_toolchain_doctor_handler,
)


# ── Tool 2: workspace_async_command ─────────────────────────────────────────


class WorkspaceAsyncCommandParams(BaseModel):
    model_config = {"extra": "ignore"}

    command: str = Field(..., min_length=1, max_length=800, description="DevOps command (e.g. git clone, pip install, pytest, pnpm build).")
    args: list[str] | None = Field(None, description="Optional explicit argv array.")
    cwd: str | None = Field(None, max_length=400, description="Relative subdirectory inside workspace root.")
    async_job: bool = Field(True, description="Run in background via JobManager with SSE progress (prevents 120s timeout).")
    timeout_seconds: int = Field(600, ge=10, le=900, description="Command timeout in seconds (up to 900s).")
    session_id: str = Field("default", max_length=120, description="Session ID for continuity tracking.")
    workspace_root: str | None = Field(None, max_length=500, description="Optional workspace root override.")


async def workspace_async_command_handler(params: WorkspaceAsyncCommandParams) -> dict[str, Any]:
    root = _resolve_workspace_root(params.workspace_root)
    work_dir = _resolve_inside_workspace(root, params.cwd) if params.cwd else root
    if not work_dir.is_dir():
        return {"status": "error", "code": "CWD_NOT_FOUND", "error": f"Working directory not found: {params.cwd}"}

    try:
        argv = _parse_command_argv(params.command, params.args)
        exec_argv = _validate_devops_argv(argv, root, work_dir)
    except ValueError as err:
        return {"status": "error", "code": "COMMAND_REJECTED", "error": str(err)}

    cmd_display = " ".join(argv)
    continuity = get_workspace_continuity_store(root)

    if not params.async_job:
        rc, out, err, elapsed = await _run_subproc_step(exec_argv, work_dir, float(params.timeout_seconds))
        continuity.record_job(
            params.session_id,
            job_id=f"sync_{uuid.uuid4().hex[:8]}",
            tool_name="workspace_async_command",
            target=cmd_display[:120],
            status="succeeded" if rc == 0 else "failed",
            summary=out[-250:] if rc == 0 else err[-250:],
        )
        return {
            "status": "success" if rc == 0 else "error",
            "command": cmd_display,
            "cwd": str(work_dir),
            "exitCode": rc,
            "durationMs": elapsed,
            "stdout": out,
            "stderr": err,
        }

    jm = JobManager.get_instance(root / ".hina" / "jobs.db")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    job = JobRecord(
        job_id=job_id,
        tool_name="workspace_async_command",
        status=JobStatus.RUNNING,
        progress=5,
        message=f"Running: {cmd_display[:100]}",
        parameters={"command": cmd_display, "cwd": str(work_dir), "session_id": params.session_id},
    )
    jm.storage.save_job(job)
    continuity.record_job(
        params.session_id,
        job_id=job_id,
        tool_name="workspace_async_command",
        target=cmd_display[:120],
        status="running",
        summary=f"Started in {work_dir.name}",
    )

    async def _runner() -> None:
        try:
            await jm.report_progress(job_id, 20, f"Executing {Path(exec_argv[0]).name}...")
            rc, out, err, elapsed = await _run_subproc_step(exec_argv, work_dir, float(params.timeout_seconds))
            if rc == 0:
                continuity.record_job(
                    params.session_id,
                    job_id=job_id,
                    tool_name="workspace_async_command",
                    target=cmd_display[:120],
                    status="succeeded",
                    summary=out[-250:] or f"Finished in {elapsed}ms",
                )
                await jm.report_progress(job_id, 100, f"Completed ({elapsed}ms)", status=JobStatus.SUCCEEDED)
            else:
                msg = err[-300:] or out[-300:] or f"Exited with code {rc}"
                continuity.record_job(
                    params.session_id,
                    job_id=job_id,
                    tool_name="workspace_async_command",
                    target=cmd_display[:120],
                    status="failed",
                    summary=msg,
                )
                await jm.report_progress(job_id, 100, f"Failed (exit {rc})", status=JobStatus.FAILED, error=msg)
        except Exception as exc:
            await jm.report_progress(job_id, 100, f"Error: {exc}", status=JobStatus.FAILED, error=str(exc))

    _BACKGROUND_DEVOPS_TASKS[job_id] = asyncio.create_task(_runner())
    return {
        "status": "running",
        "job_id": job_id,
        "command": cmd_display,
        "message": f"Started background DevOps job: {cmd_display}",
        "progress": 5,
        "statusUrl": f"/v1/jobs/{job_id}",
        "eventsUrl": f"/v1/jobs/{job_id}/events",
    }


registry.register(
    ToolDefinition(
        name="workspace_async_command",
        display_name="Workspace: Async DevOps Command",
        description="Execute long-running DevOps commands (git clone, pip/uv/pnpm install, tests, builds) without hitting 120s timeout caps.",
        parameters={
            "command": {"type": "string", "description": "Safe DevOps command to execute."},
            "args": {"type": "array", "description": "Optional explicit argument list."},
            "cwd": {"type": "string", "description": "Optional relative working directory."},
            "async_job": {"type": "boolean", "description": "Track asynchronously via JobManager (default true)."},
            "timeout_seconds": {"type": "integer", "description": "Timeout in seconds (10..900, default 600)."},
            "session_id": {"type": "string", "description": "Continuity session ID."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["command"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=True,
        is_long_running=True,
        timeout_seconds=600.0,
        risk_tier=RiskTier.TIER_3_PROCESS,
        risk_level="high",
        tool_effect=ToolEffect.EXECUTE_PROCESS,
    ),
    workspace_async_command_handler,
)


# ── Tool 3: workspace_bootstrap_repo ────────────────────────────────────────


class WorkspaceBootstrapRepoParams(BaseModel):
    model_config = {"extra": "ignore"}

    repo_url: str | None = Field(None, max_length=500, description="HTTPS Git repository URL to clone (optional if target_dir already exists).")
    target_dir: str = Field(..., min_length=1, max_length=120, description="Target relative folder inside workspace root (e.g. 'trendclip-studio').")
    create_venv: bool = Field(True, description="Create a dedicated .venv inside target_dir if pyproject.toml or requirements.txt exists.")
    install_deps: bool = Field(True, description="Install Python/Node dependencies cleanly.")
    run_verify: bool = Field(True, description="Run doctor / quick smoke checks after installation.")
    async_job: bool = Field(True, description="Run pipeline asynchronously and return job_id immediately.")
    session_id: str = Field("default", max_length=120, description="Session ID for workspace continuity.")
    workspace_root: str | None = Field(None, max_length=500, description="Optional workspace root override.")


async def _run_bootstrap_pipeline(
    *,
    root: Path,
    repo_url: str | None,
    target_rel: str,
    target_path: Path,
    create_venv: bool,
    install_deps: bool,
    run_verify: bool,
    session_id: str,
    job_id: str | None = None,
    jm: JobManager | None = None,
) -> dict[str, Any]:
    steps_log: list[dict[str, Any]] = []
    continuity = get_workspace_continuity_store(root)

    async def _progress(pct: int, msg: str, status: JobStatus = JobStatus.RUNNING, error: str | None = None) -> None:
        if jm and job_id:
            await jm.report_progress(job_id, pct, msg, status=status, error=error, output_paths=[str(target_path)])

    if repo_url and not (target_path / ".git").exists():
        await _progress(15, f"Cloning {repo_url}...")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        rc, out, err, elapsed = await _run_subproc_step(["git", "clone", repo_url, str(target_path)], root, 300.0)
        steps_log.append({"step": "git_clone", "exitCode": rc, "elapsedMs": elapsed})
        if rc != 0:
            err_msg = f"git clone failed: {err or out}"
            await _progress(100, err_msg, status=JobStatus.FAILED, error=err_msg)
            return {"status": "error", "code": "CLONE_FAILED", "error": err_msg, "steps": steps_log}
    elif not target_path.exists():
        err_msg = f"Target directory '{target_rel}' does not exist and no repo_url was provided."
        await _progress(100, err_msg, status=JobStatus.FAILED, error=err_msg)
        return {"status": "error", "code": "REPO_MISSING", "error": err_msg, "steps": steps_log}

    is_python_repo = (target_path / "pyproject.toml").is_file() or (target_path / "requirements.txt").is_file()
    is_node_repo = (target_path / "package.json").is_file()

    venv_py: Path | None = None
    for cand in (target_path / ".venv" / "Scripts" / "python.exe", target_path / ".venv" / "bin" / "python"):
        if cand.is_file():
            venv_py = cand
            break

    if is_python_repo and create_venv and venv_py is None:
        await _progress(35, f"Creating .venv inside {target_rel}...")
        rc, out, err, elapsed = await _run_subproc_step(["python", "-m", "venv", ".venv"], target_path, 180.0)
        steps_log.append({"step": "create_venv", "exitCode": rc, "elapsedMs": elapsed})
        if rc != 0:
            err_msg = f"venv creation failed: {err or out}"
            await _progress(100, err_msg, status=JobStatus.FAILED, error=err_msg)
            return {"status": "error", "code": "VENV_FAILED", "error": err_msg, "steps": steps_log}
        for cand in (target_path / ".venv" / "Scripts" / "python.exe", target_path / ".venv" / "bin" / "python"):
            if cand.is_file():
                venv_py = cand
                break

    if install_deps:
        if is_python_repo:
            py_cmd = str(venv_py) if venv_py else "python"
            if (target_path / "pyproject.toml").is_file():
                await _progress(60, "Installing Python package in editable mode...")
                install_argv = [py_cmd, "-m", "pip", "install", "-e", "."]
            else:
                await _progress(60, "Installing Python requirements...")
                install_argv = [py_cmd, "-m", "pip", "install", "-r", "requirements.txt"]
            rc, out, err, elapsed = await _run_subproc_step(install_argv, target_path, 600.0)
            steps_log.append({"step": "pip_install", "exitCode": rc, "elapsedMs": elapsed})
            if rc != 0:
                err_msg = f"pip install failed: {err or out}"
                await _progress(100, err_msg, status=JobStatus.FAILED, error=err_msg)
                return {"status": "error", "code": "PIP_INSTALL_FAILED", "error": err_msg, "steps": steps_log}

        if is_node_repo:
            await _progress(75, "Installing Node dependencies...")
            pkg_mgr = "pnpm" if (target_path / "pnpm-lock.yaml").is_file() and shutil.which("pnpm") else "npm"
            rc, out, err, elapsed = await _run_subproc_step([pkg_mgr, "install"], target_path, 600.0)
            steps_log.append({"step": f"{pkg_mgr}_install", "exitCode": rc, "elapsedMs": elapsed})
            if rc != 0:
                err_msg = f"{pkg_mgr} install failed: {err or out}"
                await _progress(100, err_msg, status=JobStatus.FAILED, error=err_msg)
                return {"status": "error", "code": "NODE_INSTALL_FAILED", "error": err_msg, "steps": steps_log}

    doctor_info: dict[str, Any] = {}
    if run_verify:
        await _progress(90, "Running toolchain verification doctor...")
        doctor_info = await asyncio.to_thread(collect_toolchain_doctor, root, target_rel)
        steps_log.append({"step": "toolchain_doctor", "exitCode": 0})

    continuity.update_session_context(
        session_id,
        active_repo_dir=str(target_path),
        venv_python=str(venv_py) if venv_py else "",
        last_topic=f"bootstrap:{target_rel}",
    )
    if job_id:
        continuity.record_job(
            session_id,
            job_id=job_id,
            tool_name="workspace_bootstrap_repo",
            target=target_rel,
            status="succeeded",
            summary=f"Bootstrapped {target_rel} cleanly",
        )
    await _progress(100, f"Bootstrapped {target_rel}", status=JobStatus.SUCCEEDED)
    return {
        "status": "success",
        "repoDir": str(target_path),
        "relativeDir": target_rel,
        "venvPython": str(venv_py) if venv_py else None,
        "steps": steps_log,
        "doctor": doctor_info.get("checks", {}),
    }


async def workspace_bootstrap_repo_handler(params: WorkspaceBootstrapRepoParams) -> dict[str, Any]:
    root = _resolve_workspace_root(params.workspace_root)
    rel = params.target_dir.strip().replace("\\", "/").strip("/")
    if not rel or not _SAFE_DIR_SLUG_RE.match(rel) or ".." in rel.split("/"):
        return {"status": "error", "code": "INVALID_TARGET_DIR", "error": "target_dir must be a safe relative folder name inside workspace."}

    try:
        clean_url = _validate_https_repo_url(params.repo_url) if params.repo_url else None
        target_path = _resolve_inside_workspace(root, rel)
    except ValueError as err:
        return {"status": "error", "code": "INVALID_BOOTSTRAP_ARGS", "error": str(err)}

    if not params.async_job:
        return await _run_bootstrap_pipeline(
            root=root,
            repo_url=clean_url,
            target_rel=rel,
            target_path=target_path,
            create_venv=params.create_venv,
            install_deps=params.install_deps,
            run_verify=params.run_verify,
            session_id=params.session_id,
        )

    jm = JobManager.get_instance(root / ".hina" / "jobs.db")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    jm.storage.save_job(
        JobRecord(
            job_id=job_id,
            tool_name="workspace_bootstrap_repo",
            status=JobStatus.RUNNING,
            progress=5,
            message=f"Bootstrapping {rel}...",
            parameters={"repo_url": clean_url, "target_dir": rel, "session_id": params.session_id},
            output_paths=[str(target_path)],
        )
    )
    get_workspace_continuity_store(root).record_job(
        params.session_id,
        job_id=job_id,
        tool_name="workspace_bootstrap_repo",
        target=rel,
        status="running",
        summary=f"Bootstrapping {clean_url or rel}",
    )

    async def _runner() -> None:
        try:
            await _run_bootstrap_pipeline(
                root=root,
                repo_url=clean_url,
                target_rel=rel,
                target_path=target_path,
                create_venv=params.create_venv,
                install_deps=params.install_deps,
                run_verify=params.run_verify,
                session_id=params.session_id,
                job_id=job_id,
                jm=jm,
            )
        except Exception as exc:
            await jm.report_progress(job_id, 100, f"Bootstrap failed: {exc}", status=JobStatus.FAILED, error=str(exc))

    _BACKGROUND_DEVOPS_TASKS[job_id] = asyncio.create_task(_runner())
    return {
        "status": "running",
        "job_id": job_id,
        "targetDir": str(target_path),
        "message": f"Bootstrapping repository '{rel}' in background.",
        "progress": 5,
        "statusUrl": f"/v1/jobs/{job_id}",
        "eventsUrl": f"/v1/jobs/{job_id}/events",
    }


registry.register(
    ToolDefinition(
        name="workspace_bootstrap_repo",
        display_name="Workspace: Bootstrap Git Repository & .venv",
        description="Clone an HTTPS repository inside workspace_root, create .venv, install dependencies, and verify toolchains asynchronously.",
        parameters={
            "repo_url": {"type": "string", "description": "HTTPS git URL to clone."},
            "target_dir": {"type": "string", "description": "Target relative folder inside workspace."},
            "create_venv": {"type": "boolean", "description": "Create Python .venv (default true)."},
            "install_deps": {"type": "boolean", "description": "Install repo dependencies (default true)."},
            "run_verify": {"type": "boolean", "description": "Run toolchain doctor check (default true)."},
            "async_job": {"type": "boolean", "description": "Run asynchronously via JobManager (default true)."},
            "session_id": {"type": "string", "description": "Continuity session ID."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["target_dir"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=True,
        is_long_running=True,
        timeout_seconds=600.0,
        risk_tier=RiskTier.TIER_3_PROCESS,
        risk_level="high",
        tool_effect=ToolEffect.EXECUTE_PROCESS,
    ),
    workspace_bootstrap_repo_handler,
)


# ── Tool 4: workspace_async_job_status ──────────────────────────────────────


class WorkspaceAsyncJobStatusParams(BaseModel):
    model_config = {"extra": "ignore"}

    job_id: str = Field(..., min_length=1, max_length=80, description="Tracked background job ID.")
    workspace_root: str | None = Field(None, max_length=500, description="Optional workspace root override.")


async def workspace_async_job_status_handler(params: WorkspaceAsyncJobStatusParams) -> dict[str, Any]:
    root = _resolve_workspace_root(params.workspace_root)
    jm = JobManager.get_instance(root / ".hina" / "jobs.db")
    job = jm.get_job(params.job_id)
    if not job:
        return {"status": "error", "code": "JOB_NOT_FOUND", "error": f"Job '{params.job_id}' not found."}
    return {"status": "success", "job": job.model_dump()}


registry.register(
    ToolDefinition(
        name="workspace_async_job_status",
        display_name="Workspace: Async Job Status",
        description="Inspect current progress, status, outputs, and errors for any tracked background DevOps or render job.",
        parameters={
            "job_id": {"type": "string", "description": "Tracked job ID."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["job_id"],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
    ),
    workspace_async_job_status_handler,
)


# ── Tool 5: workspace_continuity_state ──────────────────────────────────────


class WorkspaceContinuityParams(BaseModel):
    model_config = {"extra": "ignore"}

    action: Literal["get", "update"] = Field("get", description="'get' to read continuity state or 'update' to store active context.")
    session_id: str = Field("default", max_length=120, description="Session identifier.")
    active_repo_dir: str | None = Field(None, max_length=400, description="Active repo folder path.")
    venv_python: str | None = Field(None, max_length=400, description="Active virtualenv python path.")
    last_topic: str | None = Field(None, max_length=200, description="Current workflow topic.")
    workspace_root: str | None = Field(None, max_length=500, description="Optional workspace root override.")


async def workspace_continuity_state_handler(params: WorkspaceContinuityParams) -> dict[str, Any]:
    root = _resolve_workspace_root(params.workspace_root)
    store = get_workspace_continuity_store(root)
    if params.action == "update":
        store.update_session_context(
            params.session_id,
            active_repo_dir=params.active_repo_dir,
            venv_python=params.venv_python,
            last_topic=params.last_topic,
        )
    return {"status": "success", **store.get_state(params.session_id)}


registry.register(
    ToolDefinition(
        name="workspace_continuity_state",
        display_name="Workspace: Session Continuity State",
        description="Read or update persistent multi-turn workspace continuity (active repo, .venv, toolchains, recent jobs & artifacts).",
        parameters={
            "action": {"type": "string", "enum": ["get", "update"], "description": "'get' or 'update'."},
            "session_id": {"type": "string", "description": "Continuity session ID."},
            "active_repo_dir": {"type": "string", "description": "Active repository path."},
            "venv_python": {"type": "string", "description": "Active virtualenv python path."},
            "last_topic": {"type": "string", "description": "Current workflow topic."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=[],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
    ),
    workspace_continuity_state_handler,
)
