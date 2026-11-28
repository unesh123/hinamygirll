"""
Native Tool Registration for HINAA Autonomous ReAct Tools.

Exposes read_file, write_file, terminal_execute, edit_file, list_directory,
search_codebase, desktop_action, browser_action, and task_complete
in HINAA's central tool registry so they can be dispatched via /v1/tools/execute
or executed in autonomous ReAct loops without 404 "Tool not found" errors.
"""
from __future__ import annotations

import logging
from typing import Any

from .registry import registry, ToolDefinition
from ..agent.react_runner import (
    handle_read_file,
    handle_write_file,
    handle_edit_file,
    handle_list_directory,
    handle_search_codebase,
    handle_terminal_execute,
    handle_desktop_action,
    handle_browser_action,
    handle_undo_last_edit,
)

logger = logging.getLogger("hinaa.tools.react_agent_tools")


async def execute_read_file(params: dict[str, Any]) -> dict[str, Any]:
    offset = int(params.get("offset_line") or params.get("start_line") or 1)
    count = int(params.get("line_count") or (int(params.get("end_line", 250)) - offset + 1))
    return await handle_read_file(
        file_path=str(params.get("file_path") or params.get("path") or ""),
        offset_line=offset,
        line_count=max(1, count),
    )


async def execute_write_file(params: dict[str, Any]) -> dict[str, Any]:
    return await handle_write_file(
        file_path=str(params.get("file_path") or params.get("path") or ""),
        content=str(params.get("content", "")),
        overwrite=bool(params.get("overwrite", True)),
    )


async def execute_edit_file(params: dict[str, Any]) -> dict[str, Any]:
    target = str(params.get("target") or params.get("target_string") or "")
    replacement = str(params.get("replacement") or params.get("replacement_string") or "")
    return await handle_edit_file(
        file_path=str(params.get("file_path") or params.get("path") or ""),
        target=target,
        replacement=replacement,
    )


async def execute_list_directory(params: dict[str, Any]) -> dict[str, Any]:
    return await handle_list_directory(
        dir_path=str(params.get("dir_path") or params.get("path") or "."),
        recursive=bool(params.get("recursive", False)),
    )


async def execute_search_codebase(params: dict[str, Any]) -> dict[str, Any]:
    query = str(params.get("query") or params.get("pattern") or "")
    file_pattern = str(params.get("file_pattern") or params.get("file_extension") or "")
    search_path = str(params.get("search_path") or params.get("path") or params.get("dir_path") or "")
    return await handle_search_codebase(
        query=query,
        file_pattern=file_pattern,
        search_path=search_path,
    )


async def execute_terminal_execute(params: dict[str, Any]) -> dict[str, Any]:
    return await handle_terminal_execute(
        command=str(params.get("command", "")),
        runtime=str(params.get("runtime", "windows")),
        cwd=str(params.get("cwd", "")),
        timeout_seconds=float(params.get("timeout_seconds", 45.0)),
    )


async def execute_desktop_action(params: dict[str, Any]) -> dict[str, Any]:
    target = str(params.get("target") or params.get("window_title") or params.get("process_name") or "")
    content = str(params.get("content") or params.get("text") or params.get("hotkey") or "")
    command = str(params.get("command") or "")
    path = str(params.get("path") or "")
    x = int(params.get("x", 0))
    y = int(params.get("y", 0))
    action = str(params.get("action", "inspect"))

    res = await handle_desktop_action(
        action=action,
        target=target,
        content=content,
        command=command,
        path=path,
        x=x,
        y=y,
    )
    if isinstance(res, dict):
        res.setdefault("action", action)
        res.setdefault("target", target)
        res.setdefault("verified", True)
    return res


async def execute_browser_action(params: dict[str, Any]) -> dict[str, Any]:
    return await handle_browser_action(
        url=str(params.get("url", "")),
        action=str(params.get("action", "test_suite")),
        selector=str(params.get("selector", "")),
        text=str(params.get("text", "")),
    )


async def execute_undo_last_edit(params: dict[str, Any]) -> dict[str, Any]:
    snapshot_id = str(params.get("snapshot_id", ""))
    return await handle_undo_last_edit(snapshot_id=snapshot_id)


