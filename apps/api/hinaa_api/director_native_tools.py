"""Native OpenAI `tools=[...]` function-calling schemas & runner for HINA Director.

Replaces fragile JSON-in-prose tool orchestration with strict, schema-validated
OpenAI Chat Completions `tool_calls` (zero broken quotes, zero malformed JSON,
works cleanly across GPT, Claude, Gemini, and DeepSeek OpenAI-compatible endpoints).
"""

from __future__ import annotations

import json
from typing import Any

import httpx


def _fn(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required or [],
                "additionalProperties": True,
            },
        },
    }


DIRECTOR_NATIVE_TOOLS: list[dict[str, Any]] = [
    _fn(
        "build_page",
        "Build or refine a complete, responsive, self-contained HTML5 website or multi-file app with automatic Chromium QA + live /p/<slug>/ URL.",
        {"instruction": {"type": "string", "description": "Detailed design, routes, interactivity, and content brief."}, "artifact": {"type": "string", "description": "Existing artifact id when refining."}},
        ["instruction"],
    ),
    _fn(
        "code_project",
        "Build or patch a multi-file React/TypeScript/Python/SQL project inside the sandbox workspace.",
        {"instruction": {"type": "string"}, "project_id": {"type": "string"}},
        ["instruction"],
    ),
    _fn(
        "motion_video",
        "Create a beat-synced kinetic typography / motion graphics video rendered via code.",
        {"prompt": {"type": "string"}, "duration": {"type": "number"}, "aspect": {"type": "string"}},
        ["prompt"],
    ),
    _fn(
        "edit_video",
        "Edit or cut uploaded source footage to soundtrack beats.",
        {"instruction": {"type": "string"}},
        ["instruction"],
    ),
    _fn(
        "motion_title",
        "Create a short motion title sequence.",
        {"prompt": {"type": "string"}},
        ["prompt"],
    ),
    _fn(
        "storyboard",
        "Generate a structured shot-by-shot storyboard.",
        {"prompt": {"type": "string"}},
        ["prompt"],
    ),
    _fn(
        "web_search",
        "Search the live web for grounded brand facts, docs, or references.",
        {"query": {"type": "string"}},
        ["query"],
    ),
    _fn(
        "read_url",
        "Fetch and extract readable content from a public http(s) URL.",
        {"url": {"type": "string"}},
        ["url"],
    ),
    _fn(
        "recall",
        "Search saved reference notes from prior web reads in this session.",
        {"query": {"type": "string"}},
        ["query"],
    ),
    _fn("list_skills", "List all built-in and internet-imported active craft skills.", {"query": {"type": "string"}}),
    _fn("activate_skill", "Ensure a built-in, imported, or uploaded skill is active.", {"resource_id": {"type": "string"}}, ["resource_id"]),
    _fn("list_resources", "List uploaded user resources in the Library.", {"query": {"type": "string"}}),
    _fn("read_resource", "Read content from a Library resource.", {"resource_id": {"type": "string"}}, ["resource_id"]),
    _fn("save_memory", "Persist a durable user preference or project fact.", {"content": {"type": "string"}, "scope": {"type": "string"}}, ["content"]),
    _fn("recall_memory", "Recall relevant saved memories.", {"query": {"type": "string"}}, ["query"]),
    _fn("computer_files", "List files in a persistent workspace project.", {"project_id": {"type": "string"}}),
    _fn("computer_read", "Read a file inside a workspace project.", {"path": {"type": "string"}, "project_id": {"type": "string"}}, ["path"]),
    _fn("computer_write", "Write a small file (<3KB) inside a workspace project.", {"path": {"type": "string"}, "content": {"type": "string"}, "project_id": {"type": "string"}}, ["path", "content"]),
    _fn("computer_edit", "Apply an exact surgical replacement inside a workspace file.", {"path": {"type": "string"}, "target": {"type": "string"}, "replacement": {"type": "string"}, "project_id": {"type": "string"}}, ["path", "target", "replacement"]),
    _fn("computer_exec", "Run a shell command (tsc, pytest, vite build, etc.) inside the isolated Docker sandbox.", {"command": {"type": "string"}, "project_id": {"type": "string"}}, ["command"]),
    _fn("scaffold_fullstack_app", "Scaffold a full-stack React + FastAPI + SQLite project.", {"app_name": {"type": "string"}, "project_id": {"type": "string"}}, ["app_name"]),
    _fn("scaffold_playable_game", "Scaffold a playable HTML5/Canvas/WebGL game.", {"title": {"type": "string"}, "project_id": {"type": "string"}}, ["title"]),
    _fn("verify_project_build", "Run build, tests, and Playwright verification against a workspace project.", {"project_id": {"type": "string"}}),
    _fn("fullstack_verify", "Detect full-stack project type, validate SQL migrations, and run full build/test verification receipt.", {"project_id": {"type": "string"}, "run_playwright": {"type": "boolean"}}, ["project_id"]),
    _fn("deploy_preview", "Generate a deterministic dry-run deploy manifest (or execute live ONLY when approved=true).", {"target": {"type": "string"}, "project_id": {"type": "string"}, "live": {"type": "boolean"}, "approved": {"type": "boolean"}}),
    _fn("deploy_vercel", "Deploy a workspace project to Vercel via encrypted user Vault VERCEL_TOKEN (requires approved=true).", {"project_id": {"type": "string"}, "environment": {"type": "string"}, "approved": {"type": "boolean"}}, ["project_id"]),
    _fn("deploy_github_pr", "Commit workspace files to a new branch and open a GitHub Pull Request (requires approved=true; never pushes to main).", {"project_id": {"type": "string"}, "owner": {"type": "string"}, "repo": {"type": "string"}, "title": {"type": "string"}, "approved": {"type": "boolean"}}, ["project_id"]),
    _fn("sftp_plan", "Generate a scoped dry-run FTPS/SFTP upload diff plan before syncing files to a remote host.", {"project_id": {"type": "string"}, "remote_dir": {"type": "string"}, "protocol": {"type": "string"}}, ["project_id", "remote_dir"]),
    _fn("export_zip", "Generate a real downloadable ZIP archive URL for a built website artifact, published preview slug, or workspace project.", {"artifact": {"type": "string"}, "project_id": {"type": "string"}, "slug": {"type": "string"}}),
    _fn("review", "Score and visually inspect an existing artifact.", {"artifact": {"type": "string"}}, ["artifact"]),
    _fn("computer_grep", "Search text files in a workspace project for exact path:line matches.", {"pattern": {"type": "string"}, "regex": {"type": "boolean"}, "project_id": {"type": "string"}}, ["pattern"]),
    _fn("analyze_video_deep", "Deep-analyze an uploaded reference video (cuts, BPM, beats, palette, optional Whisper).", {"asset_id": {"type": "string"}, "file_path": {"type": "string"}, "transcribe": {"type": "boolean"}}),
    _fn("read_archive_file", "Read a source file inside an uploaded ZIP archive resource.", {"resource_id": {"type": "string"}, "path": {"type": "string"}}, ["resource_id", "path"]),
    _fn("mcp_status", "List connected external MCP servers and discovered tools.", {}),
    _fn("mcp_call_tool", "Call a tool on an enabled trusted MCP server.", {"server": {"type": "string"}, "tool": {"type": "string"}, "arguments": {"type": "object"}}, ["server", "tool"]),
    _fn("browser_task", "Start an isolated browser automation task (if browser service is configured).", {"objective": {"type": "string"}, "start_url": {"type": "string"}}, ["objective"]),
    _fn("browser_task_status", "Check status of a running browser automation task.", {"task_id": {"type": "string"}}, ["task_id"]),
    _fn("schedule_autopilot", "Create a recurring background Autopilot schedule.", {"name": {"type": "string"}, "goal": {"type": "string"}, "interval_minutes": {"type": "number"}}, ["name", "goal"]),
    _fn(
        "finish_task",
        "Complete the run ONLY after deliverables are verified and any live preview URLs are included.",
        {"final_markdown": {"type": "string", "description": "Concise final Markdown summary including verified checks and live URLs."}},
        ["final_markdown"],
    ),
]


