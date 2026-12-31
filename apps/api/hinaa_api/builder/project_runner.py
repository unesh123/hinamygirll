"""Real build, test & runtime verification harness for Persistent Computer projects.

Runs real checks (`pytest`, Python AST compile check, JSON validation, optional
`tsc --noEmit` / `vite build`, and optional Playwright runtime/game check) and
returns truthful exit codes and stdout/stderr receipts.

Fail-closed rule: when `high_security=True`, untrusted project code execution
requires Docker and refuses to fall back to the host process.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from ..computer.service import PersistentComputerService, _safe_slug, get_computer_service
from ..sandbox.runtime_discovery import RuntimeDiscovery


def _scrubbed_env() -> dict[str, str]:
    keep = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    return env


def _run_cmd(cmd: list[str], cwd: Path, timeout: int = 45) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=_scrubbed_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        return {
            "command": cmd,
            "exit_code": int(proc.returncode),
            "passed": proc.returncode == 0,
            "duration_ms": int((time.monotonic() - t0) * 1000),
            "stdout": (proc.stdout or "")[-3000:],
            "stderr": (proc.stderr or "")[-2000:],
        }
    except subprocess.TimeoutExpired:
        return {
            "command": cmd,
            "exit_code": -1,
            "passed": False,
            "duration_ms": int((time.monotonic() - t0) * 1000),
            "stdout": "",
            "stderr": f"Timed out after {timeout}s",
        }
    except OSError as exc:
        return {
            "command": cmd,
            "exit_code": -1,
            "passed": False,
            "duration_ms": int((time.monotonic() - t0) * 1000),
            "stdout": "",
            "stderr": str(exc),
        }


def _static_integrity_check(proj_dir: Path) -> dict[str, Any]:
    """Validate JSON syntax and Python AST across every generated file."""
    errors: list[str] = []
    json_checked = 0
    py_checked = 0
    for fp in proj_dir.rglob("*"):
        if not fp.is_file():
            continue
        if "node_modules" in fp.parts or ".git" in fp.parts or "__pycache__" in fp.parts:
            continue
        rel = fp.relative_to(proj_dir).as_posix()
        if fp.suffix == ".json":
            json_checked += 1
            try:
                json.loads(fp.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{rel}: invalid JSON ({exc})")
        elif fp.suffix == ".py":
            py_checked += 1
            try:
                ast.parse(fp.read_text(encoding="utf-8"), filename=rel)
            except SyntaxError as exc:
                errors.append(f"{rel}:{exc.lineno}: Python SyntaxError ({exc.msg})")
    return {
        "passed": len(errors) == 0,
        "json_checked": json_checked,
        "python_checked": py_checked,
        "errors": errors,
    }


def _playwright_preview_check(html_path: Path, *, is_game: bool = False, screenshot_path: Path | None = None) -> dict[str, Any]:
    """Load preview HTML in headless Chromium and check errors, overflow, and optional canvas motion."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"status": "skipped", "reason": "playwright_not_installed", "passed": True}

    console_errors: list[str] = []
    page_errors: list[str] = []
    canvas_changed = None
    overflow_desktop = False
    overflow_mobile = False
    url = html_path.resolve().as_uri()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            page.goto(url, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(450)
            overflow_desktop = bool(
                page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 2")
            )
            if is_game:
                # Start the game, press movement keys, verify canvas actually animates
                start_btn = page.locator("button:has-text('Start'), button:has-text('Play'), #startBtn").first
                if start_btn.count() > 0:
                    start_btn.click(timeout=3000)
                    page.wait_for_timeout(250)
                before = page.evaluate(
                    "() => { const c = document.querySelector('canvas'); return c ? c.toDataURL('image/png').slice(0, 6000) : ''; }"
                )
                page.keyboard.down("ArrowRight")
                page.wait_for_timeout(450)
                page.keyboard.up("ArrowRight")
                page.keyboard.down("ArrowLeft")
                page.wait_for_timeout(350)
                page.keyboard.up("ArrowLeft")
                after = page.evaluate(
                    "() => { const c = document.querySelector('canvas'); return c ? c.toDataURL('image/png').slice(0, 6000) : ''; }"
                )
                canvas_changed = bool(before and after and before != after)

            if screenshot_path is not None:
                screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot_path), full_page=False)

            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(250)
            overflow_mobile = bool(
                page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 2")
            )
            browser.close()
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "passed": False, "reason": str(exc)[:300]}

    passed = (
        len(console_errors) == 0
        and len(page_errors) == 0
        and not overflow_desktop
        and not overflow_mobile
        and (canvas_changed is not False)
    )
    return {
        "status": "ok",
        "passed": passed,
        "console_errors": console_errors[:10],
        "page_errors": page_errors[:10],
        "overflow_desktop": overflow_desktop,
        "overflow_mobile": overflow_mobile,
        "canvas_changed": canvas_changed,
        "screenshot": str(screenshot_path) if screenshot_path and screenshot_path.is_file() else None,
    }


