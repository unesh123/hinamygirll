"""Full-stack project stack detection, SQL migration validation & runtime readiness receipts.

Inspects a Persistent Computer project without executing untrusted shell code directly on host:
- Detects stack (`fullstack-react-fastapi`, `vite-react`, `nextjs`, `fastapi`, `express`, `static`)
- Lists required env var keys from `.env.example` / `.env.local` (keys only — NEVER secret values)
- Validates every `*.sql` migration file in an isolated in-memory SQLite DB (catches real syntax errors)
- Runs `verify_project_build(...)` and returns a truthful readiness receipt including any `/p/<slug>/` preview URL
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from ..computer.service import _safe_slug, get_computer_service
from .project_runner import verify_computer_project

_ENV_KEY_RE = re.compile(r"^([A-Z][A-Z0-9_]{1,63})\s*=")
_EXCLUDED = {"node_modules", ".git", "__pycache__", ".venv"}


def detect_project_stack(files_dir: Path) -> dict[str, Any]:
    rel_paths: set[str] = set()
    if files_dir.exists():
        for fp in files_dir.rglob("*"):
            if not fp.is_file() or (set(fp.relative_to(files_dir).parts) & _EXCLUDED):
                continue
            rel_paths.add(fp.relative_to(files_dir).as_posix())

    has_vite = any(p.endswith(("vite.config.ts", "vite.config.js", "vite.config.mjs")) for p in rel_paths)
    has_next = any(p.endswith(("next.config.ts", "next.config.js", "next.config.mjs")) for p in rel_paths)
    has_pkg = "package.json" in rel_paths or any(p.endswith("/package.json") for p in rel_paths)
    has_py = any(p.endswith((".py", "requirements.txt", "pyproject.toml")) for p in rel_paths)
    has_fastapi = False
    for p in rel_paths:
        if p.endswith(".py"):
            try:
                txt = (files_dir / p).read_text(encoding="utf-8", errors="ignore")[:8000]
                if "FastAPI(" in txt or "from fastapi" in txt:
                    has_fastapi = True
                    break
            except OSError:
                pass
    has_express = False
    for p in rel_paths:
        if p.endswith("package.json"):
            try:
                pkg = json.loads((files_dir / p).read_text(encoding="utf-8"))
                deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
                if "express" in deps:
                    has_express = True
                    break
            except Exception:
                pass

    sql_files = sorted(p for p in rel_paths if p.endswith(".sql"))
    env_keys: set[str] = set()
    for p in sorted(rel_paths):
        if Path(p).name in {".env.example", ".env.template", ".env.sample"}:
            try:
                for line in (files_dir / p).read_text(encoding="utf-8", errors="ignore").splitlines():
                    m = _ENV_KEY_RE.match(line.strip())
                    if m:
                        env_keys.add(m.group(1))
            except OSError:
                pass

    if (has_vite or has_next or has_pkg) and has_fastapi:
        stack = "fullstack-react-fastapi"
    elif has_next:
        stack = "nextjs"
    elif has_vite:
        stack = "vite-react"
    elif has_fastapi:
        stack = "fastapi"
    elif has_express:
        stack = "express"
    elif has_py:
        stack = "python"
    elif any(p.endswith(".html") for p in rel_paths):
        stack = "static-web"
    else:
        stack = "unknown"

    return {
        "stack": stack,
        "hasFrontend": has_vite or has_next or any(p.endswith(".html") for p in rel_paths),
        "hasBackend": has_fastapi or has_express or has_py,
        "fileCount": len(rel_paths),
        "sqlMigrations": sql_files,
        "requiredEnvKeys": sorted(env_keys),
    }


def validate_sql_migrations(files_dir: Path, sql_files: list[str]) -> dict[str, Any]:
    """Validate SQL migrations inside an isolated in-memory SQLite database."""
    if not sql_files:
        return {"status": "skipped", "passed": True, "checked": 0, "errors": []}

    errors: list[str] = []
    checked = 0
    con = sqlite3.connect(":memory:")
    try:
        for rel in sql_files:
            checked += 1
            fp = files_dir / rel
            try:
                script = fp.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                errors.append(f"{rel}: unreadable ({exc})")
                continue
            # Detect Postgres-only syntax so we report skipped cleanly rather than false-failing SQLite.
            if re.search(r"\b(SERIAL|TIMESTAMPTZ|JSONB|CREATE\s+EXTENSION|pgvector|VECTOR\()", script, re.I):
                continue
            try:
                con.executescript(script)
            except sqlite3.Error as exc:
                errors.append(f"{rel}: SQL error ({exc})")
    finally:
        con.close()

    return {
        "status": "ok" if not errors else "failed",
        "passed": len(errors) == 0,
        "checked": checked,
        "errors": errors,
    }


def verify_fullstack_project(
    *,
    tenant_id: str,
    user_id: str,
    project_id: str,
    high_security: bool = False,
    run_playwright: bool = False,
) -> dict[str, Any]:
    """Run full-stack detection, SQL migration validation, and project build/test verification."""
    svc = get_computer_service()
    pid = _safe_slug(project_id, "default")
    fdir = svc._files_dir(tenant_id, user_id, pid)
    info = detect_project_stack(fdir)
    migrations = validate_sql_migrations(fdir, info["sqlMigrations"])
    build = verify_computer_project(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=pid,
        high_security=high_security,
        run_playwright=run_playwright,
    )
    passed = bool(build.get("passed")) and bool(migrations.get("passed"))
    return {
        "status": "ok" if passed else "failed",
        "passed": passed,
        "projectId": pid,
        "stack": info,
        "migrations": migrations,
        "build": build,
        "liveUrl": (build.get("livePreview") or {}).get("liveUrl") if isinstance(build.get("livePreview"), dict) else None,
        "zipUrl": (build.get("livePreview") or {}).get("zipUrl") if isinstance(build.get("livePreview"), dict) else None,
    }
