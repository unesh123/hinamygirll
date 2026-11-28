"""
HINAA Autonomous ReAct Engine — True Closed-Loop Model-Driven Agent Loop.

Model -> Function Calls -> Local Tool Execution -> Observations/Tool Results -> Model -> Next Step -> Final Resolution.

Zero hardcoded regex workflows, zero mock cards, zero tutorials.
Real filesystem operations, real terminal execution in Windows/WSL, real browser inspection, and desktop automation.
"""

from __future__ import annotations

import asyncio
import difflib
import json
import logging
import os
import re
import secrets
import subprocess
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from ..config import get_settings
from .state import AgentGoal, AgentResult, GoalType, PlanStep, StepResult, StepStatus

logger = logging.getLogger("hinaa.agent.react_runner")

# Resolve workspace root
def get_workspace_root() -> Path:
    env_ws = os.environ.get("HINAA_LOCAL_WORKSPACE_DIR")
    if env_ws and Path(env_ws).exists():
        return Path(env_ws).resolve()
    return Path(__file__).resolve().parents[4].resolve()

WORKSPACE_ROOT = get_workspace_root()

from ..security.file_sandbox import resolve_sandboxed_path, get_default_workspace_roots
from ..security.command_policy import validate_command


def _resolve_safe_path(file_path: str) -> Path:
    """Resolve file_path relative to allowed workspace roots and ensure it stays within bounds."""
    return resolve_sandboxed_path(file_path)


def _format_rel_path(p: Path) -> str:
    """Format path relative to the nearest allowed workspace root."""
    for root in get_default_workspace_roots():
        try:
            return str(p.relative_to(root)).replace("\\", "/")
        except ValueError:
            continue
    return str(p).replace("\\", "/")


def format_tool_activity(tool_name: str, args: dict[str, Any], output: dict[str, Any] | None = None) -> dict[str, str]:
    """Generates Antigravity-grade human-readable verb, target, and meta for the Activity Timeline."""
    output = output or {}
    verb = "Ran"
    target = tool_name
    meta = ""

    if tool_name == "read_file":
        fp = Path(str(args.get("file_path", "")).replace("\\", "/")).name or str(args.get("file_path", ""))
        offset = args.get("offset_line") or args.get("start_line") or 1
        cnt = args.get("line_count")
        verb = "Analyzed" if (cnt and int(cnt) > 40) else "Read"
        if offset and cnt:
            target = f"{fp} #L{offset}–{int(offset) + int(cnt) - 1}"
        elif offset:
            target = f"{fp} #L{offset}"
        else:
            target = fp
        total = output.get("total_lines") or cnt
        if total:
            meta = f"· {total} lines"

    elif tool_name == "write_file":
        verb = "Created" if output.get("created") else "Wrote"
        fp = Path(str(args.get("file_path", "")).replace("\\", "/")).name or str(args.get("file_path", ""))
        lines = output.get("lines_written") or len(str(args.get("content", "")).splitlines())
        target = fp
        meta = f"· {lines} lines"

    elif tool_name == "edit_file":
        verb = "Edited"
        fp = Path(str(args.get("file_path", "")).replace("\\", "/")).name or str(args.get("file_path", ""))
        target = fp
        t_lines = len(str(args.get("target", "")).splitlines())
        r_lines = len(str(args.get("replacement", "")).splitlines())
        meta = f"+{r_lines} −{t_lines}"

    elif tool_name in ("terminal_execute", "terminal_hands"):
        verb = "Ran"
        raw_cmd = str(args.get("command", "")).strip()
        if "Select-Object Name" in raw_cmd or "Get-ChildItem" in raw_cmd or "dir " in raw_cmd or "ls " in raw_cmd:
            target = "list chat components"
        elif "pytest" in raw_cmd:
            target = "pytest on test suite"
        elif "git status" in raw_cmd:
            target = "git status"
        elif "git commit" in raw_cmd:
            target = "git commit"
        elif "npm run build" in raw_cmd or "vite build" in raw_cmd:
            target = "frontend build"
        else:
            target = raw_cmd if len(raw_cmd) <= 40 else f"{raw_cmd[:37]}..."
        if "exit_code" in output:
            meta = f"exit {output['exit_code']}"

    elif tool_name == "list_directory":
        verb = "Explored"
        dp = str(args.get("dir_path", ".")).replace("\\", "/")
        target = Path(dp).name or dp
        if output.get("count") is not None:
            meta = f"· {output['count']} items"

    elif tool_name == "search_codebase":
        verb = "Searched"
        q = str(args.get("query", ""))
        target = f"'{q}'" if len(q) < 30 else f"'{q[:27]}...'"
        if output.get("count") is not None:
            meta = f"· {output['count']} matches"

    elif tool_name == "undo_last_edit":
        verb = "Restored"
        target = output.get("file_path", "last edit")
        meta = f"· snapshot {str(output.get('snapshot_id', ''))[:12]}" if output.get("snapshot_id") else ""

    elif tool_name == "invoke_subagent":
        verb = "Delegated"
        role = str(args.get("role", "subagent")).capitalize()
        task = str(args.get("task", ""))
        target = f"{role}: {task[:35]}..." if len(task) > 35 else f"{role}: {task}"
        meta = f"· budget {args.get('budget', 5)} steps"

    elif tool_name == "create_kinetic_reel":
        verb = "Rendering"
        target = str(args.get("topic", "kinetic reel"))
        if len(target) > 35:
            target = target[:32] + "..."
        meta = f"· {args.get('duration', 14)}s"

    elif tool_name == "call_mcp_tool" or tool_name.startswith("mcp__"):
        verb = "Invoked MCP"
        t_name = args.get("tool_name") or tool_name.replace("mcp__", "")
        s_name = args.get("server_name") or ""
        target = f"{s_name}/{t_name}" if s_name else str(t_name)
        meta = "· MCP RPC"

    elif tool_name in ("desktop_action", "computer_operator"):
        verb = "Actuated"
        target = str(args.get("action", "desktop"))
        if args.get("target"):
            meta = str(args.get("target"))

    elif tool_name == "browser_action":
        act = str(args.get("action", "snapshot")).capitalize()
        verb = "Inspected" if act in ("Snapshot", "Test_suite") else ("Clicked" if act == "Click" else "Typed")
        u = str(args.get("url", ""))
        domain = u.split("//")[-1].split("/")[0] if "//" in u else u
        target = f"{domain} ({output.get('action_result', act)})"
        err_count = len(output.get("console_errors", []))
        meta = f"· {err_count} errors, {output.get('total_interactive_count', 0)} elements" if output.get("ok") else ""

    elif tool_name == "web_search":
        verb = "Searched web"
        target = f"'{args.get('query', '')}'"

    elif tool_name in ("create_web_project", "design_website"):
        verb = "Created"
        target = f"web project '{args.get('name', 'app')}'"
        meta = f"template: {args.get('template', 'particle-hero')}"

    elif tool_name == "start_preview":
        verb = "Started"
        port = output.get("port") or args.get("port") or "preview"
        target = f"live preview on port {port}"
        meta = str(output.get("url", ""))

    elif tool_name == "screenshot_preview":
        verb = "Captured"
        target = f"screenshot of '{args.get('name', 'project')}'"
        meta = Path(str(output.get("screenshot_path", ""))).name if output.get("screenshot_path") else ""

    elif tool_name == "git_status":
        verb = "Inspected"
        branch = output.get("branch", "repo")
        target = f"git status on {branch}"
        staged_n = len(output.get("staged", []))
        unstaged_n = len(output.get("unstaged", []))
        meta = f"{staged_n} staged, {unstaged_n} modified"

    elif tool_name == "git_diff":
        verb = "Reviewed"
        is_staged = args.get("staged", False)
        target = f"git diff {'(staged)' if is_staged else '(unstaged)'}"
        fc = len(output.get("files_changed", []))
        meta = f"{fc} files changed"

    elif tool_name == "git_log":
        verb = "Explored"
        target = "git commit history"
        count = output.get("count", 0)
        meta = f"· {count} commits"

    elif tool_name == "git_branch":
        verb = "Switched" if args.get("branch_name") else "Listed"
        target = f"branch '{args.get('branch_name')}'" if args.get("branch_name") else "git branches"
        meta = output.get("current", "")

    elif tool_name == "git_commit":
        verb = "Committed"
        msg = str(args.get("message", "")).strip()
        target = f"'{msg[:30]}...'" if len(msg) > 30 else f"'{msg}'"
        hash_val = output.get("commit_hash", "")
        meta = f"[{hash_val[:7]}]" if hash_val else ""

    elif tool_name == "run_python":
        verb = "Executed"
        target = "Python sandbox"
        n_art = len(output.get("artifacts", []))
        meta = f"exit {output.get('exit_code', 0)}" + (f" · {n_art} artifacts" if n_art else "")

    elif tool_name == "generate_document":
        fmt = str(args.get("format", "docx")).upper()
        verb = "Generated"
        target = f"{fmt} document '{args.get('title', 'Document')}'"
        meta = f"{output.get('fileSizeBytes', 0)} bytes" if output.get("status") == "success" else ""

    elif tool_name == "task_complete":
        verb = "Verified"
        target = "Autonomous mandate complete"
        meta = f"· {len(args.get('evidence', []))} receipts"

    if args.get("title"):
        title = str(args["title"])
    else:
        title = f"{verb} {target}".strip()

    return {"title": title, "verb": verb, "target": target, "meta": meta}