def _run_remote_sandbox_cmd(
    proj_dir: Path,
    cmd: list[str],
    *,
    project_id: str | None = None,
    timeout: int = 60,
) -> dict[str, Any] | None:
    """Execute `cmd` with a persistent-synced snapshot of `proj_dir` inside `HINAA_SANDBOX_URL`."""
    import httpx

    sandbox_url = (os.environ.get("HINAA_SANDBOX_URL") or "").strip().rstrip("/")
    if not sandbox_url:
        return None
    secret = (os.environ.get("SANDBOX_SECRET") or "").strip()
    # Canonical header matches infra/docker/sandbox_runner.py (`X-Sandbox-Token`).
    headers = {"X-Sandbox-Token": secret} if secret else {}
    files_payload: list[dict[str, str]] = []
    total_bytes = 0
    for fp in sorted(proj_dir.rglob("*")):
        if not fp.is_file() or fp.is_symlink():
            continue
        if any(part in {"node_modules", ".git", "__pycache__", ".venv"} for part in fp.parts):
            continue
        try:
            raw = fp.read_bytes()
        except Exception:
            continue
        if len(raw) > 2 * 1024 * 1024 or total_bytes + len(raw) > 28 * 1024 * 1024:
            continue
        total_bytes += len(raw)
        files_payload.append({"path": fp.relative_to(proj_dir).as_posix(), "content": raw.decode("utf-8", errors="replace")})
        if len(files_payload) >= 480:
            break
    body: dict[str, Any] = {"files": files_payload, "cmd": cmd, "timeout": max(1, min(timeout, 180))}
    if project_id:
        body["project_id"] = _safe_slug(project_id, "default")
    try:
        with httpx.Client(timeout=max(5.0, float(timeout) + 10.0)) as client:
            resp = client.post(
                f"{sandbox_url}/exec",
                json=body,
                headers=headers,
            )
        if resp.status_code != 200:
            return None
        data = resp.json()
        code = int(data.get("exit_code") if data.get("exit_code") is not None else -1)
        return {
            "status": "ok",
            "passed": code == 0,
            "exit_code": code,
            "stdout": str(data.get("stdout") or "")[-12_000:],
            "stderr": str(data.get("stderr") or "")[-12_000:],
            "timed_out": data.get("status") == "timeout",
            "backend": "remote_http_sandbox",
        }
    except Exception:
        return None


def _auto_publish_project_preview(proj_dir: Path, project_id: str) -> dict[str, Any] | None:
    """Auto-publish built `dist/` or standalone `preview.html` to `/p/<slug>/` live hosting."""
    from ..routers.web_v2_storage_router import _publish_site_files

    dist_dir = proj_dir / "dist"
    files_to_publish: list[dict[str, str]] = []
    if (dist_dir / "index.html").is_file():
        for fp in sorted(dist_dir.rglob("*")):
            if not fp.is_file() or fp.is_symlink():
                continue
            rel = fp.relative_to(dist_dir).as_posix()
            if fp.suffix.lower() in {".html", ".js", ".mjs", ".css", ".svg", ".json", ".txt", ".map"}:
                try:
                    files_to_publish.append({"path": rel, "content": fp.read_text(encoding="utf-8", errors="replace")})
                except Exception:
                    continue
    elif (proj_dir / "preview.html").is_file():
        files_to_publish.append({
            "path": "index.html",
            "content": (proj_dir / "preview.html").read_text(encoding="utf-8", errors="replace"),
        })
    if not files_to_publish:
        return None
    try:
        return _publish_site_files(files_to_publish, title=project_id, slug=project_id)
    except Exception:
        return None


