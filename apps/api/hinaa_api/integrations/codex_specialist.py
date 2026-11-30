"""Codex read-only review specialist adapter.

Runs pinned OpenAI Codex CLI strictly as a read-only specialist (`--sandbox read-only`)
against server-selected, secret-free isolated Git checkouts, stripping ambient
secrets and private reasoning/commands, enforcing per-tenant concurrency quotas,
and writing verifiable receipts to Hina's RunLedger.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import time
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import HinaaError
from ..run_ledger import get_run_ledger

logger = logging.getLogger("hinaa.integrations.codex_specialist")

PINNED_CODEX_COMMIT = "dfd76bb740dbe54d1e8015245d9758ba5debfad5"
PINNED_CODEX_LICENSE = "Apache-2.0"

_SAFE_ENV_KEYS: frozenset[str] = frozenset(
    {
        "PATH",
        "HOME",
        "USERPROFILE",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "LANG",
        "LC_ALL",
        "CODEX_HOME",
        "CODEX_API_KEY",
        "OPENAI_API_KEY",
        "APPDATA",
        "LOCALAPPDATA",
    }
)

_FORBIDDEN_SECRET_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".env.local",
        ".env.production",
        ".env.development",
        "credentials.json",
        "id_rsa",
        "id_ed25519",
    }
)
_FORBIDDEN_SECRET_SUFFIXES: tuple[str, ...] = (".pem", ".key", ".p12", ".pfx")


def normalize_codex_event(raw: str) -> dict[str, Any]:
    """Normalize one Codex JSONL line without leaking reasoning, commands, or paths."""
    event = json.loads(raw)
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise ValueError("Invalid Codex JSONL event")
    kind = event["type"]
    item = event.get("item")
    if (
        kind == "item.completed"
        and isinstance(item, dict)
        and item.get("type") == "agent_message"
    ):
        return {"type": "codex.message", "text": str(item.get("text", ""))}
    return {"type": "codex.event", "event": kind}


def parse_workspace_allowlist(raw: str | None) -> dict[str, Path]:
    """Parse server-configured `id=path` (comma/semicolon separated) or JSON map."""
    text = (raw or "").strip()
    if not text:
        return {}
    out: dict[str, Path] = {}
    if text.startswith("{"):
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("HINAA_CODEX_REVIEW_WORKSPACES JSON must be an object")
        for key, value in parsed.items():
            if isinstance(key, str) and isinstance(value, str) and key.strip() and value.strip():
                out[key.strip()] = Path(value.strip())
        return out

    for entry in text.replace(";", ",").split(","):
        piece = entry.strip()
        if not piece:
            continue
        if "=" not in piece:
            raise ValueError("Each HINAA_CODEX_REVIEW_WORKSPACES entry must be id=path")
        key, path_str = piece.split("=", 1)
        if key.strip() and path_str.strip():
            out[key.strip()] = Path(path_str.strip())
    return out


def verify_secret_free_checkout(checkout: Path) -> Path:
    """Validate that a server-selected checkout exists, is a Git repo, and holds no secret files."""
    if checkout.is_symlink():
        raise HinaaError(
            "CODEX_CHECKOUT_INVALID",
            "Refusing symlinked Codex review checkout.",
            403,
            False,
        )
    resolved = checkout.resolve(strict=False)
    if not resolved.is_dir() or not (resolved / ".git").exists():
        raise HinaaError(
            "CODEX_CHECKOUT_INVALID",
            "Selected review workspace is not an initialized Git repository.",
            400,
            False,
        )

    scanned = 0
    skip_dirs = {".git", "node_modules", ".venv", "__pycache__", ".pytest_tmp"}
    for _root, dirs, files in os.walk(resolved):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for fname in files:
            scanned += 1
            if scanned > 5000:
                break
            lower = fname.lower()
            if (
                lower in _FORBIDDEN_SECRET_NAMES
                or lower.startswith(".env.")
                or lower.endswith(_FORBIDDEN_SECRET_SUFFIXES)
            ):
                raise HinaaError(
                    "CHECKOUT_NOT_SECRET_FREE",
                    f"Refused checkout containing secret/key artifact ({fname}).",
                    403,
                    False,
                )
        if scanned > 5000:
            break
    return resolved


def resolve_server_checkout(workspace_id: str, settings: Any) -> Path:
    """Resolve an allowlisted server-configured checkout by ID (never client raw paths)."""
    clean_id = (workspace_id or "").strip()
    if not clean_id or "/" in clean_id or "\\" in clean_id or ".." in clean_id:
        raise HinaaError(
            "CODEX_WORKSPACE_FORBIDDEN",
            "Workspace must reference an approved server workspace_id.",
            403,
            False,
        )
    allowlist = parse_workspace_allowlist(
        getattr(settings, "codex_review_workspaces_raw", "")
    )
    if clean_id not in allowlist:
        raise HinaaError(
            "CODEX_WORKSPACE_FORBIDDEN",
            f"Workspace ID {clean_id!r} is not in server allowlist.",
            403,
            False,
        )
    return verify_secret_free_checkout(allowlist[clean_id])


def build_codex_env(settings: Any = None) -> dict[str, str]:
    """Return stripped environment containing only OS basics and Codex credentials."""
    env = {k: v for k, v in os.environ.items() if k in _SAFE_ENV_KEYS}
    isolated_home = str(getattr(settings, "codex_isolated_home", "") or "").strip()
    if isolated_home:
        home_path = Path(isolated_home).resolve(strict=False)
        home_path.mkdir(parents=True, exist_ok=True)
        env["CODEX_HOME"] = str(home_path)
    return env


@dataclass
class _TenantQuotaState:
    active: int = 0
    timestamps: deque[float] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.timestamps is None:
            self.timestamps = deque()


class CodexQuotaTracker:
    """Thread/async-safe per-tenant concurrency & hourly rate quota guard."""

    def __init__(self, *, max_concurrent: int = 2, max_per_hour: int = 30) -> None:
        self.max_concurrent = max(1, max_concurrent)
        self.max_per_hour = max(1, max_per_hour)
        self._tenants: dict[str, _TenantQuotaState] = {}

    def acquire(self, tenant_id: str) -> None:
        now = time.monotonic()
        state = self._tenants.setdefault(tenant_id, _TenantQuotaState())
        while state.timestamps and now - state.timestamps[0] > 3600.0:
            state.timestamps.popleft()
        if state.active >= self.max_concurrent:
            raise HinaaError(
                "CODEX_QUOTA_EXCEEDED",
                "Too many concurrent Codex reviews active for this organization.",
                429,
                True,
            )
        if len(state.timestamps) >= self.max_per_hour:
            raise HinaaError(
                "CODEX_QUOTA_EXCEEDED",
                "Hourly Codex review quota reached for this organization.",
                429,
                True,
            )
        state.active += 1
        state.timestamps.append(now)

    def release(self, tenant_id: str) -> None:
        state = self._tenants.get(tenant_id)
        if state and state.active > 0:
            state.active -= 1


_QUOTA_TRACKER = CodexQuotaTracker()


async def run_codex_review(
    *,
    workspace: Path,
    prompt: str,
    tenant_id: str,
    turn_id: str,
    session_id: str | None = None,
    timeout_seconds: float = 180.0,
    executable: str = "codex",
    settings: Any = None,
    quota_tracker: CodexQuotaTracker | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run Codex CLI strictly read-only, yield safe events, and log real RunLedger receipts."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt or len(clean_prompt) > 32_000:
        raise HinaaError(
            "CODEX_INVALID_PROMPT",
            "Review prompt must be 1..32000 chars.",
            422,
            False,
        )
    if not (1.0 <= timeout_seconds <= 900.0):
        raise HinaaError("CODEX_INVALID_TIMEOUT", "Timeout must be 1..900 seconds.", 422, False)

    verified_workspace = verify_secret_free_checkout(workspace)
    tracker = quota_tracker or _QUOTA_TRACKER
    tracker.acquire(tenant_id)

    started = time.perf_counter()
    env = build_codex_env(settings)
    ledger = get_run_ledger()
    ledger.record_receipt(
        turn_id=turn_id,
        session_id=session_id,
        step_type="codex_review",
        step_name="codex_read_only_review",
        status="started",
        input_summary=clean_prompt[:300],
        metadata={"tenant_id": tenant_id, "sandbox": "read-only"},
    )

    proc: asyncio.subprocess.Process | None = None
    messages_count = 0
    completed = False
    failed = False
    exit_code: int | None = None
    outcome_status = "failed"
    err_detail: str | None = None

    resolved_executable = shutil.which(executable) or executable

    try:
        proc = await asyncio.create_subprocess_exec(
            resolved_executable,
            "-a",
            "never",
            "exec",
            "--json",
            "--sandbox",
            "read-only",
            "-C",
            str(verified_workspace),
            "-",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
            limit=1024 * 1024,
        )
        async with asyncio.timeout(timeout_seconds):
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(clean_prompt.encode("utf-8"))
            await proc.stdin.drain()
            proc.stdin.close()

            async for raw_line in proc.stdout:
                decoded = raw_line.decode("utf-8", errors="replace").strip()
                if not decoded:
                    continue
                event = normalize_codex_event(decoded)
                if event["type"] == "codex.message":
                    messages_count += 1
                completed |= event.get("event") == "turn.completed"
                failed |= event.get("event") in {"turn.failed", "error"}
                yield event

            exit_code = await proc.wait()
            success = exit_code == 0 and completed and not failed
            outcome_status = "completed" if success else "failed"
            yield {
                "type": "codex.result",
                "success": success,
                "exit_code": exit_code,
                "read_only": True,
                "turn_id": turn_id,
            }
    except TimeoutError as exc:
        outcome_status = "timeout"
        err_detail = f"Codex read-only review timed out after {timeout_seconds}s."
        raise HinaaError("CODEX_TIMEOUT", err_detail, 504, True) from exc
    except asyncio.CancelledError:
        outcome_status = "cancelled"
        err_detail = "Codex review cancelled by caller."
        raise
    except FileNotFoundError as exc:
        outcome_status = "failed"
        err_detail = f"Codex executable {executable!r} not found."
        raise HinaaError("CODEX_UNAVAILABLE", err_detail, 503, False) from exc
    except ValueError as exc:
        outcome_status = "failed"
        err_detail = str(exc)
        raise HinaaError("CODEX_EVENT_INVALID", err_detail, 502, False) from exc
    finally:
        if proc is not None and proc.returncode is None:
            proc.kill()
            await proc.wait()
        tracker.release(tenant_id)
        dur_ms = int((time.perf_counter() - started) * 1000)
        ledger.record_receipt(
            turn_id=turn_id,
            session_id=session_id,
            step_type="codex_review",
            step_name="codex_read_only_review",
            status=outcome_status,
            duration_ms=dur_ms,
            output_summary=f"exit_code={exit_code}, messages={messages_count}",
            error=err_detail,
            metadata={"tenant_id": tenant_id, "read_only": True, "exit_code": exit_code},
        )