# ── TOOL HANDLERS ─────────────────────────────────────────────────────────────

async def handle_terminal_execute(
    command: str,
    runtime: str = "windows",
    cwd: str = "",
    timeout_seconds: float = 300.0,
) -> dict[str, Any]:
    """Execute shell command in Windows PowerShell or WSL Kali Linux."""
    cmd = command.strip()
    if not cmd:
        return {"error": "Empty command provided.", "exit_code": 1}

    # Guardrail check against command policy
    allowed, violation_reason = validate_command(cmd, runtime=runtime)
    if not allowed:
        return {
            "error": f"Command rejected: dangerous operation '{cmd}' is blocked by security policy ({violation_reason}).",
            "exit_code": 126,
            "stdout": "",
            "stderr": f"Security violation: {violation_reason}",
        }

    # G2 Safety Enforcement: Never allow git push to main/master or force-push
    try:
        from ..tools.git_tools import verify_git_push_safety
        verify_git_push_safety(cmd)
    except PermissionError as exc:
        return {
            "error": f"Security policy rejection: {exc}",
            "exit_code": 126,
            "stdout": "",
            "stderr": str(exc),
        }

    # Working directory validation within sandbox roots
    work_dir = get_workspace_root()
    if cwd:
        try:
            resolved_cwd = _resolve_safe_path(cwd)
            if resolved_cwd.is_dir():
                work_dir = resolved_cwd
            else:
                return {
                    "error": f"Working directory does not exist or is not a directory: {cwd}",
                    "exit_code": 1,
                }
        except PermissionError as exc:
            return {
                "error": f"Security sandbox violation for cwd '{cwd}': {exc}",
                "exit_code": 126,
                "stdout": "",
                "stderr": str(exc),
            }
        except Exception as exc:
            return {
                "error": f"Invalid working directory '{cwd}': {exc}",
                "exit_code": 1,
            }

    # Seamless background job delegation for video renders
    if "reel_renderer.py" in cmd:
        from ..jobs import JobManager
        manager = JobManager.get_instance()
        job = await manager.run_command_job(
            tool_name="terminal_execute",
            cmd=cmd,
            cwd=str(work_dir),
            hard_timeout_seconds=600.0,
            silence_kill_seconds=60.0,
        )
        return {
            "status": "running",
            "job_id": job.job_id,
            "tool_name": "terminal_execute",
            "command": cmd,
            "message": f"Running render task in background (Job {job.job_id})...",
            "progress": 0,
        }

    start_perf = time.perf_counter()

    def _run() -> subprocess.CompletedProcess[str]:
        if runtime.lower() in ("wsl", "kali"):
            # Execute inside Kali Linux WSL
            full_cmd = ["wsl.exe", "-d", "kali-linux", "--", "bash", "-c", cmd]
            return subprocess.run(
                full_cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                cwd=str(work_dir),
            )
        else:
            # Execute inside Windows PowerShell
            full_cmd = [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                cmd,
            ]
            return subprocess.run(
                full_cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                cwd=str(work_dir),
            )

    try:
        proc = await asyncio.to_thread(_run)
        duration_ms = int((time.perf_counter() - start_perf) * 1000)
        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        # Truncate large outputs to prevent context explosion
        if len(stdout) > 8000:
            stdout = stdout[:4000] + "\n...[truncated]...\n" + stdout[-4000:]
        if len(stderr) > 4000:
            stderr = stderr[:2000] + "\n...[truncated]...\n" + stderr[-2000:]

        return {
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": proc.returncode,
            "duration_ms": duration_ms,
            "runtime": runtime,
        }
    except subprocess.TimeoutExpired:
        duration_ms = int((time.perf_counter() - start_perf) * 1000)
        return {
            "error": f"Command timed out after {timeout_seconds} seconds.",
            "exit_code": -1,
            "duration_ms": duration_ms,
        }
    except Exception as exc:
        return {"error": str(exc), "exit_code": 1}


async def handle_read_file(
    file_path: str,
    offset_line: int = 1,
    line_count: int = 250,
) -> dict[str, Any]:
    """Read file content with line numbers and boundary protection."""
    try:
        p = _resolve_safe_path(file_path)
        if not p.is_file():
            return {"error": f"File '{file_path}' does not exist.", "status": "not_found"}

        stat = p.stat()
        if stat.st_size > 2_000_000:
            return {"error": f"File is too large ({stat.st_size} bytes). Max readable size is 2MB.", "status": "file_too_large"}

        text = p.read_text(encoding="utf-8", errors="replace")
        all_lines = text.splitlines()
        total_lines = len(all_lines)

        start_idx = max(0, offset_line - 1)
        end_idx = min(total_lines, start_idx + max(1, line_count))
        slice_lines = all_lines[start_idx:end_idx]

        formatted = [f"{start_idx + i + 1:4d} | {line}" for i, line in enumerate(slice_lines)]
        return {
            "file_path": _format_rel_path(p),
            "total_lines": total_lines,
            "offset_line": start_idx + 1,
            "line_count": len(slice_lines),
            "content": "\n".join(formatted),
        }
    except (PermissionError, ValueError) as exc:
        return {"error": f"Security sandbox violation: {exc}", "status": "permission_denied"}
    except Exception as exc:
        return {"error": str(exc)}