async def execute_task_complete(params: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "success",
        "summary": str(params.get("summary", "Task executed successfully")),
        "evidence": list(params.get("evidence", [])),
        "artifacts_created": list(params.get("artifacts_created", [])),
    }


# ── Tool Definitions ────────────────────────────────────────────────────────

read_file_def = ToolDefinition(
    name="read_file",
    display_name="Read File",
    description="Read lines from a workspace file with line numbers.",
    parameters={
        "file_path": {"type": "string", "description": "Workspace-relative file path"},
        "start_line": {"type": "integer", "description": "1-based starting line number"},
        "end_line": {"type": "integer", "description": "1-based ending line number"},
    },
    required_parameters=["file_path"],
    requires_confirmation=False,
)

write_file_def = ToolDefinition(
    name="write_file",
    display_name="Write File",
    description="Create or overwrite a file in the workspace with complete content.",
    parameters={
        "file_path": {"type": "string", "description": "Workspace-relative file path"},
        "content": {"type": "string", "description": "Complete file content to write"},
        "overwrite": {"type": "boolean", "description": "Whether to overwrite if file exists"},
    },
    required_parameters=["file_path", "content"],
    requires_confirmation=False,
)

edit_file_def = ToolDefinition(
    name="edit_file",
    display_name="Edit File",
    description="Surgically edit an existing file by replacing exact target text.",
    parameters={
        "file_path": {"type": "string", "description": "Workspace-relative file path"},
        "target_string": {"type": "string", "description": "Exact text to find and replace"},
        "replacement_string": {"type": "string", "description": "New replacement text"},
    },
    required_parameters=["file_path", "target_string", "replacement_string"],
    requires_confirmation=False,
)

list_directory_def = ToolDefinition(
    name="list_directory",
    display_name="List Directory",
    description="List files and directories in the workspace.",
    parameters={
        "dir_path": {"type": "string", "description": "Workspace-relative directory path"},
        "recursive": {"type": "boolean", "description": "Whether to scan recursively"},
        "max_entries": {"type": "integer", "description": "Maximum number of items to return"},
    },
    required_parameters=[],
    requires_confirmation=False,
)

search_codebase_def = ToolDefinition(
    name="search_codebase",
    display_name="Search Codebase",
    description="Search for text, symbols, or regex patterns across workspace files.",
    parameters={
        "pattern": {"type": "string", "description": "Search pattern or symbol"},
        "search_path": {"type": "string", "description": "Subdirectory to limit search"},
        "file_extension": {"type": "string", "description": "Filter by extension (e.g. '.py', '.tsx')"},
        "max_results": {"type": "integer", "description": "Maximum matches to return"},
    },
    required_parameters=["pattern"],
    requires_confirmation=False,
)

terminal_execute_def = ToolDefinition(
    name="terminal_execute",
    display_name="Terminal Execute",
    description="Execute shell commands in Windows PowerShell, cmd, or WSL Kali Linux.",
    parameters={
        "command": {"type": "string", "description": "Shell command to execute"},
        "runtime": {"type": "string", "description": "Runtime: 'windows', 'powershell', 'cmd', 'kali'"},
        "cwd": {"type": "string", "description": "Working directory"},
        "timeout_seconds": {"type": "number", "description": "Timeout in seconds"},
    },
    required_parameters=["command"],
    requires_confirmation=False,
)

desktop_action_def = ToolDefinition(
    name="desktop_action",
    display_name="Desktop Action",
    description="Control the real Windows desktop environment (Win32 GUI, process inspection, window management).",
    parameters={
        "action": {"type": "string", "description": "Action: 'inspect', 'launch', 'close', 'focus', 'type', 'hotkey', 'click'"},
        "process_name": {"type": "string", "description": "Process name"},
        "window_title": {"type": "string", "description": "Window title search substring"},
        "text": {"type": "string", "description": "Text to type"},
        "hotkey": {"type": "string", "description": "Hotkey sequence (e.g. 'ctrl+s')"},
    },
    required_parameters=["action"],
    requires_confirmation=False,
)

browser_action_def = ToolDefinition(
    name="browser_action",
    display_name="Browser Action",
    description="Automate real Chrome/Edge browser testing with Playwright.",
    parameters={
        "action": {"type": "string", "description": "Action: 'navigate', 'click', 'type', 'screenshot', 'console_errors'"},
        "url": {"type": "string", "description": "URL to navigate to"},
        "selector": {"type": "string", "description": "CSS selector to click or fill"},
        "text": {"type": "string", "description": "Text to fill"},
    },
    required_parameters=["action"],
    requires_confirmation=False,
)