def verify_computer_project(
    *,
    tenant_id: str,
    user_id: str,
    project_id: str,
    high_security: bool = False,
    run_playwright: bool = True,
    is_game: bool = False,
    screenshot_path: str | Path | None = None,
    computer: PersistentComputerService | None = None,
) -> dict[str, Any]:
    """Verify a Persistent Computer project with real static, pytest, TS/build, and Playwright checks."""
    svc = computer or get_computer_service()
    pid = _safe_slug(project_id)
    proj_dir = svc._files_dir(tenant_id, user_id, pid)
    if not proj_dir.is_dir():
        return {"status": "error", "passed": False, "error": f"Project '{pid}' not found."}

    static = _static_integrity_check(proj_dir)
    pytest_res: dict[str, Any] = {"status": "skipped", "reason": "no_tests_dir", "passed": True}
    frontend_res: dict[str, Any] = {"status": "skipped", "reason": "node_modules_not_installed", "passed": True}
    playwright_res: dict[str, Any] = {"status": "skipped", "reason": "not_requested_or_no_preview", "passed": True}

    backend_mode = "local_trusted_owner"
    if (proj_dir / "tests").is_dir():
        if high_security:
            remote_pytest = _run_remote_sandbox_cmd(proj_dir, ["pytest", "-q"], project_id=pid, timeout=60)
            if remote_pytest is not None:
                backend_mode = "remote_http_sandbox"
                pytest_res = remote_pytest
            elif not RuntimeDiscovery.probe_docker():
                return {
                    "status": "blocked",
                    "passed": False,
                    "backend": "docker_required_unavailable",
                    "error": "high_security=True requires Docker or HINAA_SANDBOX_URL, neither is available. Refusing silent host execution.",
                    "static": static,
                }
            else:
                backend_mode = "docker"
                # Run pytest inside isolated read-only/network-none Docker container
                pytest_res = _run_cmd(
                    [
                        "docker", "run", "--rm",
                        "--memory=512m", "--pids-limit=64",
                        "--security-opt=no-new-privileges",
                        "--cap-drop=ALL", "--network=none",
                        "-v", f"{proj_dir.resolve()}:/work:ro",
                        "-w", "/work",
                        "python:3.11-slim",
                        "pytest", "-q",
                    ],
                    cwd=proj_dir,
                    timeout=60,
                )
                pytest_res["status"] = "ok"
        else:
            # Prefer isolated remote HTTP sandbox when available; fall back to temp-copied local pytest.
            remote_pytest = _run_remote_sandbox_cmd(proj_dir, ["pytest", "-q"], project_id=pid, timeout=45)
            if remote_pytest is not None:
                backend_mode = "remote_http_sandbox"
                pytest_res = remote_pytest
            else:
                # Copy to isolated temp directory so SQLite test artifacts don't pollute project workspace
                with tempfile.TemporaryDirectory(prefix="hina_pytest_") as td:
                    tmp_proj = Path(td) / pid
                    shutil.copytree(proj_dir, tmp_proj, ignore=shutil.ignore_patterns("node_modules", ".git", "__pycache__"))
                    res = _run_cmd([sys.executable, "-m", "pytest", "-q"], cwd=tmp_proj, timeout=45)
                    pytest_res = {"status": "ok", **res}

    # Real TypeScript & Vite build ONLY if node_modules actually exists (never fake success)
    tsc_bin = proj_dir / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
    vite_bin = proj_dir / "node_modules" / ".bin" / ("vite.cmd" if os.name == "nt" else "vite")
    if tsc_bin.is_file() and vite_bin.is_file():
        tsc_r = _run_cmd([str(tsc_bin), "--noEmit"], cwd=proj_dir, timeout=60)
        vite_r = _run_cmd([str(vite_bin), "build"], cwd=proj_dir, timeout=90) if tsc_r["passed"] else {"passed": False, "skipped": True}
        frontend_res = {
            "status": "ok",
            "passed": bool(tsc_r["passed"] and vite_r["passed"]),
            "tsc": tsc_r,
            "vite": vite_r,
        }

    # Runtime Playwright check on standalone preview.html or dist/index.html
    preview_candidate = None
    for rel in ("preview.html", "dist/index.html"):
        c = proj_dir / rel
        if c.is_file():
            preview_candidate = c
            break
    if run_playwright and preview_candidate is not None:
        playwright_res = _playwright_preview_check(
            preview_candidate,
            is_game=is_game,
            screenshot_path=Path(screenshot_path) if screenshot_path else None,
        )

    passed = bool(
        static["passed"]
        and pytest_res["passed"]
        and frontend_res["passed"]
        and playwright_res["passed"]
    )
    preview_info = _auto_publish_project_preview(proj_dir, pid) if passed else None
    return {
        "status": "ok",
        "project_id": pid,
        "execution_backend": backend_mode,
        "passed": passed,
        "static": static,
        "pytest": pytest_res,
        "frontend_build": frontend_res,
        "playwright": playwright_res,
        "preview": preview_info,
    }