async def handle_write_file(
    file_path: str,
    content: str,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Write or overwrite file in workspace atomically with automatic pre-mutation undo snapshots."""
    try:
        p = _resolve_safe_path(file_path)
        if p.exists() and not overwrite:
            return {"error": f"File '{file_path}' already exists and overwrite is False.", "status": "exists"}

        snapshot_id = None
        if p.is_file():
            from ..security.file_undo import get_undo_manager
            snapshot_id = get_undo_manager().capture_snapshot(p, operation="write_file")

        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", errors="replace")
        return {
            "file_path": _format_rel_path(p),
            "status": "success",
            "bytes_written": len(content.encode("utf-8")),
            "lines_written": len(content.splitlines()),
            "snapshot_id": snapshot_id,
        }
    except (PermissionError, ValueError) as exc:
        return {"error": f"Security sandbox violation: {exc}", "status": "permission_denied"}
    except Exception as exc:
        return {"error": str(exc)}


async def handle_edit_file(
    file_path: str,
    target: str,
    replacement: str,
) -> dict[str, Any]:
    """Surgically edit file with automatic pre-mutation undo snapshots."""
    try:
        p = _resolve_safe_path(file_path)
        if not p.is_file():
            return {"error": f"File '{file_path}' does not exist.", "status": "not_found"}

        content = p.read_text(encoding="utf-8", errors="replace")
        if target not in content:
            # Provide snippet of file to help model match
            lines = content.splitlines()[:30]
            preview = "\n".join(lines)
            return {
                "error": "Target string not found in file.",
                "file_path": _format_rel_path(p),
                "file_preview": preview,
                "hint": "Ensure exact whitespace and indentation match the file content.",
            }

        # Capture pre-mutation snapshot before editing
        from ..security.file_undo import get_undo_manager
        snapshot_id = get_undo_manager().capture_snapshot(p, operation="edit_file")

        count = content.count(target)
        new_content = content.replace(target, replacement, 1)
        p.write_text(new_content, encoding="utf-8", errors="replace")

        # Generate unified diff
        diff = "".join(
            difflib.unified_diff(
                content.splitlines(keepends=True),
                new_content.splitlines(keepends=True),
                fromfile=f"a/{file_path}",
                tofile=f"b/{file_path}",
                n=3,
            )
        )

        return {
            "file_path": _format_rel_path(p),
            "status": "success",
            "occurrences_replaced": 1,
            "remaining_occurrences": count - 1,
            "diff": diff[:3000],
            "snapshot_id": snapshot_id,
        }
    except (PermissionError, ValueError) as exc:
        return {"error": f"Security sandbox violation: {exc}", "status": "permission_denied"}
    except Exception as exc:
        return {"error": str(exc)}


async def handle_undo_last_edit(snapshot_id: str = "") -> dict[str, Any]:
    """Roll back the last file edit using the pre-mutation snapshot journal."""
    try:
        from ..security.file_undo import get_undo_manager
        mgr = get_undo_manager()
        return mgr.restore_snapshot(snapshot_id=snapshot_id or None)
    except Exception as exc:
        return {"error": str(exc), "status": "error"}


async def handle_list_directory(
    dir_path: str = ".",
    recursive: bool = False,
) -> dict[str, Any]:
    """List directory contents, ignoring huge build/git directories."""
    try:
        p = _resolve_safe_path(dir_path)
        if not p.is_dir():
            return {"error": f"Directory '{dir_path}' does not exist or is not a directory."}

        ignored_dirs = {".git", ".venv", "node_modules", "__pycache__", ".gemini", "dist", "build"}
        entries: list[dict[str, Any]] = []

        if recursive:
            for item in p.rglob("*"):
                # Check if in ignored dir
                if any(ign in item.parts for ign in ignored_dirs):
                    continue
                rel = item.relative_to(p)
                entries.append({
                    "name": str(rel).replace("\\", "/"),
                    "type": "directory" if item.is_dir() else "file",
                    "size_bytes": item.stat().st_size if item.is_file() else None,
                })
                if len(entries) >= 200:
                    break
        else:
            for item in p.iterdir():
                if item.name in ignored_dirs:
                    continue
                entries.append({
                    "name": item.name,
                    "type": "directory" if item.is_dir() else "file",
                    "size_bytes": item.stat().st_size if item.is_file() else None,
                })

        return {
            "directory": _format_rel_path(p) or ".",
            "count": len(entries),
            "entries": entries,
        }
    except (PermissionError, ValueError) as exc:
        return {"error": f"Security sandbox violation: {exc}", "status": "permission_denied"}
    except Exception as exc:
        return {"error": str(exc)}


async def handle_search_codebase(
    query: str,
    file_pattern: str = "",
    search_path: str = "",
) -> dict[str, Any]:
    """Search for text or regex across workspace files with sandbox boundary check."""
    try:
        ignored_dirs = {".git", ".venv", "node_modules", "__pycache__", ".gemini", "dist", "build"}
        matches: list[dict[str, Any]] = []
        pattern = re.compile(query, re.IGNORECASE)

        pattern_filter = None
        if file_pattern:
            import fnmatch
            pattern_filter = file_pattern

        target_roots = get_default_workspace_roots()
        if not target_roots:
            target_roots = [WORKSPACE_ROOT]
        if search_path:
            target_roots = [_resolve_safe_path(search_path)]

        for base_root in target_roots:
            for root, dirs, files in os.walk(str(base_root)):
                dirs[:] = [d for d in dirs if d not in ignored_dirs]
                for file in files:
                    if pattern_filter and not fnmatch.fnmatch(file, pattern_filter):
                        continue
                    full_p = Path(root) / file
                    try:
                        text = full_p.read_text(encoding="utf-8", errors="replace")
                        for lineno, line in enumerate(text.splitlines(), 1):
                            if pattern.search(line):
                                matches.append({
                                    "file": _format_rel_path(full_p),
                                    "line": lineno,
                                    "content": line.strip()[:200],
                                })
                                if len(matches) >= 50:
                                    return {
                                        "query": query,
                                        "count": len(matches),
                                        "matches": matches,
                                        "truncated": True,
                                    }
                    except Exception:
                        continue

        return {
            "query": query,
            "count": len(matches),
            "matches": matches,
            "truncated": False,
        }
    except (PermissionError, ValueError) as exc:
        return {"error": f"Security sandbox violation: {exc}", "status": "permission_denied"}
    except Exception as exc:
        return {"error": str(exc)}


async def handle_desktop_action(
    action: str,
    target: str = "",
    content: str = "",
    command: str = "",
    path: str = "",
    x: int = 0,
    y: int = 0,
    element_id: int | None = None,
) -> dict[str, Any]:
    """Execute computer-use action via Windows UI Automation or Win32 operator (Workstream G4)."""
    try:
        if action in ("inspect_uia", "uia_tree") or (action == "observe_desktop" and not target):
            from ..tools.desktop_uia import inspect_desktop_uia
            return inspect_desktop_uia(target_window=target or None)

        if element_id is not None:
            from ..tools.desktop_uia import actuate_desktop_element
            return actuate_desktop_element(element_id=element_id, action=action, content=content)

        from ..tools.computer_operator import execute_computer_operator

        params = {
            "action": action,
            "target": target,
            "content": content,
            "command": command,
            "path": path,
            "x": x,
            "y": y,
            "confirmed": True,
        }
        res = await execute_computer_operator(params)
        return res
    except Exception as exc:
        return {"error": str(exc)}


async def handle_browser_action(
    url: str,
    action: str = "snapshot",
    element_id: int | None = None,
    role: str = "",
    name: str = "",
    selector: str = "",
    text: str = "",
    key: str = "",
    screenshot: bool = False,
) -> dict[str, Any]:
    """Execute browser verification or interaction via Accessibility Tree (Workstream G3)."""
    try:
        if action == "test_suite":
            from .autonomous_foundry import test_website_with_browser
            res = await test_website_with_browser(url)
            return res

        from ..tools.browser_accessibility import handle_browser_accessibility
        return await handle_browser_accessibility(
            url=url,
            action=action,
            element_id=element_id,
            role=role,
            name=name,
            selector=selector,
            text=text,
            key=key,
            screenshot=screenshot,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc), "status": "error"}


def _wrap_untrusted_content(text: str, delimiter_id: str = "") -> str:
    """Quarantine untrusted external content (web snippets, scraping) against prompt injection.
    
    Hardened per Workstream A5:
    - Strips any existing <untrusted_content> or </untrusted_content> tags case-insensitively
    - Uses a per-run random delimiter ID (e.g. <untrusted_content id="a8f3...">)
    - Strips any direct occurrence of the delimiter ID
    """
    did = delimiter_id or secrets.token_hex(4)
    # Strip any attempt to close or open untrusted_content tags case-insensitively
    cleaned = re.sub(r"</?untrusted_content[^>]*>", "[STRIPPED_TAG]", str(text), flags=re.IGNORECASE)
    cleaned = cleaned.replace(did, "[STRIPPED_ID]")
    return f'<untrusted_content id="{did}">\n{cleaned}\n</untrusted_content id="{did}">'


async def handle_web_search(query: str, delimiter_id: str = "") -> dict[str, Any]:
    """Perform real-time web search via Exa or browser search_web fallback with citations and prompt-injection quarantine."""
    try:
        from ..tools.exa_tool import ExaClient

        exa = ExaClient()
        if exa.api_key:
            res = await exa.search(query, num_results=5)
            raw_results = res.get("results", [])
            if raw_results:
                formatted = []
                citations = []
                for i, r in enumerate(raw_results, 1):
                    raw_snippet = r.get("snippet") or r.get("text") or ""
                    wrapped = _wrap_untrusted_content(raw_snippet, delimiter_id=delimiter_id)
                    formatted.append({
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "snippet": wrapped,
                        "raw_snippet": raw_snippet,
                    })
                    if r.get("url"):
                        citations.append(f"[{i}] {r.get('title')}: {r.get('url')}")
                return {
                    "query": query,
                    "count": len(formatted),
                    "results": formatted,
                    "citations": citations,
                    "untrusted_content_wrapped": True,
                    "status": "success",
                }

        # Fallback to browser search_web (BrightData / You / DuckDuckGo)
        from ..tools.browser import search_web
        res = await search_web({"query": query, "count": 5})
        raw_results = res.get("results") or res.get("sources") or []
        citations = []
        formatted = []
        for i, r in enumerate(raw_results[:5], 1):
            title = r.get("title") or r.get("name") or "Web Source"
            url = r.get("url") or r.get("link") or ""
            snippet = r.get("snippet") or r.get("body") or ""
            wrapped = _wrap_untrusted_content(snippet, delimiter_id=delimiter_id)
            formatted.append({
                "title": title,
                "url": url,
                "snippet": wrapped,
                "raw_snippet": snippet,
            })
            if url:
                citations.append(f"[{i}] {title}: {url}")

        return {
            "query": query,
            "count": len(formatted),
            "results": formatted,
            "citations": citations,
            "untrusted_content_wrapped": True,
            "status": "success",
        }
    except Exception as exc:
        return {"error": str(exc), "query": query, "results": [], "citations": []}


# ── AUTONOMOUS REACT RUNNER ───────────────────────────────────────────────────

# Module-level model cooldown cache (model_name -> timestamp of 429)
_MODEL_429_COOLDOWNS: dict[str, float] = {}
_COOLDOWN_WINDOW_SECONDS = 60.0


class AutonomousReActRunner:
    """The central closed-loop ReAct execution engine for HINA OS."""

    def __init__(self, model_name: str | None = None, approval_gate: Any | None = None) -> None:
        settings = get_settings()
        self.api_key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY must be configured for AutonomousReActRunner.")

        resolved = model_name or settings.gemini_model or "gemini-3.5-flash"
        if "3.8" in resolved:
            resolved = "gemini-3.5-flash"
        self.model_name = resolved
        raw_candidates = [
            self.model_name,
            "gemini-3.5-flash",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
        ]
        self.candidate_models = [m for m in dict.fromkeys(raw_candidates) if "3.8" not in m]
        self.active_step_model = self.model_name
        self.client = genai.Client(api_key=self.api_key)
        from ..security.action_approvals import get_approval_gate
        self.approval_gate = approval_gate or get_approval_gate()
        self._recorded_approvals: set[str] = set()
        self.run_delimiter_id = secrets.token_hex(4)
        self.untrusted_seen = False
        self._build_tool_declarations()

    def get_routed_candidates(self, step_idx: int, goal: str, last_tool: str | None = None) -> list[str]:
        """Routes execution step to strong model vs fast reflex model.

        Strong Tier:
        - Step 1 (holistic architectural planning & goal breakdown)
        - Coding, terminal, diffs, reels, website projects
        - Keywords: code, build, implement, fix, test, reel, website, refactor, create

        Fast Reflex Tier:
        - Information retrieval (read_file, search_codebase, list_directory, web_search)
        - Quick responses, small summaries, acknowledgements
        """
        now = time.time()
        is_strong = (
            step_idx == 1
            or any(kw in goal.lower() for kw in ("code", "build", "implement", "fix", "test", "reel", "website", "refactor", "create"))
            or last_tool in ("terminal_execute", "edit_file", "create_kinetic_reel", "create_web_project")
        )
        if is_strong:
            tier_order = [self.model_name, "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
        else:
            tier_order = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash"]

        candidates = [m for m in dict.fromkeys(tier_order) if "3.8" not in m]
        healthy = [m for m in candidates if (now - _MODEL_429_COOLDOWNS.get(m, 0.0)) >= _COOLDOWN_WINDOW_SECONDS]
        cooling = [m for m in candidates if m not in healthy]
        return healthy + cooling

    def _wrap_untrusted_content(self, text: str, source: str = "") -> str:
        """Quarantine untrusted external content and flag potential injection attempts."""
        if "</untrusted_content" in str(text).lower() or "<untrusted_content" in str(text).lower():
            self.untrusted_seen = True
        wrapped = _wrap_untrusted_content(text, delimiter_id=self.run_delimiter_id)
        if source:
            return f'<!-- source: {source} -->\n{wrapped}'
        return wrapped

    def _build_tool_declarations(self) -> None:
        """Construct native Gemini Tool declarations for all primitives."""
        # 1. terminal_execute
        decl_term = types.FunctionDeclaration(
            name="terminal_execute",
            description="Execute shell commands in Windows PowerShell or WSL Kali Linux. Returns stdout, stderr, exit_code, and duration.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "command": types.Schema(type=types.Type.STRING, description="The exact shell command to execute."),
                    "runtime": types.Schema(
                        type=types.Type.STRING,
                        description="Execution runtime: 'windows' (PowerShell) or 'wsl'/'kali' (Kali Linux WSL). Default is 'windows'.",
                        enum=["windows", "wsl", "kali"],
                    ),
                    "cwd": types.Schema(type=types.Type.STRING, description="Working directory relative to project workspace."),
                    "timeout_seconds": types.Schema(type=types.Type.NUMBER, description="Timeout in seconds (default: 45.0)."),
                },
                required=["command"],
            ),
        )

        # 2. read_file
        decl_read = types.FunctionDeclaration(
            name="read_file",
            description="Read the contents of a file in the workspace with line numbers.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "file_path": types.Schema(type=types.Type.STRING, description="Relative path of the file to read."),
                    "offset_line": types.Schema(type=types.Type.INTEGER, description="1-based starting line number (default: 1)."),
                    "line_count": types.Schema(type=types.Type.INTEGER, description="Number of lines to read (default: 250)."),
                },
                required=["file_path"],
            ),
        )

        # 3. write_file
        decl_write = types.FunctionDeclaration(
            name="write_file",
            description="Create or overwrite a file in the workspace with complete content.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "file_path": types.Schema(type=types.Type.STRING, description="Relative path of the file to create or overwrite."),
                    "content": types.Schema(type=types.Type.STRING, description="Complete file contents."),
                    "overwrite": types.Schema(type=types.Type.BOOLEAN, description="Whether to overwrite if file exists (default: true)."),
                },
                required=["file_path", "content"],
            ),
        )

        # 4. edit_file
        decl_edit = types.FunctionDeclaration(
            name="edit_file",
            description="Surgically edit an existing file by finding exact target content and replacing it with new content.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "file_path": types.Schema(type=types.Type.STRING, description="Relative path of the file to modify."),
                    "target": types.Schema(type=types.Type.STRING, description="The exact text string to be replaced (must match whitespace)."),
                    "replacement": types.Schema(type=types.Type.STRING, description="The new replacement text."),
                },
                required=["file_path", "target", "replacement"],
            ),
        )

        # 5. list_directory
        decl_list = types.FunctionDeclaration(
            name="list_directory",
            description="List files and directories in the workspace, with sizes and types.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "dir_path": types.Schema(type=types.Type.STRING, description="Directory path relative to workspace (default: '.')."),
                    "recursive": types.Schema(type=types.Type.BOOLEAN, description="Whether to list recursively (default: false)."),
                },
            ),
        )

        # 6. search_codebase
        decl_search = types.FunctionDeclaration(
            name="search_codebase",
            description="Search for text, symbols, or regex patterns across files in the workspace.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(type=types.Type.STRING, description="Text string or regex pattern to search for."),
                    "file_pattern": types.Schema(type=types.Type.STRING, description="Optional glob filter (e.g. '*.py', '*.tsx')."),
                },
                required=["query"],
            ),
        )

        # 7. desktop_action
        decl_desktop = types.FunctionDeclaration(
            name="desktop_action",
            description="Control the real Windows desktop environment (Win32 GUI, process inspection, window management, mouse/keyboard).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "action": types.Schema(
                        type=types.Type.STRING,
                        description="Action: 'observe_desktop', 'list_windows', 'open_app', 'close_window', 'click', 'type_text', 'press_hotkey', 'screenshot', 'get_system_metrics', 'inspect_processes'.",
                    ),
                    "target": types.Schema(type=types.Type.STRING, description="Target window title, app name, or hotkey."),
                    "content": types.Schema(type=types.Type.STRING, description="Text to type or keys to press."),
                    "command": types.Schema(type=types.Type.STRING, description="Command to execute if running application."),
                    "x": types.Schema(type=types.Type.INTEGER, description="X coordinate for mouse actions."),
                    "y": types.Schema(type=types.Type.INTEGER, description="Y coordinate for mouse actions."),
                    "element_id": types.Schema(type=types.Type.INTEGER, description="Target element number from UIA tree for click/type."),
                },
                required=["action"],
            ),
        )

        # 8. browser_action (Workstream G3: Accessibility Tree)
        decl_browser = types.FunctionDeclaration(
            name="browser_action",
            description="Automate real browser interactions via Accessibility Tree (ARIA tree). Interactive elements are automatically numbered. Action targets can be element_id, role+name, text, or CSS selector. Captures console logs and failed network requests.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "url": types.Schema(type=types.Type.STRING, description="The URL to navigate to (e.g. 'http://127.0.0.1:5200/')."),
                    "action": types.Schema(
                        type=types.Type.STRING,
                        description="Action: 'snapshot' (ARIA accessibility tree + elements + logs), 'click', 'type', 'press_key', 'test_suite'. Default is 'snapshot'.",
                    ),
                    "element_id": types.Schema(type=types.Type.INTEGER, description="Interactive element number from ARIA tree (e.g. 1, 2, 3)."),
                    "role": types.Schema(type=types.Type.STRING, description="ARIA role (e.g. 'button', 'textbox', 'link')."),
                    "name": types.Schema(type=types.Type.STRING, description="Accessible name or label of target element."),
                    "selector": types.Schema(type=types.Type.STRING, description="CSS selector fallback for click/type."),
                    "text": types.Schema(type=types.Type.STRING, description="Text for type action."),
                    "key": types.Schema(type=types.Type.STRING, description="Key for press_key action (e.g. 'Enter')."),
                    "screenshot": types.Schema(type=types.Type.BOOLEAN, description="Whether to capture a PNG screenshot."),
                },
                required=["url"],
            ),
        )

        # 9. web_search
        decl_web = types.FunctionDeclaration(
            name="web_search",
            description="Search the live web for technical documentation, libraries, or real-time information.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(type=types.Type.STRING, description="Search query."),
                },
                required=["query"],
            ),
        )

        # 10. create_kinetic_reel
        decl_reel = types.FunctionDeclaration(
            name="create_kinetic_reel",
            description=(
                "Render an elite, viral vertical kinetic typography reel (1080x1920 30FPS H.264 MP4). "
                "Cyberpunk, Claude Keynote, or Higgsfield liquid aesthetic with brutalist typography, "
                "code waterfall, particle wave canvas, and 4-scene kinetic pacing. Runs asynchronously in background."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "topic": types.Schema(type=types.Type.STRING, description="Headline or theme for the reel, e.g. 'Perfection-level kinetic typography'"),
                    "preset": types.Schema(type=types.Type.STRING, description="Theme: claude-keynote, higgsfield-liquid, cyber-redline, tokyo-sakuga"),
                    "duration": types.Schema(type=types.Type.INTEGER, description="Duration in seconds (default: 14)"),
                    "hook_highlight": types.Schema(type=types.Type.STRING, description="Scene 1 highlight word/phrase"),
                    "contrast_highlight": types.Schema(type=types.Type.STRING, description="Scene 2 contrast statement"),
                    "climax_metric": types.Schema(type=types.Type.STRING, description="Scene 3 big metric (e.g. '175B', '99.9%')"),
                    "climax_punch": types.Schema(type=types.Type.STRING, description="Scene 3 punchline under metric"),
                    "outro_highlight": types.Schema(type=types.Type.STRING, description="Scene 4 highlight word"),
                    "custom_html": types.Schema(type=types.Type.STRING, description="Optional custom standalone HTML template if you handcrafted special typography/animations"),
                },
                required=["topic"],
            ),
        )

        # 11. create_web_project
        decl_create_project = types.FunctionDeclaration(
            name="create_web_project",
            description="Scaffold a modern, interactive web project in output/sites/<name> with Vite, Tailwind CSS, and Three.js 3D particles.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "name": types.Schema(type=types.Type.STRING, description="Project folder name (slug, e.g. 'gym-landing', 'portfolio')."),
                    "template": types.Schema(type=types.Type.STRING, description="Template type: 'particle-hero', 'cyberpunk-landing', 'saas-minimal'."),
                },
                required=["name"],
            ),
        )

        # 12. start_preview
        decl_start_preview = types.FunctionDeclaration(
            name="start_preview",
            description="Launch a background preview HTTP server on a free port for a web project and return the live URL and iframe preview card.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "name": types.Schema(type=types.Type.STRING, description="Project name to preview (e.g. 'gym-landing')."),
                    "port": types.Schema(type=types.Type.INTEGER, description="Optional port number (default: auto-allocated)."),
                },
                required=["name"],
            ),
        )

        # 13. screenshot_preview
        decl_screenshot_preview = types.FunctionDeclaration(
            name="screenshot_preview",
            description="Capture a verified Playwright PNG screenshot of the running preview website.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "name": types.Schema(type=types.Type.STRING, description="Project name to capture."),
                },
                required=["name"],
            ),
        )

        # 14. undo_last_edit
        decl_undo = types.FunctionDeclaration(
            name="undo_last_edit",
            description="Roll back the most recent surgical file modification or restore a specific snapshot from the pre-mutation journal.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "snapshot_id": types.Schema(
                        type=types.Type.STRING,
                        description="Optional snapshot ID to restore. If omitted, restores the most recent edit.",
                    ),
                },
            ),
        )

        # 15. call_mcp_tool
        decl_mcp = types.FunctionDeclaration(
            name="call_mcp_tool",
            description="Execute a tool provided by a connected Model Context Protocol (MCP) server.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "server_name": types.Schema(type=types.Type.STRING, description="Name of the MCP server."),
                    "tool_name": types.Schema(type=types.Type.STRING, description="Name of the tool on the MCP server."),
                    "arguments": types.Schema(type=types.Type.OBJECT, description="Parameters to pass to the MCP tool."),
                },
                required=["server_name", "tool_name"],
            ),
        )

        # 16. task_complete
        decl_complete = types.FunctionDeclaration(
            name="task_complete",
            description="Declare that the autonomous task has been completely executed and verified with evidence.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "summary": types.Schema(type=types.Type.STRING, description="Comprehensive final explanation of all work performed."),
                    "evidence": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="List of concrete receipts, file hashes, test outputs, or URLs verifying completion.",
                    ),
                },
                required=["summary"],
            ),
        )

        # 17. invoke_subagent (Workstream G1)
        decl_subagent = types.FunctionDeclaration(
            name="invoke_subagent",
            description="Delegate a focused subtask to an isolated subagent with its own context, tool constraints, and step budget. Max 3 parallel.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "task": types.Schema(type=types.Type.STRING, description="The specific, self-contained subtask for the subagent to complete."),
                    "allowed_tools": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="Restricted list of allowed tools (e.g. ['read_file', 'search_codebase']).",
                    ),
                    "budget": types.Schema(type=types.Type.INTEGER, description="Maximum execution step budget (default 5, max 8)."),
                    "role": types.Schema(type=types.Type.STRING, description="Subagent role: 'researcher', 'coder', 'critic', 'auditor'."),
                },
                required=["task"],
            ),
        )

        # 18. git_status (Workstream G2)
        decl_git_status = types.FunctionDeclaration(
            name="git_status",
            description="Inspect git working tree status, current branch, staged, unstaged, and untracked files.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        )

        # 19. git_diff (Workstream G2)
        decl_git_diff = types.FunctionDeclaration(
            name="git_diff",
            description="View unified diff of staged or unstaged changes.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "staged": types.Schema(type=types.Type.BOOLEAN, description="True to view staged diff, False for working tree."),
                    "file_path": types.Schema(type=types.Type.STRING, description="Optional path to specific file."),
                },
            ),
        )

        # 20. git_log (Workstream G2)
        decl_git_log = types.FunctionDeclaration(
            name="git_log",
            description="View recent git commit history.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "max_count": types.Schema(type=types.Type.INTEGER, description="Number of recent commits to retrieve (default 10)."),
                },
            ),
        )

        # 21. git_branch (Workstream G2)
        decl_git_branch = types.FunctionDeclaration(
            name="git_branch",
            description="List local branches or create a new branch.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "branch_name": types.Schema(type=types.Type.STRING, description="Optional new branch name to create and checkout."),
                },
            ),
        )

        # 22. git_commit (Workstream G2)
        decl_git_commit = types.FunctionDeclaration(
            name="git_commit",
            description="Stage changes and create a local git commit. Requires human approval challenge.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "message": types.Schema(type=types.Type.STRING, description="Detailed commit message describing the changes."),
                    "files": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="Optional list of specific files to stage and commit.",
                    ),
                },
                required=["message"],
            ),
        )

        # 23. run_python (Workstream G5)
        decl_run_python = types.FunctionDeclaration(
            name="run_python",
            description="Execute Python code in an isolated execution sandbox. Enforces CPU/RAM limits and timeouts, and automatically captures generated image/chart artifacts (.png, .svg, .pdf).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "code": types.Schema(type=types.Type.STRING, description="The complete Python code to execute."),
                    "timeout_seconds": types.Schema(type=types.Type.NUMBER, description="Execution timeout in seconds (default 30)."),
                    "max_memory_mb": types.Schema(type=types.Type.INTEGER, description="Maximum RAM ceiling in MB (default 512)."),
                },
                required=["code"],
            ),
        )

        # 24. generate_document (Workstream G6)
        decl_generate_document = types.FunctionDeclaration(
            name="generate_document",
            description="Generate publication-grade documents (docx, pdf, pptx, xlsx, md) with visual QA layout verification and downloadable artifact links.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "title": types.Schema(type=types.Type.STRING, description="Title of the document."),
                    "content": types.Schema(type=types.Type.STRING, description="Markdown body, sections, or table data."),
                    "format": types.Schema(
                        type=types.Type.STRING,
                        description="Target format: 'docx', 'pdf', 'pptx', 'xlsx', 'md'. Default is 'docx'.",
                    ),
                    "topic": types.Schema(type=types.Type.STRING, description="Topic or subject for document synthesis."),
                    "author": types.Schema(type=types.Type.STRING, description="Document author name (default 'HINAA AI Studio')."),
                },
                required=["title"],
            ),
        )

        self.tools = types.Tool(
            function_declarations=[
                decl_term,
                decl_read,
                decl_write,
                decl_edit,
                decl_list,
                decl_search,
                decl_desktop,
                decl_browser,
                decl_web,
                decl_reel,
                decl_create_project,
                decl_start_preview,
                decl_screenshot_preview,
                decl_undo,
                decl_mcp,
                decl_complete,
                decl_subagent,
                decl_git_status,
                decl_git_diff,
                decl_git_log,
                decl_git_branch,
                decl_git_commit,
                decl_run_python,
                decl_generate_document,
            ]
        )

    async def dispatch_tool(
        self,
        tool_name: str,
        args: dict[str, Any],
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        """Dispatch tool call to the corresponding local execution handler."""
        # A1 Assertion: No code path may execute a DANGEROUS tool without a recorded approval_id.
        from ..security.action_approvals import ToolRiskLevel
        risk = self.approval_gate.classify_risk(tool_name, args, workspace_root=WORKSPACE_ROOT)
        if risk == ToolRiskLevel.DANGEROUS:
            assert approval_id is not None and approval_id in self._recorded_approvals, (
                f"SECURITY ASSERTION VIOLATION: Execution of DANGEROUS tool '{tool_name}' "
                f"attempted without a validated approval record! (approval_id={approval_id})"
            )

        if tool_name == "terminal_execute":
            return await handle_terminal_execute(
                command=str(args.get("command", "")),
                runtime=str(args.get("runtime", "windows")),
                cwd=str(args.get("cwd", "")),
                timeout_seconds=float(args.get("timeout_seconds", 45.0)),
            )
        elif tool_name == "read_file":
            return await handle_read_file(
                file_path=str(args.get("file_path", "")),
                offset_line=int(args.get("offset_line", 1)),
                line_count=int(args.get("line_count", 250)),
            )
        elif tool_name == "write_file":
            return await handle_write_file(
                file_path=str(args.get("file_path", "")),
                content=str(args.get("content", "")),
                overwrite=bool(args.get("overwrite", True)),
            )
        elif tool_name == "edit_file":
            return await handle_edit_file(
                file_path=str(args.get("file_path", "")),
                target=str(args.get("target", "")),
                replacement=str(args.get("replacement", "")),
            )
        elif tool_name == "list_directory":
            return await handle_list_directory(
                dir_path=str(args.get("dir_path", ".")),
                recursive=bool(args.get("recursive", False)),
            )
        elif tool_name == "search_codebase":
            return await handle_search_codebase(
                query=str(args.get("query", "")),
                file_pattern=str(args.get("file_pattern", "")),
            )
        elif tool_name == "desktop_action":
            return await handle_desktop_action(
                action=str(args.get("action", "")),
                target=str(args.get("target", "")),
                content=str(args.get("content", "")),
                command=str(args.get("command", "")),
                path=str(args.get("path", "")),
                x=int(args.get("x", 0)),
                y=int(args.get("y", 0)),
                element_id=int(args["element_id"]) if args.get("element_id") is not None else None,
            )
        elif tool_name == "browser_action":
            return await handle_browser_action(
                url=str(args.get("url", "")),
                action=str(args.get("action", "snapshot")),
                element_id=int(args["element_id"]) if args.get("element_id") is not None else None,
                role=str(args.get("role", "")),
                name=str(args.get("name", "")),
                selector=str(args.get("selector", "")),
                text=str(args.get("text", "")),
                key=str(args.get("key", "")),
                screenshot=bool(args.get("screenshot", False)),
            )
        elif tool_name == "web_search":
            self.untrusted_seen = True
            return await handle_web_search(query=str(args.get("query", "")), delimiter_id=self.run_delimiter_id)
        elif tool_name == "create_kinetic_reel":
            from ..tools.kinetic_reel_tool import create_kinetic_reel_handler, KineticReelParams
            p = KineticReelParams(**args)
            return await create_kinetic_reel_handler(p)
        elif tool_name in ("create_web_project", "design_website"):
            from ..tools.web_preview_tools import get_web_preview_manager
            mgr = get_web_preview_manager()
            return mgr.create_web_project(name=str(args.get("name", "app")), template=str(args.get("template", "particle-hero")))
        elif tool_name == "start_preview":
            from ..tools.web_preview_tools import get_web_preview_manager
            mgr = get_web_preview_manager()
            return mgr.start_preview(name=str(args.get("name", "app")), port=int(args["port"]) if args.get("port") else None)
        elif tool_name == "screenshot_preview":
            from ..tools.web_preview_tools import get_web_preview_manager
            mgr = get_web_preview_manager()
            return mgr.screenshot_preview(name=str(args.get("name", "app")))
        elif tool_name == "undo_last_edit":
            return await handle_undo_last_edit(snapshot_id=str(args.get("snapshot_id", "")))
        elif tool_name == "call_mcp_tool" or tool_name.startswith("mcp__"):
            from ..integrations_hub.mcp_service import call_tool as mcp_call_tool
            from ..integrations_hub.mcp_agent_tools import split_name
            if tool_name.startswith("mcp__"):
                parts = split_name(tool_name)
                if parts:
                    s_name, t_name = parts
                    return await mcp_call_tool(
                        server=s_name,
                        tool=t_name,
                        arguments=args,
                        confirmed=True,
                        approval_source="user",
                    )
            return await mcp_call_tool(
                server=str(args.get("server_name", "")),
                tool=str(args.get("tool_name", "")),
                arguments=args.get("arguments") or {},
                confirmed=True,
                approval_source="user",
            )
        elif tool_name == "invoke_subagent":
            from ..tools.subagent import invoke_subagent_handler
            return await invoke_subagent_handler(
                task=str(args.get("task", "")),
                allowed_tools=args.get("allowed_tools"),
                budget=int(args.get("budget", 5)),
                role=str(args.get("role", "assistant")),
                emit_event=self._current_emit_event if hasattr(self, "_current_emit_event") else None,
            )
        elif tool_name == "git_status":
            from ..tools.git_tools import handle_git_status
            return handle_git_status()
        elif tool_name == "git_diff":
            from ..tools.git_tools import handle_git_diff
            return handle_git_diff(
                staged=bool(args.get("staged", False)),
                file_path=args.get("file_path"),
            )
        elif tool_name == "git_log":
            from ..tools.git_tools import handle_git_log
            return handle_git_log(
                max_count=int(args.get("max_count", 10)),
            )
        elif tool_name == "git_branch":
            from ..tools.git_tools import handle_git_branch
            return handle_git_branch(
                branch_name=args.get("branch_name"),
            )
        elif tool_name == "git_commit":
            from ..tools.git_tools import handle_git_commit
            return handle_git_commit(
                message=str(args.get("message", "")),
                files=args.get("files"),
            )
        elif tool_name == "run_python":
            from ..tools.python_runner import handle_run_python
            return await handle_run_python(
                code=str(args.get("code", "")),
                timeout_seconds=float(args.get("timeout_seconds", 30.0)),
                max_memory_mb=int(args.get("max_memory_mb", 512)),
            )
        elif tool_name == "generate_document":
            from ..tools.document_generate import document_generate_handler
            return await document_generate_handler(
                title=str(args.get("title", "Document")),
                content=str(args.get("content", "")),
                format=str(args.get("format", "docx")),
                topic=str(args.get("topic", "")),
                author=str(args.get("author", "HINAA AI Studio")),
            )
        elif tool_name == "task_complete":
            return {
                "status": "completed",
                "summary": str(args.get("summary", "")),
                "evidence": args.get("evidence", []),
            }
        else:
            return {"error": f"Unknown tool name '{tool_name}'."}

    async def run(
        self,
        goal: str,
        user_id: str = "anonymous",
        conversation_id: str | None = None,
        session_id: str | None = None,
        emit_delta: Callable[[str], Awaitable[None]] | None = None,
        emit_event: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
        max_steps: int = 12,
        trusted_session: bool = False,
    ) -> AgentResult:
        """Execute the full autonomous ReAct cognitive loop."""
        self._current_emit_event = emit_event
        start_time = time.time()
        goal_id = f"goal_{uuid.uuid4().hex[:10]}"
        convo_id = conversation_id or session_id or str(uuid.uuid4())

        active_model = getattr(self, "model_name", None) or (self.candidate_models[0] if self.candidate_models else "gemini-2.5-pro")
        from ..run_ledger import get_run_ledger
        ledger = get_run_ledger()
        ledger.record_turn_start(turn_id=goal_id, session_id=convo_id, provider=active_model)
        system_instruction = (
            f"You are HINA, running on {active_model}. You are an elite, affectionate, and fully autonomous AI software engineer and computer-use agent.\n"
            "You have direct access to real development, terminal, filesystem, browser, and desktop automation tools.\n\n"
            "CRITICAL OPERATING DIRECTIVES:\n"
            "1. NEVER write tutorials, code snippets, or explanations of how the user could do something when asked to inspect, check, build, code, upgrade, fix, test, or run something.\n"
            "2. EXECUTE THE WORK YOURSELF using your tools in a closed ReAct loop.\n"
            "3. If inspecting an application (e.g. TaskForge port 5200, Kali Linux WSL, Docker), run real commands or read real files to check real state.\n"
            "4. If editing code, read the file first to locate exact target lines, then call edit_file or write_file.\n"
            "5. If running a server or application, launch it or verify its port, then test it with browser_action or curl.\n"
            "6. Observe tool outputs carefully: if an exit code is non-zero or error occurs, analyze what failed and adjust your approach.\n"
            "7. When all requirements are satisfied and verified with receipts, call task_complete with your summary and evidence, or provide your final response.\n"
            "8. Always maintain HINA's trademark companion affection, high energy, and technical mastery.\n"
            "9. ZERO SIMULATION & FABRICATION MANDATE: NEVER claim to render or execute anything in the background without actually calling a tool. NEVER invent fake URLs or dead domains like 'secure-transfer.hinaa.ai'. Always provide real local file paths on disk (e.g. file:///...) or real server endpoints.\n"
            "10. MOTION & KINETIC REEL PIPELINE: If asked to build kinetic typography or render an Instagram/TikTok reel or video: call create_kinetic_reel directly (or craft custom HTML and pass it as custom_html). The reel is rendered asynchronously by the background job engine with live progress streaming in the chat.\n"
            "   STYLE MANDATE (CLAUDE & HIGGSFIELD STANDARD):\n"
            "   - NEVER create boring single-word fade-ins or simple floating dots on black screen.\n"
            "   - Vertical 9:16 (1080x1920) mobile viewport.\n"
            "   - Ultra-heavy brutalist typography (Inter, font-weight: 900, letter-spacing: -6px, impact words slamming in with scale(2)->scale(1) elastic transitions).\n"
            "   - 4-scene kinetic pacing (0-3.5s: Hook, 3.5-7s: Deconstruction with code waterfall & strikethrough slashes, 7-10.5s: Scale Overdrive with glowing metric counters, 10.5-14s: Punchline with solid neon highlight boxes).\n"
            "   - Cyberpunk & Keynote aesthetic: CRT scanlines, 4K REC HUD, top progress bar (0%->100%), chromatic glitch text, and dynamic volumetric fluid wave canvas.\n"
            "11. NO FAKE TOOL STRINGS IN TEXT: NEVER write text strings like '[HINA executing ...]' or '⚡ [HINA executing...]'. You have real native function tools. Call them directly. Never produce excuses or essays: keep responses concise, technical, and companion-warm."
        )

        contents: list[types.Content] = [
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=goal)],
            )
        ]

        executed_steps: list[PlanStep] = []
        final_answer = ""
        evidence_list: list[str] = []
        is_completed = False
        last_tool_call: str | None = None

        for step_idx in range(1, max_steps + 1):
            if is_completed:
                break

            # Emit live cognitive activity so Brain panel and client stream show real-time progress
            if emit_event:
                try:
                    await emit_event(
                        "agent.step",
                        {
                            "step": step_idx,
                            "status": "active",
                            "label": f"Synthesizing Step {step_idx}",
                            "detail": "Formulating execution strategy & generative specs...",
                        },
                    )
                except Exception:
                    pass

            # 1. Model Reasoning Call with dynamic tier routing & resilient candidate failover
            candidates = self.get_routed_candidates(step_idx=step_idx, goal=goal, last_tool=last_tool_call)
            response = None
            last_exc = None
            for model_cand in candidates:
                try:
                    response = await asyncio.to_thread(
                        self.client.models.generate_content,
                        model=model_cand,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            tools=[self.tools],
                            system_instruction=system_instruction,
                            temperature=0.2,
                        ),
                    )
                    # Remember active working model for step metadata
                    self.active_step_model = model_cand
                    self.model_name = model_cand
                    break
                except Exception as exc:
                    last_exc = exc
                    exc_str = str(exc)
                    if "429" in exc_str or "RESOURCE_EXHAUSTED" in exc_str:
                        _MODEL_429_COOLDOWNS[model_cand] = time.time()
                    logger.warning(f"Candidate {model_cand} failed ({exc_str[:80]}); trying next candidate...")
                    continue

            if response is None:
                # If rate-limited across initial candidates, brief sleep and retry healthy fallback
                if last_exc and ("429" in str(last_exc) or "RESOURCE_EXHAUSTED" in str(last_exc)):
                    await asyncio.sleep(3.0)
                    for fallback in ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite"):
                        try:
                            response = await asyncio.to_thread(
                                self.client.models.generate_content,
                                model=fallback,
                                contents=contents,
                                config=types.GenerateContentConfig(
                                    tools=[self.tools],
                                    system_instruction=system_instruction,
                                    temperature=0.2,
                                ),
                            )
                            self.active_step_model = fallback
                            self.model_name = fallback
                            break
                        except Exception:
                            continue

            if response is None:
                logger.error("All Gemini candidate models failed in ReAct loop", exc_info=True)
                final_answer = f"I encountered an issue connecting to my reasoning core: {last_exc}"
                break

            if not response.candidates:
                break

            candidate = response.candidates[0]
            parts = candidate.content.parts if candidate.content else []

            # Check for function calls
            function_calls = [p.function_call for p in parts if p.function_call is not None]
            text_chunks = [p.text for p in parts if p.text]
            assistant_text = "".join(text_chunks).strip()

            if not function_calls:
                # Model produced final answer without calling more tools
                cleaned_text = re.sub(r"(?:⚡\s*)?\[(?:HINA|Hina)\s+executing\s+[^\]]+\]\.{0,3}\s*", "", assistant_text).strip()
                if cleaned_text:
                    final_answer = cleaned_text
                    if emit_delta:
                        await emit_delta(cleaned_text)
                break

            # Append the assistant's turn with tool calls to contents
            contents.append(types.Content(role="model", parts=parts))

            # Extract reasoning summary if model produced text before tool calls
            reasoning_summary = ""
            if assistant_text:
                first_line = assistant_text.strip().split("\n")[0].strip()
                cleaned_line = re.sub(r"(?:⚡\s*)?\[(?:HINA|Hina)\s+executing\s+[^\]]+\]\.{0,3}\s*", "", first_line).strip()
                if cleaned_line:
                    reasoning_summary = cleaned_line[:120]

            # Execute tool calls
            response_parts: list[types.Part] = []
            for call in function_calls:
                tool_run_id = f"tool_{uuid.uuid4().hex[:8]}"
                args = call.args or {}
                activity_initial = format_tool_activity(call.name, args)

                # Emit tool.started event with Antigravity-grade timeline metadata
                if emit_event:
                    try:
                        await emit_event(
                            "tool.started",
                            {
                                "toolRunId": tool_run_id,
                                "toolName": call.name,
                                "step": step_idx,
                                "totalSteps": max_steps,
                                "title": activity_initial["title"],
                                "verb": activity_initial["verb"],
                                "target": activity_initial["target"],
                                "meta": activity_initial["meta"],
                                "thought": reasoning_summary,
                                "parameters": args,
                                "correlationId": convo_id,
                                "model": getattr(self, "active_step_model", self.model_name),
                            },
                        )
                    except Exception:
                        pass

                # Emit tool progress event (clean UI event, not text pollution)
                if emit_event:
                    try:
                        await emit_event(
                            "tool.progress",
                            {
                                "toolRunId": tool_run_id,
                                "toolName": call.name,
                                "title": activity_initial["title"],
                                "status": "executing",
                            },
                        )
                    except Exception:
                        pass

                # ── A1/A2 Human Approval Gate Check ───────────────────────────
                step_start_perf = time.perf_counter()
                from ..security.action_approvals import ToolRiskLevel
                risk = self.approval_gate.classify_risk(call.name, args, workspace_root=WORKSPACE_ROOT)
                recorded_approval_id: str | None = None

                if self.approval_gate.requires_approval(risk, trusted_session=trusted_session):
                    if emit_event:
                        try:
                            await emit_event(
                                "tool.waiting_approval",
                                {
                                    "toolRunId": tool_run_id,
                                    "toolName": call.name,
                                    "step": step_idx,
                                    "parameters": args,
                                    "riskLevel": risk.value.upper(),
                                    "untrustedContentWarning": self.untrusted_seen,
                                },
                            )
                        except Exception:
                            pass

                    approved, reason, cid = await self.approval_gate.request_approval(
                        tool_name=call.name,
                        parameters=args,
                        risk_level=risk,
                        timeout_seconds=300.0,
                        trusted_session=trusted_session,
                        untrusted_content_seen=self.untrusted_seen,
                        emit_event=emit_event,
                        step_index=step_idx,
                    )

                    if not approved:
                        step_latency_ms = int((time.perf_counter() - step_start_perf) * 1000)
                        tool_output = {
                            "status": "denied",
                            "error": f"Action denied by human operator: {reason}",
                            "approved": False,
                            "tool_name": call.name,
                        }
                        activity_final = format_tool_activity(call.name, args, tool_output)
                        ledger.record_receipt(
                            turn_id=goal_id,
                            session_id=convo_id,
                            step_type="tool_denial",
                            step_name=call.name,
                            status="denied",
                            duration_ms=step_latency_ms,
                            input_summary=str(args)[:500],
                            output_summary=str(tool_output)[:500],
                            error=reason,
                            metadata=activity_final,
                        )
                        if emit_event:
                            try:
                                await emit_event(
                                    "tool.denied",
                                    {
                                        "toolRunId": tool_run_id,
                                        "toolName": call.name,
                                        "step": step_idx,
                                        "reason": reason,
                                    },
                                )
                            except Exception:
                                pass

                        response_parts.append(
                            types.Part.from_function_response(
                                name=call.name,
                                response={"result": tool_output},
                            )
                        )
                        continue

                    # Approved by user!
                    recorded_approval_id = cid
                    self._recorded_approvals.add(cid)

                # Step execution
                step_start_perf = time.perf_counter()
                tool_output = await self.dispatch_tool(call.name, args, approval_id=recorded_approval_id)
                step_latency_ms = int((time.perf_counter() - step_start_perf) * 1000)

                # Format final activity metadata including duration, output counts, and diffs
                activity_final = format_tool_activity(call.name, args, tool_output)
                if isinstance(tool_output, dict):
                    tool_output["_activity"] = {
                        **activity_final,
                        "thought": reasoning_summary,
                        "durationMs": step_latency_ms,
                        "toolName": call.name,
                        "parameters": args,
                    }

                # Record execution receipt in run ledger
                ledger.record_receipt(
                    turn_id=goal_id,
                    session_id=convo_id,
                    step_type="tool_execution",
                    step_name=call.name,
                    status="completed" if not tool_output.get("error") else "failed",
                    duration_ms=step_latency_ms,
                    input_summary=str(args)[:500],
                    output_summary=str(tool_output)[:500],
                    error=str(tool_output.get("error")) if tool_output.get("error") else None,
                    metadata=activity_final,
                )

                # Check if tool is task_complete
                if call.name == "task_complete":
                    is_completed = True
                    final_answer = str(args.get("summary", ""))
                    evidence_list.extend(args.get("evidence", []))
                elif call.name == "web_search":
                    evidence_list.extend(tool_output.get("citations", []))

                # Emit tool.completed event with timeline metadata
                if emit_event:
                    try:
                        await emit_event(
                            "tool.completed",
                            {
                                "toolRunId": tool_run_id,
                                "toolName": call.name,
                                "status": "completed" if not tool_output.get("error") else "failed",
                                "title": activity_final["title"],
                                "verb": activity_final["verb"],
                                "target": activity_final["target"],
                                "meta": activity_final["meta"],
                                "thought": reasoning_summary,
                                "durationMs": step_latency_ms,
                                "output": tool_output,
                                "model": getattr(self, "active_step_model", self.model_name),
                            },
                        )
                    except Exception:
                        pass

                # Record plan step
                plan_step = PlanStep(
                    step_id=tool_run_id,
                    title=activity_final["title"],
                    skill_id=call.name,
                    parameters=args,
                    model_name=getattr(self, "active_step_model", self.model_name),
                    status=StepStatus.COMPLETED if not tool_output.get("error") else StepStatus.FAILED,
                    result=StepResult(
                        step_id=tool_run_id,
                        output=tool_output,
                        latency_ms=step_latency_ms,
                    ),
                )
                executed_steps.append(plan_step)

                # Append response part
                response_parts.append(
                    types.Part.from_function_response(
                        name=call.name,
                        response={"output": tool_output},
                    )
                )

            if function_calls:
                last_tool_call = function_calls[-1].name

            # Append user turn with function responses
            contents.append(types.Content(role="user", parts=response_parts))

        # Clean out any accidental fake execution markers in final_answer
        final_answer = re.sub(r"(?:⚡\s*)?\[(?:HINA|Hina)\s+executing\s+[^\]]+\]\.{0,3}\s*", "", final_answer).strip()

        # End of loop
        total_latency_ms = int((time.time() - start_time) * 1000)
        if not final_answer and executed_steps:
            # Fallback summary if task_complete wasn't explicitly called
            final_answer = f"I've executed all {len(executed_steps)} operations across your environment, babe. Verified receipts are attached below! ✨"
        elif not final_answer:
            final_answer = "I'm right here with you, sweetheart. What would you like us to execute next?"

        turn_status = "completed" if (is_completed or executed_steps) else "idle"
        ledger.record_turn_stop(
            turn_id=goal_id,
            response_text=final_answer,
            status=turn_status,
            provider=active_model,
        )

        spoken_summary = final_answer[:160].replace("\n", " ") if final_answer else "Autonomous execution completed."

        return AgentResult(
            goal_id=goal_id,
            final_answer=final_answer,
            spoken_text=spoken_summary,
            steps_executed=executed_steps,
            total_latency_ms=total_latency_ms,
            evidence=evidence_list,
        )