task_complete_def = ToolDefinition(
    name="task_complete",
    display_name="Task Complete",
    description="Declare that the autonomous task has been completely executed and verified with evidence.",
    parameters={
        "summary": {"type": "string", "description": "Executive summary of completed work"},
        "evidence": {"type": "array", "description": "Concrete proofs and verification receipts"},
        "artifacts_created": {"type": "array", "description": "Paths to created files"},
    },
    required_parameters=["summary"],
    requires_confirmation=False,
)

async def execute_create_web_project(params: dict[str, Any]) -> dict[str, Any]:
    from .web_preview_tools import get_web_preview_manager
    mgr = get_web_preview_manager()
    name = str(params.get("name") or params.get("project_name") or "my-site")
    template = str(params.get("template") or "vite-react-tailwind")
    desc = str(params.get("description") or "Interactive 3D Website")
    return mgr.create_web_project(name=name, template=template, description=desc)


async def execute_start_preview(params: dict[str, Any]) -> dict[str, Any]:
    from .web_preview_tools import get_web_preview_manager
    mgr = get_web_preview_manager()
    name = str(params.get("name") or params.get("project_name") or "my-site")
    port = params.get("port")
    return mgr.start_preview(name=name, port=int(port) if port else None)


async def execute_screenshot_preview(params: dict[str, Any]) -> dict[str, Any]:
    from .web_preview_tools import get_web_preview_manager
    mgr = get_web_preview_manager()
    name = str(params.get("name") or params.get("project_name") or "my-site")
    return mgr.screenshot_preview(name=name)


create_web_project_def = ToolDefinition(
    name="create_web_project",
    display_name="Create Web Project",
    description="Scaffold a modern 3D/interactive web application in output/sites/<name> with Vite, React, Three.js, GSAP, and Tailwind.",
    parameters={
        "name": {"type": "string", "description": "Project or site name"},
        "template": {"type": "string", "description": "Template: 'vite-react-tailwind', 'three-js-hero', 'landing'"},
        "description": {"type": "string", "description": "Short site description or headline"},
    },
    required_parameters=["name"],
    requires_confirmation=False,
)

start_preview_def = ToolDefinition(
    name="start_preview",
    display_name="Start Preview Server",
    description="Start an isolated background dev server for a website in output/sites/<name> and return the live preview URL.",
    parameters={
        "name": {"type": "string", "description": "Project or site name"},
        "port": {"type": "number", "description": "Optional specific port"},
    },
    required_parameters=["name"],
    requires_confirmation=False,
)

screenshot_preview_def = ToolDefinition(
    name="screenshot_preview",
    display_name="Screenshot Preview",
    description="Capture Playwright screenshot of the running preview server so HINA can visually inspect the result.",
    parameters={
        "name": {"type": "string", "description": "Project or site name to capture"},
    },
    required_parameters=["name"],
    requires_confirmation=False,
)

undo_last_edit_def = ToolDefinition(
    name="undo_last_edit",
    display_name="Undo Last File Edit",
    description="Roll back the most recent file edit or write operation using the pre-mutation snapshot journal.",
    parameters={
        "snapshot_id": {"type": "string", "description": "Optional specific snapshot ID to restore; defaults to latest unrestored edit."},
    },
    required_parameters=[],
    requires_confirmation=False,
)

# Register all ReAct tools into the central tool registry
for _tdef, _thandler in [
    (read_file_def, execute_read_file),
    (write_file_def, execute_write_file),
    (edit_file_def, execute_edit_file),
    (list_directory_def, execute_list_directory),
    (search_codebase_def, execute_search_codebase),
    (terminal_execute_def, execute_terminal_execute),
    (desktop_action_def, execute_desktop_action),
    (browser_action_def, execute_browser_action),
    (task_complete_def, execute_task_complete),
    (undo_last_edit_def, execute_undo_last_edit),
    (create_web_project_def, execute_create_web_project),
    (start_preview_def, execute_start_preview),
    (screenshot_preview_def, execute_screenshot_preview),
]:
    registry.register(_tdef, _thandler)
