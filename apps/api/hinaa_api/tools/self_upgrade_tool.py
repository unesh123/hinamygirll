"""Isolated-worktree self-integration & hard-gate verification tool for HINAA."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..agent.editor import EditError, str_replace
from ..harness.git_worktrees import GitWorktreeManager
from ..harness.repository_memory import RepositoryMemoryManager
from ..harness.verifier_brain import VerifierBrain
from ..skills.synthesize import synthesize_skill
from .registry import RiskTier, ToolDefinition, ToolEffect, registry
from .workspace_coding_tools import (
    _is_sensitive_write_target,
    _parse_command_argv,
    _relative_posix,
    _resolve_inside_workspace,
    _resolve_workspace_root,
    is_safe_verify_command,
)

_SHADOW_SKIP = frozenset({
    ".git",
    ".hina",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".pytest_tmp",
    ".ruff_cache",
})


class SelfUpgradeParams(BaseModel):
    action: Literal["propose_and_verify", "promote_verified", "synthesize_skill"] = Field(
        ..., description="Self-upgrade lifecycle action."
    )
    title: str = Field("HINAA Runtime Upgrade", max_length=160, description="Short title for the upgrade or ADR.")
    upgrade_id: str | None = Field(None, max_length=80, description="Existing verified upgrade ID (required for promote_verified).")
    patch_operations: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Ordered edits [{op: 'str_replace'|'write_file', file_path, old_text?, new_text?, content?}].",
    )
    verification_command: str = Field(
        "pytest apps/api/tests/test_agent_parity.py -q",
        max_length=400,
        description="Safe verification command run as hard gate in worktree and on promotion.",
    )
    skill_name: str | None = Field(None, max_length=80, description="Skill slug/title for synthesize_skill.")
    skill_description: str | None = Field(None, max_length=500, description="Skill trigger description.")
    skill_steps: list[str] = Field(default_factory=list, description="Ordered procedure steps for synthesize_skill.")
    skill_commands: list[str] = Field(default_factory=list, description="Verified commands for synthesize_skill.")
    skill_pitfalls: list[str] = Field(default_factory=list, description="Guardrails for synthesize_skill.")
    workspace_root: str | None = Field(None, max_length=500, description="Optional workspace root override.")


def _copy_shadow_workspace(src_root: Path, dst_root: Path) -> None:
    """Populate a non-git shadow workspace cleanly for isolated tests/sandboxes."""
    copied = 0
    for item in src_root.rglob("*"):
        if copied >= 400:
            break
        rel_parts = item.relative_to(src_root).parts
        if any(part in _SHADOW_SKIP for part in rel_parts):
            continue
        target = dst_root / item.relative_to(src_root)
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif item.is_file() and item.stat().st_size <= 2_000_000:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            copied += 1


def _run_verify_cmd(cmd_str: str, cwd: Path) -> dict[str, Any]:
    argv = _parse_command_argv(cmd_str)
    exe = Path(argv[0]).name.lower().rsplit(".", 1)[0]
    run_argv = [sys.executable, "-m", exe, *argv[1:]] if exe in ("pytest", "ruff") else argv
    env = os.environ.copy()
    py_paths = [str(cwd)]
    api_dir = cwd / "apps" / "api"
    if api_dir.is_dir():
        py_paths.insert(0, str(api_dir))
    if env.get("PYTHONPATH"):
        py_paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(py_paths)
    env["HINAA_LOCAL_WORKSPACE_DIR"] = str(cwd)

    t0 = time.perf_counter()
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(
        run_argv,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90.0,
        creationflags=creationflags,
        check=False,
    )
    return {
        "command": cmd_str,
        "exitCode": proc.returncode,
        "passed": proc.returncode == 0,
        "durationMs": round((time.perf_counter() - t0) * 1000, 2),
        "stdout": proc.stdout[-3000:],
        "stderr": proc.stderr[-1500:],
    }


def _atomic_write(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hinaa_upg_", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _upgrade_meta_path(main_root: Path, upgrade_id: str) -> Path:
    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in upgrade_id)[:80]
    up_dir = main_root / ".hina" / "upgrades"
    up_dir.mkdir(parents=True, exist_ok=True)
    return up_dir / f"{safe_id}.json"


async def hina_self_upgrade_handler(params: SelfUpgradeParams | dict[str, Any]) -> dict[str, Any]:
    if not isinstance(params, SelfUpgradeParams):
        params = SelfUpgradeParams.model_validate(params or {})

    try:
        main_root = _resolve_workspace_root(params.workspace_root)
    except ValueError as err:
        return {"status": "error", "code": "INVALID_WORKSPACE", "error": str(err)}

    if params.action == "synthesize_skill":
        sname = (params.skill_name or params.title or "").strip()
        sdesc = (params.skill_description or "").strip()
        if not sname or not sdesc or not params.skill_steps:
            return {
                "status": "error",
                "code": "INVALID_SKILL_INPUT",
                "error": "synthesize_skill requires skill_name, skill_description, and non-empty skill_steps.",
            }
        skills_root = main_root / ".agents" / "skills"
        synth = synthesize_skill(
            name=sname,
            description=sdesc,
            steps=params.skill_steps,
            commands=params.skill_commands,
            pitfalls=params.skill_pitfalls,
            output_root=skills_root,
        )
        return {
            "status": "success",
            "action": "synthesize_skill",
            "skillName": synth.name,
            "filePath": _relative_posix(main_root, synth.path),
            "validatedCommands": synth.validated_commands,
            "warnings": synth.warnings,
        }

    if not is_safe_verify_command(params.verification_command):
        return {
            "status": "error",
            "code": "UNSAFE_VERIFICATION_COMMAND",
            "error": "verification_command must be an allowlisted safe test/lint/build check.",
        }

    wt_mgr = GitWorktreeManager(workspace_root=str(main_root))

    if params.action == "propose_and_verify":
        if not params.patch_operations:
            return {
                "status": "error",
                "code": "NO_PATCH_OPERATIONS",
                "error": "propose_and_verify requires at least one patch operation.",
            }
        uid = params.upgrade_id or f"upg_{uuid.uuid4().hex[:10]}"
        wt_ctx = wt_mgr.create_worktree(uid, metadata={"title": params.title})
        wt_root = Path(wt_ctx.worktree_path).resolve()
        if not wt_ctx.is_git_worktree:
            _copy_shadow_workspace(main_root, wt_root)

        changed_files: list[str] = []
        try:
            for op_item in params.patch_operations[:20]:
                if not isinstance(op_item, dict):
                    raise ValueError("Each patch operation must be an object.")
                op_kind = str(op_item.get("op") or "str_replace").strip().lower()
                raw_fp = str(op_item.get("file_path") or "").strip()
                if not raw_fp:
                    raise ValueError("Patch operation missing file_path.")
                target = _resolve_inside_workspace(wt_root, raw_fp)
                rel = _relative_posix(wt_root, target)
                if _is_sensitive_write_target(rel):
                    raise ValueError(f"Refusing to modify sensitive path {rel!r}.")

                if op_kind == "write_file":
                    content = str(op_item.get("content") or "")
                    _atomic_write(target, content)
                elif op_kind == "str_replace":
                    old_text = str(op_item.get("old_text") or "")
                    new_text = str(op_item.get("new_text") or "")
                    str_replace(target, old_text, new_text, count=int(op_item.get("count") or 1))
                else:
                    raise ValueError(f"Unsupported patch op {op_kind!r}; use str_replace or write_file.")

                patched = target.read_text(encoding="utf-8", errors="replace")
                rep = VerifierBrain.verify_candidate_output(patched, file_path=rel)
                if not rep.valid:
                    raise ValueError(f"Verifier rejected {rel}: {'; '.join(rep.issues)}")
                if rel not in changed_files:
                    changed_files.append(rel)
        except (ValueError, EditError, OSError) as patch_exc:
            wt_mgr.remove_worktree(wt_ctx.subagent_id, force=True, delete_branch=True)
            return {
                "status": "error",
                "code": "UPGRADE_PATCH_FAILED",
                "upgradeId": uid,
                "error": str(patch_exc),
            }

        diff_txt = wt_mgr.diff_worktree(wt_ctx.subagent_id) if wt_ctx.is_git_worktree else ""
        receipt = _run_verify_cmd(params.verification_command, wt_root)
        status_label = "verified" if receipt["passed"] else "failed"
        record = {
            "upgrade_id": uid,
            "title": params.title,
            "status": status_label,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "worktree_id": wt_ctx.subagent_id,
            "worktree_path": str(wt_root),
            "branch_name": wt_ctx.branch_name,
            "is_git_worktree": wt_ctx.is_git_worktree,
            "files_changed": changed_files,
            "verification_command": params.verification_command,
            "receipt": receipt,
            "diff": diff_txt[:12_000],
        }
        _atomic_write(_upgrade_meta_path(main_root, uid), json.dumps(record, indent=2, ensure_ascii=False))

        if not receipt["passed"]:
            wt_mgr.remove_worktree(wt_ctx.subagent_id, force=True, delete_branch=True)
            return {
                "status": "error",
                "code": "UPGRADE_GATE_FAILED",
                "upgradeId": uid,
                "filesChanged": changed_files,
                "receipt": receipt,
                "diff": diff_txt[:4000],
                "error": f"Hard verification gate failed (exitCode={receipt['exitCode']}).",
            }

        return {
            "status": "success",
            "action": "propose_and_verify",
            "upgradeId": uid,
            "filesChanged": changed_files,
            "worktreePath": str(wt_root),
            "branchName": wt_ctx.branch_name,
            "receipt": receipt,
            "diff": diff_txt[:4000],
        }

    # action == "promote_verified"
    uid = (params.upgrade_id or "").strip()
    if not uid:
        return {"status": "error", "code": "MISSING_UPGRADE_ID", "error": "upgrade_id is required for promote_verified."}
    meta_path = _upgrade_meta_path(main_root, uid)
    if not meta_path.is_file():
        return {"status": "error", "code": "UPGRADE_NOT_FOUND", "error": f"Upgrade '{uid}' not found."}
    record = json.loads(meta_path.read_text(encoding="utf-8"))
    if record.get("status") != "verified" or not (record.get("receipt") or {}).get("passed"):
        return {
            "status": "error",
            "code": "UPGRADE_NOT_VERIFIED",
            "error": f"Refusing promotion: upgrade '{uid}' has not passed its isolated verification gate.",
        }

    wt_root = Path(record["worktree_path"]).resolve()
    if not wt_root.is_dir():
        return {"status": "error", "code": "WORKTREE_MISSING", "error": "Verified worktree no longer exists."}

    changed_files = list(record.get("files_changed") or [])
    backups: dict[str, str | None] = {}
    for rel in changed_files:
        dst = _resolve_inside_workspace(main_root, rel)
        backups[rel] = dst.read_text(encoding="utf-8", errors="replace") if dst.is_file() else None
        src = _resolve_inside_workspace(wt_root, rel)
        _atomic_write(dst, src.read_text(encoding="utf-8", errors="replace"))

    verify_cmd = str(record.get("verification_command") or params.verification_command)
    main_receipt = _run_verify_cmd(verify_cmd, main_root)
    if not main_receipt["passed"]:
        for rel, prior in backups.items():
            dst = _resolve_inside_workspace(main_root, rel)
            if prior is None:
                try:
                    dst.unlink(missing_ok=True)
                except OSError:
                    pass
            else:
                _atomic_write(dst, prior)
        record["status"] = "rolled_back"
        record["main_receipt"] = main_receipt
        _atomic_write(meta_path, json.dumps(record, indent=2, ensure_ascii=False))
        return {
            "status": "error",
            "code": "PROMOTION_ROLLED_BACK",
            "upgradeId": uid,
            "receipt": main_receipt,
            "error": "Main workspace verification failed after promotion; changes were rolled back atomically.",
        }

    wt_mgr.remove_worktree(str(record.get("worktree_id") or uid), force=True, delete_branch=True)
    record["status"] = "promoted"
    record["promoted_at"] = datetime.now(timezone.utc).isoformat()
    record["main_receipt"] = main_receipt
    _atomic_write(meta_path, json.dumps(record, indent=2, ensure_ascii=False))

    adr_rel = ""
    if (main_root / ".hina").is_dir():
        adr_rel = RepositoryMemoryManager(str(main_root)).record_decision(
            f"Self-Upgrade {uid}: {record.get('title', 'Runtime Update')}",
            f"Files changed: {', '.join(changed_files)}\nVerification (`{verify_cmd}`): exitCode={main_receipt['exitCode']} ({main_receipt['durationMs']} ms)",
        )

    return {
        "status": "success",
        "action": "promote_verified",
        "upgradeId": uid,
        "filesChanged": changed_files,
        "receipt": main_receipt,
        "adrPath": adr_rel,
    }


registry.register(
    ToolDefinition(
        name="hina_self_upgrade",
        display_name="System: Isolated Worktree Self-Upgrade",
        description=(
            "Propose & test HINAA codebase patches or new skills inside an isolated Git worktree with hard verification gates "
            "(AST/secret checks + allowlisted pytest/ruff/build), or promote a verified upgrade with automatic rollback."
        ),
        parameters={
            "action": {"type": "string", "enum": ["propose_and_verify", "promote_verified", "synthesize_skill"]},
            "title": {"type": "string", "description": "Short title for upgrade or learned skill."},
            "upgrade_id": {"type": "string", "description": "Verified upgrade ID for promote_verified."},
            "patch_operations": {
                "type": "array",
                "items": {"type": "object"},
                "description": "List of {op: 'str_replace'|'write_file', file_path, old_text?, new_text?, content?}.",
            },
            "verification_command": {"type": "string", "description": "Allowlisted verification command (e.g. 'pytest ...')."},
            "skill_name": {"type": "string", "description": "Skill slug/name for synthesize_skill."},
            "skill_description": {"type": "string", "description": "Trigger description for synthesize_skill."},
            "skill_steps": {"type": "array", "items": {"type": "string"}},
            "skill_commands": {"type": "array", "items": {"type": "string"}},
            "skill_pitfalls": {"type": "array", "items": {"type": "string"}},
            "workspace_root": {"type": "string"},
        },
        required_parameters=["action"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=True,
        risk_tier=RiskTier.TIER_3_PROCESS,
        risk_level="high",
        tool_effect=ToolEffect.EXECUTE_PROCESS,
        timeout_seconds=120,
    ),
    hina_self_upgrade_handler,
)