def parse_native_tool_response(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize an OpenAI Chat Completions response with native `tool_calls` into HINA's step contract."""
    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("Model returned zero choices.")
    msg = choices[0].get("message") or {}
    thought = str(msg.get("content") or "").strip()
    raw_calls = msg.get("tool_calls") or []
    calls: list[dict[str, Any]] = []
    final_md = ""
    done = False

    for rc in raw_calls:
        fn = rc.get("function") or {}
        name = str(fn.get("name") or "").strip()
        arg_str = fn.get("arguments") or "{}"
        try:
            args = json.loads(arg_str) if isinstance(arg_str, str) else (arg_str if isinstance(arg_str, dict) else {})
        except json.JSONDecodeError:
            args = {}
        if name == "finish_task":
            done = True
            final_md = str(args.get("final_markdown") or thought or "").strip()
            continue
        if name:
            calls.append({"id": str(rc.get("id") or ""), "tool": name, "args": args})

    if not calls and not done:
        done = True
        final_md = thought

    return {
        "thought": thought,
        "calls": calls,
        "done": done,
        "final": final_md,
        "nativeToolCalling": True,
        "observedModel": str(payload.get("model") or ""),
    }


async def run_native_director_step(
    *,
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout_s: float = 90.0,
    max_tokens: int = 4096,
) -> dict[str, Any]:
    """Call OpenAI-compatible `/chat/completions` with strict native `tools=DIRECTOR_NATIVE_TOOLS`."""
    endpoint = base_url.rstrip("/") + "/chat/completions"
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "tools": DIRECTOR_NATIVE_TOOLS,
        "tool_choice": "auto",
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        r = await client.post(endpoint, headers=headers, json=body)
        if r.status_code >= 400:
            raise ValueError(f"Native tool-calling HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
    return parse_native_tool_response(data)
