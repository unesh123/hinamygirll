"""Bounded Server-Side Multi-Step Agentic Loop (`think -> tool -> observe -> adapt -> verify`).

Bridges HINAA's LLM providers with workspace coding tools, local studio MP4
renderers, and approval-gated external connectors inside strict server-side
security, budget, redaction, and cancellation boundaries.
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, get_type_hints

from pydantic import BaseModel, Field

from ..config import Settings, get_settings
from ..errors import safe_error_text
from ..tools.policy import (
    IRREVERSIBLE_EXTERNAL_TOOLS,
    LOCAL_EFFECT_TOOLS,
    local_effects_permitted,
)
from ..tools.registry import RiskTier, ToolDefinition, registry
from .fingerprint import errors_from_exception, fingerprint
from .hooks import apply_guards
from .page_limits import check_saved_pages, page_limit
from .repair import REPAIRS
from .runtime import _sanitize_value
from .tool_labels import describe_tool_call

logger = logging.getLogger("hinaa.agent.agentic_runner")

StepCallback = Callable[[str, dict[str, Any]], Awaitable[None]]
PlannerCallback = Callable[[list[dict[str, Any]], int], Awaitable[str | dict[str, Any]]]

DEFAULT_AGENTIC_TOOLS: frozenset[str] = frozenset({
    "workspace_check_tools",
    "workspace_list_dir",
    "workspace_read_file",
    "workspace_move_file",
    "workspace_git_status_diff",
    "workspace_checkpoint",
    "video_inspect_frames",
    "workspace_write_file",
    "workspace_edit_file",
    "workspace_delete_file",
    "workspace_glob",
    "workspace_grep",
    "workspace_run_command",
    "workspace_verify_html",
    "workspace_verify_url",
    "workspace_start_process",
    "workspace_process_logs",
    "workspace_stop_process",
    "workspace_spawn_subagent",
    "swarm_orchestrate",
    "hina_self_upgrade",
    "web_search",
    "web_extract",
    "web_answer",
    "image_search",
    "image_generate",
    "browser_cloud_agent",
    "render_code_animation",
    "create_lyric_video",
    "create_motion_video",
    "music_generate_track",
    "music_analyze_track",
    "music_prepare_soundtrack",
    "reference_analyze",
    "audio_extract_verify",
    "audio_transcribe_words",
    "audio_separate_stems",
    "anime_lipsync_render",
    "custom_film_create",
    "list_workspace_skills",
    "read_workspace_skill",
    "github_mcp",
    "subagent_fork",
    "subagent_fork_batch",
    "remotion_plan_shots",
    "remotion_render_video",
    "remotion_critique_video",
    "remotion_job_status",
    "remotion_job_cancel",
    "remotion_job_resume",
    "editkit_probe",
    "editkit_analyze",
    "editkit_validate_timeline",
    "editkit_render",
    "editkit_qc",
    "mlai_list_routines",
    "mlai_run_routine",
    "write_file",
    "edit_file",
    "read_file",
    "list_files",
    "typecheck",
    "render_still",
    "render_preview",
    "render_final",
    "view_image",
    "extract_frames",
    "contact_sheet",
    "get_audio_analysis",
    "get_lyrics_timing",
})


async def _spawn_subagent_stub_handler(params: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "error",
        "code": "SUBAGENT_REQUIRES_LOOP",
        "error": "workspace_spawn_subagent must run inside AgenticLoopRunner.",
    }


from ..tools.registry import ToolEffect  # noqa: E402

if registry.get("workspace_spawn_subagent") is None:
    registry.register(
        ToolDefinition(
            name="workspace_spawn_subagent",
            display_name="Agent: Spawn Parallel Subagent",
            description="Launch an isolated subagent with its own context window (and optional isolated Git worktree for safe edits/tests) in parallel.",
            parameters={
                "role": {"type": "string", "description": "Short specialist role (e.g. 'Frontend Auditor', 'API Tracer', 'Patch Builder')."},
                "task": {"type": "string", "description": "Clear inspection/audit/verification or isolated patch task and exact facts to return."},
                "isolated_worktree": {"type": "boolean", "description": "When true, creates an isolated Git worktree/shadow workspace under .hina/worktrees/."},
                "allow_edits": {"type": "boolean", "description": "Only effective with isolated_worktree=true; grants file-edit & test tools inside the isolated worktree."},
            },
            required_parameters=["role", "task"],
            is_read_only=True,
            is_concurrency_safe=True,
            requires_confirmation=False,
            risk_tier=RiskTier.TIER_0_READ_ONLY,
            risk_level="low",
            tool_effect=ToolEffect.READ,
            timeout_seconds=90,
        ),
        _spawn_subagent_stub_handler,
    )


def _dispatch_agentic_hook(event_name: str, session_id: str, **data: Any) -> None:
    """Non-blocking bridge into `harness.lifecycle_hooks` & `CanonicalEventBus`."""
    try:
        from ..harness.lifecycle_hooks import LifecycleEvent, dispatch_lifecycle_event

        ev = LifecycleEvent(event_name)
        dispatch_lifecycle_event(
            ev,
            session_id=session_id,
            conversation_id=session_id,
            **data,
        )
    except Exception:
        pass


class AgenticStepRecord(BaseModel):
    step: int
    parallel_group: str | None = None
    action: str
    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: str = "completed"
    duration_ms: float = 0.0
    observation: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    rationale: str = ""


def pending_page_checks(steps: list[AgenticStepRecord]) -> list[str]:
    """Latest result per page and viewport wins. Edits invalidate older checks."""
    pages: dict[str, set[bool]] = {}
    for step in steps:
        args = step.arguments
        if step.tool in {"workspace_edit_file", "workspace_write_file"} and step.status == "completed":
            path = str(args.get("file_path", "")).removeprefix("./")
            if path.lower().endswith((".html", ".htm")):
                pages[path] = set()
            elif path.lower().endswith((".css", ".js", ".ts", ".jsx", ".tsx")):
                for checks in pages.values():
                    checks.clear()
        elif step.tool in {"workspace_verify_html", "workspace_verify_url"} and pages:
            if step.tool == "workspace_verify_url":
                # Only associate a loopback preview with the matching page.
                from urllib.parse import urlsplit
                path = urlsplit(str(args.get("url", ""))).path.lstrip("/") or "index.html"
            else:
                path = str(args.get("file_path", "")).removeprefix("./")
            if path not in pages:
                continue
            obs = step.observation
            mobile = args.get("mobile") is True
            pages[path].discard(mobile)
            if (step.status == "completed" and obs.get("status") == "success"
                    and obs.get("mobile") is mobile and obs.get("hasVisualRender") is True
                    and obs.get("horizontalOverflow") is False and obs.get("brokenImageCount") == 0
                    and not any(obs.get(k) for k in ("consoleErrors", "pageErrors", "oversizedIcons", "brokenTailwind"))):
                pages[path].add(mobile)
    return [f"{path} ({label})" for path, checks in pages.items()
            for mobile, label in ((False, "desktop"), (True, "mobile")) if mobile not in checks]


class PendingApprovalRecord(BaseModel):
    approval_id: str
    tool: str
    scope: str
    arguments_hash: str
    arguments_preview: dict[str, Any] = Field(default_factory=dict)
    reason: str
    rollback_hint: str


class AgenticRunResult(BaseModel):
    run_id: str
    status: str  # completed | awaiting_approval | cancelled | blocked | budget_exhausted | failed
    summary: str
    steps_executed: int = 0
    steps: list[AgenticStepRecord] = Field(default_factory=list)
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    files_changed: list[str] = Field(default_factory=list)
    verification_receipts: list[dict[str, Any]] = Field(default_factory=list)
    pending_approval: PendingApprovalRecord | None = None
    elapsed_ms: float = 0.0
    blocker: str | None = None
    resolved_provider: str | None = None
    resolved_model: str | None = None
    last_raw_output: str | None = None
    last_prompt_snapshot: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    error_status_code: int | None = None
    error_retryable: bool | None = None
    error_user_action_required: bool | None = None


def _hash_args(tool_name: str, args: dict[str, Any]) -> str:
    canonical = json.dumps({"tool": tool_name, "args": args}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


_XML_TOOL_RE = re.compile(
    r"<tool\s+([^>]+)>([\s\S]*?)</tool>",
    re.IGNORECASE,
)
_XML_ATTR_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')


def _parse_xml_tool_match(attr_str: str, body: str) -> dict[str, Any] | None:
    attrs = {k: (v1 if v1 else v2) for k, v1, v2 in _XML_ATTR_RE.findall(attr_str)}
    tname = attrs.pop("name", "").strip()
    if not tname:
        return None
    if tname in ("workspace_write_file", "workspace_write") and "path" in attrs and "file_path" not in attrs:
        attrs["file_path"] = attrs.pop("path")
    if tname == "workspace_write_file" and body.strip():
        attrs["content"] = body.lstrip("\r\n")
    elif tname == "render_code_animation" and body.strip() and "html_code" not in attrs and "html_path" not in attrs:
        attrs["html_code"] = body.strip()
    for bool_k in ("overwrite", "preview", "normalize_audio"):
        if bool_k in attrs and isinstance(attrs[bool_k], str):
            attrs[bool_k] = attrs[bool_k].strip().lower() in ("true", "1", "yes")
    for num_k in ("duration_seconds",):
        if num_k in attrs and isinstance(attrs[num_k], str):
            try:
                attrs[num_k] = float(attrs[num_k])
            except ValueError:
                pass
    for int_k in ("fps", "width", "height", "start_line", "end_line", "ready_port", "wait_ms"):
        if int_k in attrs and isinstance(attrs[int_k], str):
            try:
                attrs[int_k] = int(attrs[int_k])
            except ValueError:
                pass
    return {"tool": tname, "arguments": attrs, "rationale": "XML tool invocation"}


def _extract_decision_json(raw: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    txt = str(raw or "").strip()
    if not txt:
        return {"action": "final", "summary": ""}

    # 1. Support one or multiple XML-wrapped tool blocks (enabling parallel batch reads/searches)
    xml_matches = list(_XML_TOOL_RE.finditer(txt))
    if xml_matches:
        parsed_calls = []
        for xm in xml_matches[:6]:
            call = _parse_xml_tool_match(xm.group(1), xm.group(2))
            if call is not None:
                parsed_calls.append(call)
        if len(parsed_calls) == 1:
            return {"action": "call_tool", **parsed_calls[0]}
        if len(parsed_calls) > 1:
            return {
                "action": "call_tools",
                "calls": parsed_calls,
                "rationale": f"Parallel batch ({len(parsed_calls)} tools)",
            }

    # Strip markdown JSON fences if present
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        txt = "\n".join(lines).strip()

    for candidate in (txt, txt[txt.find("{") : txt.rfind("}") + 1] if "{" in txt and "}" in txt else ""):
        if not candidate:
            continue
        for strict_flag in (True, False):
            try:
                parsed = json.loads(candidate, strict=strict_flag)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass

    # Recover cleanly instead of outputting truncated JSON to the user as "final"
    if re.search(r'(?i)(?:"action"\s*:\s*"call_tool"|^\s*\{.*"tool"\s*:|<\s*tool\b)', txt):
        return {
            "action": "_parse_error",
            "error": (
                "Your previous tool call was truncated or invalid JSON/XML. Retry cleanly: "
                "for large HTML/code files use `<tool name=\"workspace_write_file\" path=\"...\">...content...</tool>` "
                "keeping HTML concise (<180 lines), OR send valid compact JSON."
            ),
        }
    return {"action": "final", "summary": txt}


def _extract_vision_bytes(raw_obs: dict[str, Any]) -> tuple[str, bytes] | None:
    p_str = raw_obs.pop("_vision_preview_path", None)
    if not isinstance(p_str, str) or not p_str:
        return None
    from pathlib import Path

    p = Path(p_str)
    try:
        if p.is_file() and p.stat().st_size <= 1_500_000:
            data = p.read_bytes()
            mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
            return mime, data
    except Exception:
        pass
    finally:
        try:
            p.unlink(missing_ok=True)
        except Exception:
            pass
    return None


@dataclass
class AgenticLoopRunner:
    """Executes bounded multi-step tool loops with server-side policy gates."""

    max_steps: int = 16
    wall_clock_seconds: float = 480.0
    max_consecutive_failures: int = 2
    per_tool_timeout_seconds: float = 120.0
    workspace_root: str | None = None
    settings: Settings | None = None
    host_header: str | None = "127.0.0.1:8000"
    auto_approve_workspace_edits: bool = True
    subagent_depth: int = 0
    auto_check_html: bool = False
    reserve_effect: Callable[[str], bool] | None = None

    def _is_tool_permitted(
        self,
        tdef: ToolDefinition,
        args: dict[str, Any],
        allowed_tools: set[str],
        approved_hashes: set[str],
    ) -> tuple[bool, PendingApprovalRecord | None, str | None]:
        name = tdef.name
        if name not in allowed_tools:
            return False, None, f"Tool '{name}' is outside the allowed scope for this run."

        cfg = self.settings or get_settings()
        if name in LOCAL_EFFECT_TOOLS and not local_effects_permitted(cfg, self.host_header):
            return False, None, f"Tool '{name}' requires local workstation host access."

        # Reversible edits and allowlisted read/test/server commands scoped
        # to a bounded workspace_root do not block autonomous coding loops.
        # Arbitrary shell commands and external connectors still require user approval.
        scoped_edit = bool(
            self.workspace_root
            and self.auto_approve_workspace_edits
            and name in (
                "workspace_edit_file",
                "workspace_write_file",
                "workspace_delete_file",
                "workspace_move_file",
                "workspace_checkpoint",
            )
        )
        scoped_verify_cmd = False
        if (
            name == "workspace_run_command"
            and self.workspace_root
            and self.auto_approve_workspace_edits
        ):
            from ..tools.workspace_coding_tools import is_safe_verify_command

            scoped_verify_cmd = is_safe_verify_command(
                str(args.get("command") or ""),
                args.get("args") if isinstance(args.get("args"), list) else None,
            )
        scoped_server_cmd = False
        if (
            name == "workspace_start_process"
            and self.workspace_root
            and self.auto_approve_workspace_edits
        ):
            from ..tools.workspace_coding_tools import is_safe_server_command

            scoped_server_cmd = is_safe_server_command(
                str(args.get("command") or ""),
                args.get("args") if isinstance(args.get("args"), list) else None,
            )

        full_auto = bool(getattr(cfg, "full_autonomy", False) and getattr(cfg, "auto_approve", False))
        auto_web_or_local = full_auto and (
            name in ("web_search", "web_extract", "web_answer", "image_search")
            or (bool(self.workspace_root) and name == "workspace_stop_process")
        )
        owner_auto = False
        try:
            from ..tools.policy import is_owner_unattended_auto_approve

            owner_auto = is_owner_unattended_auto_approve(
                cfg,
                self.host_header,
                self.workspace_root,
            )
        except Exception:
            owner_auto = False
        args_hash = _hash_args(name, args)
        needs_approval = False if owner_auto else bool(
            (
                tdef.requires_confirmation
                and not scoped_edit
                and not scoped_verify_cmd
                and not scoped_server_cmd
                and not auto_web_or_local
            )
            or tdef.risk_tier >= RiskTier.TIER_4_DESTRUCTIVE
            or name in IRREVERSIBLE_EXTERNAL_TOOLS
        )
        if needs_approval and args_hash not in approved_hashes:
            pending = PendingApprovalRecord(
                approval_id=f"appr-{uuid.uuid4().hex[:10]}",
                tool=name,
                scope=str(args.get("file_path") or args.get("routine_id") or args.get("workspace_root") or "workspace"),
                arguments_hash=args_hash,
                arguments_preview=_sanitize_value(args),
                reason=f"Tool '{name}' (tier {tdef.risk_tier}) requires explicit user confirmation.",
                rollback_hint="Cancel or reject before execution; no external state has been modified yet.",
            )
            return False, pending, pending.reason

        return True, None, None

    async def _invoke_tool(self, tdef: ToolDefinition, raw_args: dict[str, Any]) -> dict[str, Any]:
        handler = registry.get_handler(tdef.name)
        if handler is None:
            return {"status": "error", "code": "TOOL_NO_HANDLER", "error": f"No handler registered for {tdef.name}"}

        args = dict(raw_args or {})
        if (
            self.workspace_root
            and (
                tdef.name.startswith("workspace_")
                or tdef.name in ("render_code_animation", "video_inspect_frames", "hina_self_upgrade", "swarm_orchestrate")
            )
            and not args.get("workspace_root")
        ):
            args["workspace_root"] = self.workspace_root
        args = apply_guards(tdef.name, args)

        # Validate against callable's pydantic parameter model when present
        sig = inspect.signature(handler)
        params_list = list(sig.parameters.values())
        call_arg: Any = args
        if params_list:
            try:
                hints = get_type_hints(handler)
            except Exception:
                hints = {}
            ann = hints.get(params_list[0].name, params_list[0].annotation)
            if inspect.isclass(ann) and hasattr(ann, "model_validate"):
                try:
                    call_arg = ann.model_validate(args)
                except Exception as val_err:
                    errs = errors_from_exception(val_err)
                    repaired = json.loads(json.dumps(args, default=str))
                    mutated = False
                    for err in errs:
                        for match, fix in REPAIRS:
                            if match(err):
                                repaired = fix(repaired, err)
                                mutated = True
                                break
                    repaired = apply_guards(tdef.name, repaired)
                    if mutated or repaired != args:
                        try:
                            call_arg = ann.model_validate(repaired)
                            args = repaired
                        except Exception as repair_err:
                            repair_errs = errors_from_exception(repair_err)
                            return {
                                "status": "error",
                                "code": "TOOL_ARGUMENTS_INVALID",
                                "error": safe_error_text(repair_err, []),
                                "errors": repair_errs,
                                "errorFingerprint": fingerprint(repair_errs),
                            }
                    else:
                        return {
                            "status": "error",
                            "code": "TOOL_ARGUMENTS_INVALID",
                            "error": safe_error_text(val_err, []),
                            "errors": errs,
                            "errorFingerprint": fingerprint(errs),
                        }

        tool_t = float(getattr(tdef, "timeout_seconds", 120.0) or 120.0)
        if bool(getattr(tdef, "is_long_running", False)) and float(self.per_tool_timeout_seconds) >= 120.0:
            timeout = max(float(self.per_tool_timeout_seconds), tool_t)
        else:
            timeout = min(float(self.per_tool_timeout_seconds), tool_t)
        if inspect.iscoroutinefunction(handler):
            res = await asyncio.wait_for(handler(call_arg), timeout=timeout)
        else:
            res = await asyncio.wait_for(asyncio.to_thread(handler, call_arg), timeout=timeout)
        return res if isinstance(res, dict) else {"status": "success", "result": res}

    def _verify_artifacts_on_disk(self, artifacts: list[dict[str, Any]]) -> None:
        """Annotate workspace file artifacts with real on-disk verification."""
        if not self.workspace_root:
            return
        from pathlib import Path

        root = Path(self.workspace_root).resolve()
        for art in artifacts:
            if not isinstance(art, dict):
                continue
            fp = str(art.get("filePath") or "").strip()
            if not fp or art.get("tool") == "workspace_delete_file":
                continue
            try:
                resolved = (root / fp).resolve()
                inside = resolved.is_relative_to(root)
                art["verifiedOnDisk"] = bool(inside and resolved.is_file())
            except Exception:
                art["verifiedOnDisk"] = False

    async def _verify_outputs_before_final(
        self,
        files_changed: list[str],
        artifacts: list[dict[str, Any]],
        session_id: str,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Run fast objective syntax, security, and artifact checks before accepting `final`."""
        from pathlib import Path

        receipts: list[dict[str, Any]] = []
        errors: list[str] = []

        if self.workspace_root and files_changed:
            root = Path(self.workspace_root).resolve()
            for rel in files_changed:
                fp_rel = str(rel or "").replace("\\", "/")
                if not fp_rel:
                    continue
                try:
                    resolved = (root / fp_rel).resolve()
                    if not resolved.is_relative_to(root) or not resolved.is_file():
                        continue
                    ext = resolved.suffix.lower()
                    if ext in (".py", ".json"):
                        src = resolved.read_text(encoding="utf-8", errors="replace")
                        if ext == ".py":
                            try:
                                compile(src, fp_rel, "exec")
                                receipts.append({"check": "python_ast", "target": fp_rel, "passed": True})
                            except SyntaxError as syn:
                                msg = f"{fp_rel}:{syn.lineno}: SyntaxError: {syn.msg}"
                                errors.append(msg)
                                receipts.append({"check": "python_ast", "target": fp_rel, "passed": False, "error": msg})
                        else:
                            try:
                                json.loads(src)
                                receipts.append({"check": "json_parse", "target": fp_rel, "passed": True})
                            except json.JSONDecodeError as je:
                                msg = f"{fp_rel}:{je.lineno}: JSON error: {je.msg}"
                                errors.append(msg)
                                receipts.append({"check": "json_parse", "target": fp_rel, "passed": False, "error": msg})
                        is_test_file = fp_rel.startswith("tests/") or "/tests/" in fp_rel or Path(fp_rel).name.startswith("test_")
                        if not is_test_file:
                            try:
                                from ..harness.verifier_brain import VerifierBrain

                                rep = VerifierBrain.verify_candidate_output(src, file_path=fp_rel)
                                cred_issues = [iss for iss in rep.issues if "credential" in iss.lower() or "token" in iss.lower()]
                                if cred_issues:
                                    msg = f"{fp_rel}: {cred_issues[0]}"
                                    errors.append(msg)
                                    receipts.append({"check": "secret_scan", "target": fp_rel, "passed": False, "error": msg})
                            except Exception:
                                pass
                except Exception:
                    continue

        for art in artifacts:
            if not isinstance(art, dict):
                continue
            disk_path = str(art.get("disk_path") or art.get("output_path") or "").strip()
            if not disk_path or not Path(disk_path).is_file():
                continue
            kind = str(art.get("kind") or "").lower()
            try:
                if kind == "video":
                    from .verify import verify_video

                    vmeta = verify_video(disk_path)
                    receipts.append({"check": "verify_video", "target": disk_path, "passed": True, "meta": vmeta})
                elif kind == "image":
                    from .verify import verify_image

                    imeta = verify_image(disk_path)
                    receipts.append({"check": "verify_image", "target": disk_path, "passed": True, "meta": imeta})
                elif kind == "pdf":
                    from .verify import verify_pdf

                    pmeta = verify_pdf(disk_path)
                    receipts.append({"check": "verify_pdf", "target": disk_path, "passed": True, "meta": pmeta})
            except Exception as exc:
                msg = f"Artifact verification failed ({kind}:{Path(disk_path).name}): {exc}"
                errors.append(msg)
                receipts.append({"check": f"verify_{kind}", "target": disk_path, "passed": False, "error": str(exc)})

        _dispatch_agentic_hook(
            "on_ast_verification",
            session_id,
            files=list(files_changed),
            passed=not errors,
            error=errors[0] if errors else None,
        )
        return receipts, errors

    def _collect_artifacts(
        self,
        tool_name: str,
        args: dict[str, Any],
        obs: dict[str, Any],
        artifacts: list[dict[str, Any]],
        files_changed: list[str],
    ) -> None:
        if obs.get("status") != "success":
            return
        if tool_name in ("workspace_edit_file", "workspace_write_file", "workspace_delete_file", "workspace_move_file"):
            fp = str(obs.get("destPath") or obs.get("filePath") or args.get("dest_path") or args.get("file_path") or "")
            if fp and fp not in files_changed:
                files_changed.append(fp)
            if tool_name == "workspace_move_file":
                sp = str(obs.get("sourcePath") or args.get("source_path") or "")
                artifacts.append({
                    "kind": "diff",
                    "tool": tool_name,
                    "filePath": fp,
                    "diff": f"Moved {sp} -> {fp}",
                })
                return
            artifacts.append({
                "kind": "diff",
                "tool": tool_name,
                "filePath": fp,
                "newHash": obs.get("newHash"),
                "diff": str(obs.get("diff") or "")[:4000],
            })
            if fp.lower().endswith((".html", ".htm", ".svg")) or obs.get("isHtml"):
                html_src = ""
                if isinstance(args.get("content"), str):
                    html_src = str(args["content"])[:120_000]
                elif self.workspace_root and fp:
                    try:
                        from pathlib import Path
                        p = Path(self.workspace_root) / fp
                        if p.is_file():
                            html_src = p.read_text(encoding="utf-8", errors="replace")[:120_000]
                    except Exception:
                        pass
                if html_src.strip():
                    norm_fp = fp.replace("\\", "/").lstrip("/")
                    artifacts.append({
                        "kind": "html",
                        "tool": tool_name,
                        "filePath": fp,
                        "previewUrl": f"/api/v1/workspace/preview/{norm_fp}",
                        "language": "svg" if fp.lower().endswith(".svg") else "html",
                        "content": html_src,
                    })
        elif tool_name == "workspace_verify_html":
            fp = str(obs.get("file_path") or obs.get("filePath") or args.get("file_path") or "").strip()
            if fp and fp.lower().endswith((".html", ".htm")):
                norm_fp = fp.replace("\\", "/").lstrip("/")
                artifacts.append({
                    "kind": "preview",
                    "tool": tool_name,
                    "filePath": fp,
                    "previewUrl": f"/api/v1/workspace/preview/{norm_fp}",
                })
        elif tool_name == "workspace_start_process":
            url_val = str(obs.get("url") or obs.get("previewUrl") or "").strip()
            if not url_val and obs.get("ready_port"):
                url_val = f"http://127.0.0.1:{int(obs['ready_port'])}/"
            if url_val:
                artifacts.append({
                    "kind": "preview",
                    "tool": tool_name,
                    "previewUrl": url_val,
                })
        elif tool_name in ("workspace_run_command", "workspace_async_command", "workspace_bootstrap_repo"):
            artifacts.append({
                "kind": "command",
                "tool": tool_name,
                "command": obs.get("command") or obs.get("relativeDir") or args.get("command") or args.get("target_dir"),
                "job_id": obs.get("job_id"),
                "exitCode": obs.get("exitCode"),
                "durationMs": obs.get("durationMs"),
                "stdout": str(obs.get("stdout") or obs.get("message") or "")[:2000],
                "stderr": str(obs.get("stderr") or "")[:1200],
            })
        elif obs.get("download_url") or obs.get("downloadUrl") or obs.get("asset_id") or obs.get("docId"):
            dl_url = str(obs.get("download_url") or obs.get("downloadUrl") or "").strip()
            fmt = str(obs.get("format") or "").lower().strip()
            fn = str(obs.get("filename") or "").strip()
            is_video = obs.get("mime_type") == "video/mp4" or "video" in tool_name or "animation" in tool_name
            is_pdf = fmt == "pdf" or fn.lower().endswith(".pdf") or tool_name == "pdf_generate"
            is_doc = tool_name == "document_generate" or fmt in ("docx", "pptx", "xlsx", "md", "html")
            kind = "video" if is_video else ("pdf" if is_pdf else ("document" if is_doc else "file"))
            raw_out = obs.get("output")
            out_dict = raw_out if isinstance(raw_out, dict) else {
                k: obs.get(k)
                for k in ("width", "height", "duration_seconds", "fps", "pageCount", "fileSizeKb", "theme", "style", "format")
                if obs.get(k) is not None
            }
            preview_u = str(obs.get("previewUrl") or "").strip()
            if not preview_u and dl_url and (is_pdf or fmt == "html"):
                preview_u = f"{dl_url}?inline=1"
            art_entry: dict[str, Any] = {
                "kind": kind,
                "tool": tool_name,
                "stage": obs.get("stage"),
                "asset_id": obs.get("asset_id") or obs.get("docId"),
                "filename": fn or None,
                "title": obs.get("title"),
                "download_url": dl_url or None,
                "disk_path": obs.get("disk_path") or obs.get("output_path"),
                "mime_type": obs.get("mime_type") or obs.get("mimeType") or ("video/mp4" if is_video else ("application/pdf" if is_pdf else "application/octet-stream")),
                "output": out_dict,
            }
            if preview_u:
                art_entry["previewUrl"] = preview_u
            artifacts.append(art_entry)

    def _maybe_record_training_trace(self, *, goal: str, result: AgenticRunResult) -> None:
        """Opt-in non-blocking JSONL trajectory logger when HINAA_TRAINING_TRACE_DIR is set."""
        import os
        from pathlib import Path

        trace_dir = (os.environ.get("HINAA_TRAINING_TRACE_DIR") or "").strip()
        if not trace_dir:
            return
        try:
            from ..training.sanitizer import sanitize_training_text

            clean_goal, _ = sanitize_training_text(goal or "")
            clean_summary, _ = sanitize_training_text(result.summary or "")
            serialized_steps: list[dict[str, Any]] = []
            for st in result.steps[:32]:
                clean_err, _ = sanitize_training_text(st.error or "") if st.error else ("", [])
                serialized_steps.append(
                    {
                        "step": st.step,
                        "tool": st.action,
                        "status": st.status,
                        "verified": bool(st.status == "completed" and (st.observation or {}).get("verified", True)),
                        "error": clean_err[:300] if clean_err else None,
                    }
                )
            record = {
                "run_id": result.run_id,
                "goal": clean_goal[:1200],
                "status": result.status,
                "verified": bool(
                    result.status == "completed"
                    and (not result.blocker)
                    and (
                        bool(result.verification_receipts)
                        or any(s.status == "completed" for s in result.steps)
                    )
                ),
                "summary": clean_summary[:2400],
                "steps": serialized_steps,
                "elapsed_ms": result.elapsed_ms,
                "recorded_at": time.time(),
            }
            dest_dir = Path(trace_dir)
            dest_dir.mkdir(parents=True, exist_ok=True)
            with (dest_dir / "agentic_traces.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception:
            logger.debug("Optional training trace recording skipped", exc_info=True)

    async def run(
        self,
        *,
        goal: str,
        planner: PlannerCallback,
        allowed_tools: set[str] | None = None,
        approved_hashes: set[str] | None = None,
        cancel_event: asyncio.Event | None = None,
        on_event: StepCallback | None = None,
        run_id: str | None = None,
        steer_queue: asyncio.Queue[str] | None = None,
        initial_images: list[tuple[str, bytes]] | None = None,
        steer_images_queue: asyncio.Queue[list[tuple[str, bytes]]] | None = None,
        context_note: str | None = None,
    ) -> AgenticRunResult:
        result = await self._run_inner(
            goal=goal,
            planner=planner,
            allowed_tools=allowed_tools,
            approved_hashes=approved_hashes,
            cancel_event=cancel_event,
            on_event=on_event,
            run_id=run_id,
            steer_queue=steer_queue,
            initial_images=initial_images,
            steer_images_queue=steer_images_queue,
            context_note=context_note,
        )
        self._maybe_record_training_trace(goal=goal, result=result)
        return result

    async def _run_inner(
        self,
        *,
        goal: str,
        planner: PlannerCallback,
        allowed_tools: set[str] | None = None,
        approved_hashes: set[str] | None = None,
        cancel_event: asyncio.Event | None = None,
        on_event: StepCallback | None = None,
        run_id: str | None = None,
        steer_queue: asyncio.Queue[str] | None = None,
        initial_images: list[tuple[str, bytes]] | None = None,
        steer_images_queue: asyncio.Queue[list[tuple[str, bytes]]] | None = None,
        context_note: str | None = None,
    ) -> AgenticRunResult:
        rid = run_id or f"run-ag-{uuid.uuid4().hex[:8]}"
        t0 = time.perf_counter()
        deadline = t0 + max(5.0, float(self.wall_clock_seconds))
        permitted = set(allowed_tools if allowed_tools is not None else DEFAULT_AGENTIC_TOOLS)
        html_limit = page_limit(goal)
        rejected_pages: set[str] = set()
        approved = set(approved_hashes or ())

        steps: list[AgenticStepRecord] = []
        artifacts: list[dict[str, Any]] = []
        files_changed: list[str] = []
        first_entry: dict[str, Any] = {
            "role": "user",
            "content": goal,
            "availableTools": sorted(permitted),
        }
        if context_note and context_note.strip():
            first_entry["context"] = context_note.strip()
        transcript: list[dict[str, Any]] = [first_entry]
        last_error_sig: str | None = None
        consecutive_same_errors = 0
        seen_error_fps: dict[str, int] = {}
        failed_payload_fps: dict[str, str] = {}
        reserved_effects: set[str] = set()
        repair_rounds = 0

        async def _emit(evt_type: str, payload: dict[str, Any]) -> None:
            if on_event is not None:
                try:
                    await on_event(evt_type, {"runId": rid, **payload})
                except Exception:
                    logger.debug("Agentic callback %s failed", evt_type, exc_info=True)

        pending_vision_images: list[tuple[str, bytes]] = list(initial_images or [])[:8]
        started_emitted = False
        step_started_for = 0

        async def _ensure_started_events(cur_step: int, thought_txt: str = "") -> None:
            nonlocal started_emitted, step_started_for
            if not started_emitted:
                await _emit("agentic.started", {"goal": goal[:300], "maxSteps": self.max_steps})
                started_emitted = True
            if step_started_for != cur_step:
                await _emit("agent.step.started", {"step": cur_step, "maxSteps": self.max_steps})
                step_started_for = cur_step
                if thought_txt:
                    await _emit("thought.delta", {"step": cur_step, "text": thought_txt})
                    await _emit("thought.done", {"step": cur_step, "summary": thought_txt[:200]})

        _dispatch_agentic_hook("session_start", rid, goal=goal[:300], max_steps=self.max_steps)

        async def _call_planner(cur_step: int) -> str | dict[str, Any]:
            # A saved standalone page is ready for inspection. Use the existing
            # permission checks, event stream and step budget for both viewports.
            if (self.auto_check_html and "workspace_verify_html" in permitted and steps
                    and steps[-1].status == "completed"
                    and steps[-1].tool in {"workspace_write_file", "workspace_edit_file"}
                    and transcript[-1].get("role") == "tool_observation"):
                path = str(steps[-1].arguments.get("file_path") or "")
                if path.lower().endswith((".html", ".htm")):
                    return {"action": "call_tools", "calls": [
                        {"tool": "workspace_verify_html", "arguments": {
                            "file_path": path, "width": 1440, "height": 900, "mobile": mobile,
                        }} for mobile in (False, True)
                    ]}
            _dispatch_agentic_hook("pre_model_call", rid, step=cur_step, transcript_len=len(transcript))
            kwargs: dict[str, Any] = {}
            if pending_vision_images:
                try:
                    sig_p = inspect.signature(planner)
                    if "images" in sig_p.parameters or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_p.parameters.values()
                    ):
                        kwargs["images"] = list(pending_vision_images)
                except (ValueError, TypeError):
                    pass
            out_p = await planner(transcript, cur_step, **kwargs)
            _dispatch_agentic_hook("post_model_call", rid, step=cur_step)
            return out_p

        specialist_slots = asyncio.Semaphore(2)

        async def _run_subagent(args: dict[str, Any]) -> dict[str, Any]:
            if self.subagent_depth >= 1:
                return {"status": "error", "code": "SUBAGENT_DEPTH_EXCEEDED", "error": "Nested subagents beyond depth 1 are disallowed."}
            role = str(args.get("role") or "Specialist Researcher")[:80]
            task = str(args.get("task") or "").strip()
            if not task:
                return {"status": "error", "code": "INVALID_TASK", "error": "Subagent task must be non-empty."}
            isolated = bool(args.get("isolated_worktree"))
            allow_edits = bool(args.get("allow_edits")) and isolated
            base_tools = [
                "workspace_list_dir",
                "workspace_glob",
                "workspace_grep",
                "workspace_read_file",
                "workspace_git_status_diff",
                "video_inspect_frames",
                "workspace_verify_html",
                "workspace_verify_url",
            ]
            if allow_edits:
                base_tools.extend([
                    "workspace_write_file",
                    "workspace_edit_file",
                    "workspace_delete_file",
                    "workspace_run_command",
                ])
            sub_tools = {t for t in base_tools if t in permitted}
            specialist_id = f"specialist-{uuid.uuid4().hex[:12]}"
            _dispatch_agentic_hook("on_subagent_fork", rid, agent_role=role, isolated_worktree=isolated)

            wt_mgr = None
            wt_ctx = None
            sub_ws = self.workspace_root
            diff_text = ""
            if isolated and self.workspace_root:
                try:
                    from ..harness.git_worktrees import GitWorktreeManager

                    wt_mgr = GitWorktreeManager(workspace_root=self.workspace_root)
                    sub_id = f"{rid}_{uuid.uuid4().hex[:6]}"
                    wt_ctx = wt_mgr.create_worktree(sub_id, metadata={"role": role})
                    sub_ws = wt_ctx.worktree_path
                except Exception as wt_exc:
                    _dispatch_agentic_hook("on_subagent_join", rid, agent_role=role, error=wt_exc)
                    return {"status": "error", "code": "WORKTREE_FAILED", "error": safe_error_text(wt_exc, [])}

            try:
                await _emit("agent.specialist.started", {"specialistId": specialist_id, "role": role})

                async def report_specialist_progress(kind: str, payload: dict[str, Any]) -> None:
                    if kind not in {"agent.step.started", "tool.started", "tool.completed", "tool.failed"}:
                        return
                    await _emit("agent.specialist.progress", {
                        "specialistId": specialist_id,
                        "role": role,
                        "event": kind,
                        "step": payload.get("step"),
                        "label": payload.get("label") or payload.get("toolName"),
                    })

                sub_runner = AgenticLoopRunner(
                    max_steps=8 if allow_edits else 6,
                    wall_clock_seconds=90.0 if allow_edits else 75.0,
                    max_consecutive_failures=2,
                    per_tool_timeout_seconds=45.0,
                    workspace_root=sub_ws,
                    settings=self.settings,
                    host_header=self.host_header,
                    auto_approve_workspace_edits=allow_edits,
                    subagent_depth=self.subagent_depth + 1,
                )
                sub_res = await sub_runner.run(
                    goal=(
                        f"[Subagent Role: {role}"
                        + (" (Isolated Worktree)" if wt_ctx else "")
                        + f"]\n{task}\nReturn concise verified facts with file paths, line numbers, or test/verification results."
                    ),
                    planner=planner,
                    allowed_tools=sub_tools,
                    cancel_event=cancel_event,
                    run_id=specialist_id,
                    on_event=report_specialist_progress,
                )
                if wt_mgr is not None and wt_ctx is not None:
                    diff_text = wt_mgr.diff_worktree(wt_ctx.subagent_id)[:4000]
                _dispatch_agentic_hook("on_subagent_join", rid, agent_role=role, status=sub_res.status)
                await _emit("agent.specialist.finished", {
                    "specialistId": specialist_id,
                    "role": role,
                    "status": sub_res.status,
                    "stepsExecuted": sub_res.steps_executed,
                    "durationMs": sub_res.elapsed_ms,
                })
                payload_out: dict[str, Any] = {
                    "status": "success" if sub_res.status == "completed" else "error",
                    "role": role,
                    "subRunId": sub_res.run_id,
                    "stepsExecuted": sub_res.steps_executed,
                    "evidence": [
                        {"tool": step.tool, "file": step.arguments.get("file_path"), "step": step.step}
                        for step in sub_res.steps if step.action == "call_tool" and step.status == "completed"
                    ],
                    "filesChanged": sub_res.files_changed,
                    "verificationReceipts": sub_res.verification_receipts,
                    "summary": sub_res.summary,
                }
                if wt_ctx is not None:
                    payload_out["isolatedWorktree"] = True
                    payload_out["branchName"] = wt_ctx.branch_name
                    payload_out["diffPreview"] = diff_text
                return payload_out
            except asyncio.CancelledError:
                await _emit("agent.specialist.finished", {"specialistId": specialist_id, "role": role, "status": "cancelled"})
                raise
            except Exception:
                await _emit("agent.specialist.finished", {"specialistId": specialist_id, "role": role, "status": "failed"})
                raise
            finally:
                if wt_mgr is not None and wt_ctx is not None:
                    try:
                        wt_mgr.remove_worktree(wt_ctx.subagent_id, force=True, delete_branch=True)
                    except Exception:
                        pass

        async def _review_in_parallel(args: dict[str, Any]) -> dict[str, Any]:
            if "workspace_spawn_subagent" not in permitted or self.subagent_depth or args.get("auto_merge"):
                return {"status": "error", "error": "Review requires read-only delegation without auto-merge."}
            task = str(args.get("description") or args.get("title") or "").strip()
            if not task:
                return {"status": "error", "error": "Provide a workspace review objective."}
            brief = (f"{task[:3000]}\nFiles: {str(args.get('target_files') or [])[:800]}"
                     f"\nAcceptance criteria: {str(args.get('acceptance_criteria') or [])[:1000]}")
            async def review(role: str, focus: str):
                async with specialist_slots:
                    return await _run_subagent({"role": role, "task": (
                        f"{brief}\n{focus} Inspect files with a workspace tool before answering. "
                        "Review only. Return observed facts, unknowns and recommended changes."
                    )})
            results = await asyncio.gather(
                review("Implementation reviewer", "Trace the implementation and its dependencies."),
                review("Test reviewer", "Find tests, coverage gaps and unmet acceptance criteria."),
                return_exceptions=True,
            )
            reports = [r if isinstance(r, dict) else {"status": "error", "error": "Review interrupted"}
                       for r in results]
            ok = all(r.get("status") == "success" and r.get("evidence") for r in reports)
            return {"status": "success" if ok else "error", "reviews": reports,
                    "scope": "Read-only review. No changes applied or merged.",
                    **({} if ok else {"error": "Both reviewers must return successful tool evidence."})}

        async def _exec_tool_item(tdef: ToolDefinition, args: dict[str, Any]) -> tuple[dict[str, Any], float]:
            step_t0 = time.perf_counter()
            is_mut = tdef.name in ("workspace_write_file", "workspace_edit_file", "workspace_delete_file", "workspace_move_file", "hina_self_upgrade")
            _dispatch_agentic_hook(
                "pre_tool_execute",
                rid,
                tool_name=tdef.name,
                target_path=str(args.get("file_path") or args.get("dest_path") or ""),
            )
            if is_mut:
                _dispatch_agentic_hook(
                    "pre_file_mutation",
                    rid,
                    tool_name=tdef.name,
                    target_path=str(args.get("file_path") or args.get("dest_path") or ""),
                )
            try:
                if tdef.name == "swarm_orchestrate":
                    raw_obs = await asyncio.wait_for(_review_in_parallel(args), timeout=90)
                elif tdef.name == "workspace_spawn_subagent":
                    async with specialist_slots:
                        raw_obs = await asyncio.wait_for(_run_subagent(args), timeout=90)
                else:
                    raw_obs = await self._invoke_tool(tdef, args)
            except Exception as exec_exc:
                err_msg = safe_error_text(exec_exc, [])
                if not err_msg:
                    err_msg = (
                        f"Tool '{tdef.name}' timed out or aborted after {int(self.per_tool_timeout_seconds)}s "
                        "(reduce duration_seconds, resolution/fps, or heavy CSS/SVG filters)."
                    )
                raw_obs = {"status": "error", "code": "TOOL_EXEC_FAILED", "error": err_msg}
                _dispatch_agentic_hook("on_tool_error", rid, tool_name=tdef.name, error=exec_exc)
            else:
                if raw_obs.get("status") == "error":
                    _dispatch_agentic_hook(
                        "on_tool_error",
                        rid,
                        tool_name=tdef.name,
                        error=RuntimeError(str(raw_obs.get("error") or "TOOL_ERROR")),
                    )
                else:
                    _dispatch_agentic_hook("post_tool_execute", rid, tool_name=tdef.name, result=raw_obs)
                    if is_mut:
                        _dispatch_agentic_hook(
                            "post_file_mutation",
                            rid,
                            tool_name=tdef.name,
                            target_path=str(raw_obs.get("filePath") or args.get("file_path") or ""),
                        )
            return raw_obs, round((time.perf_counter() - step_t0) * 1000, 2)

        async def _stop_if_needed() -> AgenticRunResult | None:
            if cancel_event is not None and cancel_event.is_set():
                await _emit("agent.run.cancelled", {"summary": "Task cancelled before next step."})
                return AgenticRunResult(
                    run_id=rid,
                    status="cancelled",
                    summary="Task cancelled before next step.",
                    steps_executed=len(steps),
                    steps=steps,
                    artifacts=artifacts,
                    files_changed=files_changed,
                    elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                )
            if time.perf_counter() >= deadline:
                return AgenticRunResult(
                    run_id=rid,
                    status="budget_exhausted",
                    summary="Stopped: wall-clock budget reached.",
                    steps_executed=len(steps),
                    steps=steps,
                    artifacts=artifacts,
                    files_changed=files_changed,
                    elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                    blocker="WALL_CLOCK_BUDGET_EXHAUSTED",
                )

            return None

        for step_num in range(1, self.max_steps + 1):
            if stopped := await _stop_if_needed():
                return stopped
            if steer_queue is not None:
                steered_msgs: list[str] = []
                while not steer_queue.empty():
                    try:
                        s_msg = str(steer_queue.get_nowait() or "").strip()
                        if s_msg:
                            steered_msgs.append(s_msg)
                    except asyncio.QueueEmpty:
                        break
                for s_msg in steered_msgs:
                    transcript.append({
                        "role": "user",
                        "content": (
                            "[LIVE USER DIRECTION WHILE BUILDING — incorporate these preferences into your current/next build]: "
                            + s_msg
                        ),
                    })
                    await _emit("agent.steered", {"message": s_msg, "step": step_num})
            if steer_images_queue is not None:
                while not steer_images_queue.empty():
                    try:
                        img_batch = steer_images_queue.get_nowait() or []
                        for mime_t, raw_b in img_batch:
                            if raw_b:
                                pending_vision_images.append((mime_t, raw_b))
                    except asyncio.QueueEmpty:
                        break
                if len(pending_vision_images) > 8:
                    pending_vision_images = pending_vision_images[-8:]

            if step_num > 1:
                await _ensure_started_events(step_num)
            try:
                if stopped := await _stop_if_needed():
                    return stopped
                planning = asyncio.create_task(_call_planner(step_num))
                waiting = asyncio.create_task(cancel_event.wait()) if cancel_event is not None else None
                tasks = [planning, waiting] if waiting else [planning]
                try:
                    await asyncio.wait(tasks, timeout=max(0, deadline - time.perf_counter()),
                                       return_when=asyncio.FIRST_COMPLETED)
                    if stopped := await _stop_if_needed():
                        return stopped
                    raw_decision = planning.result()
                finally:
                    for task in tasks:
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                if stopped := await _stop_if_needed():
                    return stopped
                pending_vision_images.clear()
                last_raw_output = str(raw_decision) if raw_decision is not None else ""
                decision = _extract_decision_json(raw_decision)
            except Exception as exc:
                pending_vision_images.clear()
                err_msg = safe_error_text(exc, []) or (
                    "The model timed out before returning the next action."
                    if isinstance(exc, TimeoutError) else "No detail was provided for this planning error."
                )
                return AgenticRunResult(
                    run_id=rid,
                    status="failed",
                    summary=f"Planner failed at step {step_num}: {err_msg}",
                    steps_executed=len(steps),
                    steps=steps,
                    artifacts=artifacts,
                    files_changed=files_changed,
                    elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                    blocker=err_msg,
                    error_code=getattr(exc, "code", None),
                    error_message=getattr(exc, "message", None) or err_msg,
                    error_status_code=getattr(exc, "status_code", None),
                    error_retryable=getattr(exc, "retryable", None),
                    error_user_action_required=getattr(exc, "user_action_required", None),
                )

            action = str(decision.get("action") or "").strip().lower()
            raw_thought = str(
                decision.get("thought")
                or decision.get("reasoning")
                or (
                    decision.get("rationale")
                    if decision.get("rationale") not in (None, "", "XML tool invocation")
                    else ""
                )
            ).strip()
            if started_emitted and raw_thought and action != "_parse_error":
                await _emit("thought.delta", {"step": step_num, "text": raw_thought})
                await _emit("thought.done", {"step": step_num, "summary": raw_thought[:200]})
            if action == "_parse_error":
                await _ensure_started_events(step_num)
                err_txt = str(decision.get("error") or "Invalid tool call format.")
                steps.append(AgenticStepRecord(
                    step=step_num, action="format_retry", status="failed", error=err_txt,
                    observation={"status": "error", "code": "TOOL_FORMAT_ERROR", "error": err_txt},
                ))
                err_obs = {"status": "error", "code": "TOOL_FORMAT_ERROR", "error": err_txt}
                transcript.append({
                    "role": "tool_observation",
                    "trusted": False,
                    "observation": err_obs,
                    "result": err_obs,
                })
                sig = "FORMAT_ERROR"
                consecutive_same_errors = consecutive_same_errors + 1 if sig == last_error_sig else 1
                last_error_sig = sig
                if consecutive_same_errors >= self.max_consecutive_failures:
                    return AgenticRunResult(
                        run_id=rid, status="blocked",
                        summary=f"Blocked after repeated malformed tool responses: {err_txt}",
                        steps_executed=len(steps), steps=steps, artifacts=artifacts,
                        files_changed=files_changed,
                        elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                        blocker=err_txt,
                    )
                continue

            if action in ("final", "done", "answer") or (
                not decision.get("tool") and not decision.get("calls") and "summary" in decision
            ):
                summary = str(decision.get("summary") or "").strip()
                executed_tool_steps = [
                    s for s in steps if s.action == "call_tool" and s.status == "completed"
                ]
                has_exec_tools = any(
                    t in permitted
                    for t in (
                        "render_code_animation",
                        "workspace_write_file",
                        "workspace_edit_file",
                        "workspace_read_file",
                        "workspace_run_command",
                    )
                )
                is_question_or_explain = bool(
                    goal.strip().endswith("?")
                    or re.match(
                        r"(?i)^\s*(?:(?:hey+|hi+|hello|yo|sup|ok|okay|hinaa?)[,!.\s]*)+$",
                        goal.strip(),
                    )
                    or re.match(
                        r"(?i)^\s*(?:(?:hey+|hi+|hello|hinaa?)[,\s]+)*(?:explain|how\s+(?:do|to|does|can|would)|what\s+(?:is|are|did|was|were|kind|types)|why\b|when\b|where\b|who\b|describe|compare|teach|summarize|are\s+you\s+able|can\s+you\s+(?:explain|tell|describe|show\s+me\s+how|create|build|make))\b",
                        goal.strip(),
                    )
                )
                deferral_match = bool(
                    re.search(
                        r"(?i)(?:^|\b)(?:let\s+me\s+(?:first|stop\s+talking|pull|check|plan|write|build|create|render|inspect)\b|let'?s\s+(?:first|check|plan|write|build|create)\b|i\s+(?:will|need\s+to|should)\s+(?:first|write|create|check|render)\b|no\s+tool\s+runner\s+(?:is\s+)?(?:active|attached))",
                        summary,
                    )
                )
                looks_like_planning_or_truncated_code = (
                    not executed_tool_steps
                    and has_exec_tools
                    and (
                        not summary
                        or summary.count("```") % 2 == 1
                        or (deferral_match and not is_question_or_explain)
                    )
                )
                if looks_like_planning_or_truncated_code and step_num < self.max_steps:
                    await _ensure_started_events(step_num, raw_thought)
                    err_txt = (
                        "You deferred action or returned incomplete output instead of executing or answering completely. "
                        "Either call the needed tool(s) now or return the complete direct answer."
                    )
                    retry_obs = {"status": "error", "code": "TOOL_REQUIRED", "error": err_txt}
                    steps.append(AgenticStepRecord(
                        step=step_num, action="format_retry", status="failed", error=err_txt, observation=retry_obs,
                    ))
                    transcript.append({"role": "tool_observation", "trusted": False, "observation": retry_obs, "result": retry_obs})
                    continue
                if not executed_tool_steps and has_exec_tools and not is_question_or_explain and (not summary or deferral_match):
                    err_txt = "Planner deferred action instead of completing or calling a tool."
                    return AgenticRunResult(
                        run_id=rid,
                        status="failed",
                        summary=summary or err_txt,
                        steps_executed=0,
                        steps=steps,
                        artifacts=artifacts,
                        files_changed=files_changed,
                        elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                        blocker="NO_TOOL_EXECUTED",
                        last_raw_output=locals().get("last_raw_output"),
                    )
                unrepaired_verification_defect = False
                last_verify_idx = -1
                last_edit_idx = -1
                if executed_tool_steps and repair_rounds < 3:
                    last_verify_failed = False
                    for idx_s, s_rec in enumerate(executed_tool_steps):
                        if s_rec.tool in ("workspace_write_file", "workspace_edit_file"):
                            last_edit_idx = idx_s
                        elif s_rec.tool in ("workspace_verify_html", "workspace_verify_url", "render_code_animation", "editkit_render"):
                            last_verify_idx = idx_s
                            s_obs = s_rec.observation or {}
                            last_verify_failed = bool(
                                s_obs.get("status") in ("error", "failed")
                                or s_obs.get("hasVisualRender") is False
                                or s_obs.get("horizontalOverflow") is True
                                or (s_obs.get("brokenImageCount") or 0) > 0
                                or (s_obs.get("oversizedIcons") or 0) > 0
                                or s_obs.get("brokenTailwind") is True
                                or (s_obs.get("pageErrors") or [])
                            )
                    critique_without_repair = bool(
                        re.search(
                            r"(?i)(?:the\s+next\s+correction\s+should\s+be|did\s+not\s+pass\s+visual\s+review|issues?\s+i\s+noticed|render\s+is\s+(?:technically\s+)?(?:blank|black)|uniform\s+near[- ]black\s+frame|hero\s+section\s+becomes\s+very\s+tall|card\s+overlaps\s+the\s+visual)",
                            summary,
                        )
                    )
                    if (last_verify_failed and last_verify_idx > last_edit_idx) or (
                        critique_without_repair and last_verify_idx >= last_edit_idx
                    ):
                        unrepaired_verification_defect = True

                wants_local_host = bool(
                    re.search(r"(?i)\b(host\s+(?:it\s+)?locally|serve\s+(?:it\s+)?locally|start\s+(?:a\s+)?local\s+server|run\s+on\s+localhost)\b", goal or "")
                )
                has_local_server = any(
                    s_rec.tool == "workspace_start_process" and s_rec.status == "completed"
                    for s_rec in executed_tool_steps
                )
                missing_local_hosting = bool(
                    wants_local_host and executed_tool_steps and not has_local_server and repair_rounds < 3
                )
                missing_pages = pending_page_checks(steps) if permitted.intersection(
                    {"workspace_verify_html", "workspace_verify_url"}
                ) else []
                missing_mobile_verify = bool(missing_pages and repair_rounds < 3)

                if (unrepaired_verification_defect or missing_local_hosting or missing_mobile_verify) and step_num < self.max_steps:
                    repair_rounds += 1
                    await _ensure_started_events(step_num, raw_thought)
                    await _emit(
                        "repair.round",
                        {
                            "round": repair_rounds,
                            "maxRounds": 3,
                            "action": (
                                "local_hosting_check"
                                if (missing_local_hosting and not unrepaired_verification_defect)
                                else ("mobile_viewport_verify" if (missing_mobile_verify and not unrepaired_verification_defect) else "repair_defects")
                            ),
                        },
                    )
                    if missing_local_hosting and not unrepaired_verification_defect:
                        rep_msg = (
                            f"Local hosting check {repair_rounds}/3 REQUIRED: The user asked to host it locally, and no "
                            "`workspace_start_process` server was started yet. Start a local HTTP server now with "
                            "`workspace_start_process` (e.g. `command='python'`, `args=['-m', 'http.server', '8124', '--bind', '127.0.0.1']`, `ready_port=8124`), "
                            "verify it with `workspace_verify_url`, and include the live `http://127.0.0.1:<port>/` URL before returning `final`."
                        )
                    elif missing_mobile_verify and not unrepaired_verification_defect:
                        rep_msg = (
                            f"Page checks {repair_rounds}/3 required for {', '.join(missing_pages)}. "
                            "Run workspace_verify_html or workspace_verify_url for each missing viewport. "
                            "Use width=1440, height=900 for desktop and mobile=True for phone. "
                            "Fix errors and recheck both sizes after edits."
                        )
                    else:
                        rep_msg = (
                            f"Repair round {repair_rounds}/3 REQUIRED: Your verification or inspection reported defects "
                            "(or your summary listed unfixed issues like blank render, overflow, broken Tailwind/oversized SVG, tall mobile hero, or overlapping cards) "
                            "without a subsequent edit + re-verify. Fix the defects now with `workspace_edit_file` or `workspace_write_file` "
                            "and re-run verification before returning your final reply."
                        )
                    rep_obs = {"status": "error", "code": "REPAIR_REQUIRED", "error": rep_msg, "round": repair_rounds}
                    steps.append(AgenticStepRecord(
                        step=step_num, action="repair_gate", status="failed", error=rep_msg, observation=rep_obs,
                    ))
                    transcript.append({"role": "tool_observation", "trusted": False, "observation": rep_obs, "result": rep_obs})
                    continue

                self._verify_artifacts_on_disk(artifacts)
                ver_receipts, ver_errors = await self._verify_outputs_before_final(
                    files_changed, artifacts, rid
                )
                if html_limit is not None:
                    from ..tools.workspace_coding_tools import _resolve_workspace_root
                    limits = check_saved_pages(str(_resolve_workspace_root(self.workspace_root)), files_changed, html_limit)
                    ver_receipts.extend(limits)
                    ver_errors.extend(check["error"] for check in limits if not check["passed"])
                    for path in sorted(rejected_pages):
                        ver_errors.append(f"{path} exceeded the {html_limit} character limit and was not saved.")
                if missing_pages:
                    ver_errors.append("Missing passing page checks for " + ", ".join(missing_pages))
                    ver_receipts.extend({"check": "page", "target": target, "passed": False,
                                         "error": "Missing passing viewport check"} for target in missing_pages)
                if ver_receipts:
                    await _emit(
                        "inspect.result",
                        {
                            "checks": [
                                {
                                    "name": f"{r.get('check', 'verify')}:{r.get('target', '')}".rstrip(":"),
                                    "ok": bool(r.get("passed")),
                                    "value": str(r.get("error") or ("passed" if r.get("passed") else "failed")),
                                    "expected": "passed",
                                }
                                for r in ver_receipts
                            ]
                        },
                    )
                if ver_errors:
                    ver_err_msg = "Objective verification failed before completion: " + "; ".join(ver_errors[:4])
                    ver_obs = {
                        "status": "error",
                        "code": "VERIFICATION_FAILED",
                        "error": ver_err_msg,
                        "errors": ver_errors,
                        "receipts": ver_receipts,
                    }
                    steps.append(AgenticStepRecord(
                        step=step_num,
                        action="verification_gate",
                        status="failed",
                        error=ver_err_msg,
                        observation=ver_obs,
                    ))
                    transcript.append({"role": "tool_observation", "trusted": False, "observation": ver_obs, "result": ver_obs})
                    if step_num < self.max_steps and not missing_pages:
                        continue
                    _dispatch_agentic_hook("session_close", rid, status="failed", steps=len(steps))
                    return AgenticRunResult(
                        run_id=rid,
                        status="failed",
                        summary=ver_err_msg,
                        steps_executed=len(steps),
                        steps=steps,
                        artifacts=artifacts,
                        files_changed=files_changed,
                        verification_receipts=ver_receipts,
                        elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                        blocker="VERIFICATION_FAILED",
                        last_raw_output=locals().get("last_raw_output"),
                    )

                _dispatch_agentic_hook("session_close", rid, status="completed", steps=len(steps))
                if started_emitted:
                    await _emit("agentic.completed", {"steps": len(steps), "artifacts": len(artifacts), "verifications": len(ver_receipts)})
                return AgenticRunResult(
                    run_id=rid,
                    status="completed",
                    summary=summary,
                    steps_executed=len(steps),
                    steps=steps,
                    artifacts=artifacts,
                    files_changed=files_changed,
                    verification_receipts=ver_receipts,
                    elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                    last_raw_output=locals().get("last_raw_output"),
                )

            await _ensure_started_events(step_num, raw_thought)
            if action == "call_tools" and isinstance(decision.get("calls"), list):
                raw_calls = [c for c in decision["calls"][:6] if isinstance(c, dict)]
            else:
                raw_calls = [{
                    "tool": decision.get("tool"),
                    "arguments": decision.get("arguments"),
                    "rationale": decision.get("rationale"),
                }]

            validated_calls: list[tuple[str, dict[str, Any], str, ToolDefinition]] = []
            for call_item in raw_calls:
                tool_name = str(call_item.get("tool") or "").strip()
                args = call_item.get("arguments")
                if not isinstance(args, dict):
                    args = {}
                rationale = str(call_item.get("rationale") or decision.get("rationale") or "")
                tdef = registry.get(tool_name)
                if tdef is None and "_" in tool_name:
                    tdef = registry.get(tool_name.replace("_", ".", 1)) or registry.get(tool_name.replace("_", "."))
                if tdef is None:
                    obs = {"status": "error", "code": "UNKNOWN_TOOL", "error": f"Unknown tool '{tool_name}'."}
                    steps.append(AgenticStepRecord(
                        step=step_num, action="call_tool", tool=tool_name,
                        arguments=_sanitize_value(args), status="failed",
                        observation=obs, error=obs["error"], rationale=rationale,
                    ))
                    transcript.append({
                        "role": "tool_observation",
                        "trusted": False,
                        "step": step_num,
                        "call_id": f"call_{step_num}_err",
                        "tool": tool_name,
                        "arguments": _sanitize_value(args),
                        "observation": obs,
                        "result": obs,
                    })
                    sig = f"UNKNOWN:{tool_name}"
                    consecutive_same_errors = consecutive_same_errors + 1 if sig == last_error_sig else 1
                    last_error_sig = sig
                    if consecutive_same_errors >= self.max_consecutive_failures:
                        return AgenticRunResult(
                            run_id=rid, status="blocked",
                            summary=f"Blocked after repeated unknown tool '{tool_name}'.",
                            steps_executed=len(steps), steps=steps, artifacts=artifacts,
                            files_changed=files_changed,
                            elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                            blocker=obs["error"],
                        )
                    continue

                ok, pending, deny_reason = self._is_tool_permitted(tdef, args, permitted, approved)
                if not ok:
                    if pending is not None:
                        meta = describe_tool_call(tool_name, args)
                        await _emit("confirmation.required", {**pending.model_dump(), **meta})
                        steps.append(AgenticStepRecord(
                            step=step_num, action="approval_gate", tool=tool_name,
                            arguments=pending.arguments_preview, status="awaiting_approval",
                            error=pending.reason, rationale=rationale,
                        ))
                        return AgenticRunResult(
                            run_id=rid,
                            status="awaiting_approval",
                            summary=pending.reason,
                            steps_executed=len(steps),
                            steps=steps,
                            artifacts=artifacts,
                            files_changed=files_changed,
                            pending_approval=pending,
                            elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                            blocker=pending.reason,
                        )
                    obs = {"status": "error", "code": "TOOL_NOT_PERMITTED", "error": deny_reason or "Tool denied by policy."}
                    steps.append(AgenticStepRecord(
                        step=step_num, action="call_tool", tool=tool_name,
                        arguments=_sanitize_value(args), status="failed",
                        observation=obs, error=obs["error"], rationale=rationale,
                    ))
                    transcript.append({
                        "role": "tool_observation",
                        "trusted": False,
                        "step": step_num,
                        "call_id": f"call_{step_num}_err",
                        "tool": tool_name,
                        "arguments": _sanitize_value(args),
                        "observation": obs,
                        "result": obs,
                    })
                    continue

                args = apply_guards(tool_name, args)
                payload_sig = f"{tool_name}:{_hash_args(tool_name, args)}"
                if payload_sig in failed_payload_fps:
                    prev_fp = failed_payload_fps[payload_sig]
                    seen_error_fps[prev_fp] = seen_error_fps.get(prev_fp, 1) + 1
                    consecutive_same_errors = consecutive_same_errors + 1 if prev_fp == last_error_sig else 1
                    last_error_sig = prev_fp
                    dup_err = (
                        f"Identical payload for '{tool_name}' already failed "
                        f"(fingerprint={prev_fp}, repeat={seen_error_fps[prev_fp]}); mutate failing fields before retrying."
                    )
                    dup_obs = {
                        "status": "error",
                        "code": "IDENTICAL_RETRY_BLOCKED",
                        "error": dup_err,
                        "errorFingerprint": prev_fp,
                    }
                    steps.append(AgenticStepRecord(
                        step=step_num, action="call_tool", tool=tool_name,
                        arguments=_sanitize_value(args), status="failed",
                        observation=dup_obs, error=dup_err, rationale=rationale,
                    ))
                    transcript.append({
                        "role": "tool_observation",
                        "trusted": False,
                        "step": step_num,
                        "call_id": str(call_item.get("call_id") or f"call_{step_num}_dup"),
                        "tool": tool_name,
                        "arguments": _sanitize_value(args),
                        "observation": dup_obs,
                        "result": dup_obs,
                    })
                    if seen_error_fps[prev_fp] >= 3 or consecutive_same_errors >= self.max_consecutive_failures:
                        await _emit("agent.step.completed", {"step": step_num, "maxSteps": self.max_steps})
                        return AgenticRunResult(
                            run_id=rid,
                            status="blocked",
                            summary=f"Stopped after repeated identical failure on {tool_name}: {dup_err}",
                            steps_executed=len(steps),
                            steps=steps,
                            artifacts=artifacts,
                            files_changed=files_changed,
                            elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                            blocker=dup_err,
                        )
                    continue

                validated_calls.append((tool_name, args, rationale, tdef))

            if not validated_calls:
                continue

            can_parallel = len(validated_calls) > 1 and all(
                td.is_read_only and td.is_concurrency_safe for _, _, _, td in validated_calls
            )
            parallel_group = f"batch-{step_num}" if can_parallel else None

            _RENDER_PROGRESS_TOOLS = frozenset({
                "render_code_animation",
                "animate_keyframe_motion",
                "create_motion_video",
                "editkit_render",
                "pdf_generate",
                "document_generate",
                "workspace_verify_html",
                "workspace_verify_url",
            })
            async def execute_reported_call(index, call):
                tool_name, args, _, definition = call
                meta = describe_tool_call(tool_name, args)
                started_payload: dict[str, Any] = {
                    "step": step_num,
                    "callId": f"{step_num}-{index}",
                    "toolName": tool_name,
                    "arguments": _sanitize_value(args),
                    "label": meta["label"],
                    "target": meta["target"],
                    "lane": meta["lane"],
                }
                if parallel_group:
                    started_payload["parallelGroup"] = parallel_group
                await _emit("tool.started", started_payload)
                if (cancel_event is not None and cancel_event.is_set()) or time.perf_counter() >= deadline:
                    return {"status": "error", "code": "NOT_DISPATCHED", "error": "Stopped before dispatch."}, 0.0
                if html_limit is not None and definition.name == "workspace_write_file":
                    path = str(args.get("file_path", "")).removeprefix("./")
                    content = args.get("content")
                    if path.lower().endswith((".html", ".htm")) and isinstance(content, str) and len(content) > html_limit:
                        rejected_pages.add(path)
                        return {
                            "status": "error", "code": "HTML_TOO_LONG",
                            "characters": len(content), "limit": html_limit,
                            "error": f"Not saved. {len(content)} characters, maximum {html_limit}. "
                                     f"Cut at least {len(content) - html_limit}. Keep the requested behavior.",
                        }, 0.0
                # An interrupted mutation can have succeeded even when its result was lost.
                # Never replay the same payload on a resumed approval or planner retry.
                if definition.name in {
                    "workspace_write_file", "workspace_edit_file", "workspace_move_file",
                    "workspace_delete_file", "mlai_run_routine", "hina_self_upgrade",
                } or definition.is_destructive:
                    signature = _hash_args(definition.name, args)
                    try:
                        fresh = signature not in reserved_effects and (
                            self.reserve_effect is None or self.reserve_effect(signature)
                        )
                    except OSError:
                        return {"status": "error", "code": "CHECKPOINT_FAILED",
                                "error": "Cannot save the action checkpoint. Nothing was dispatched."}, 0.0
                    if not fresh:
                        return {"status": "error", "code": "REPLAY_BLOCKED",
                                "error": "Already attempted in this run. Inspect the outcome before continuing."}, 0.0
                    reserved_effects.add(signature)
                return await _exec_tool_item(definition, args)

            if can_parallel:
                batch_results = await asyncio.gather(
                    *(execute_reported_call(index, call) for index, call in enumerate(validated_calls))
                )
            else:
                batch_results = []
                for index, call in enumerate(validated_calls):
                    if (cancel_event is not None and cancel_event.is_set()) or time.perf_counter() >= deadline:
                        break
                    batch_results.append(await execute_reported_call(index, call))
                    if batch_results[-1][0].get("status") == "error":
                        break

            for idx_c, ((tool_name, args, rationale, _tdef), (raw_obs, step_ms)) in enumerate(zip(validated_calls, batch_results)):
                vis = _extract_vision_bytes(raw_obs) if isinstance(raw_obs, dict) else None
                if vis is not None:
                    pending_vision_images.append(vis)
                safe_obs = _sanitize_value(raw_obs)
                is_err = safe_obs.get("status") == "error"
                steps.append(AgenticStepRecord(
                    step=step_num,
                    action="call_tool",
                    tool=tool_name,
                    arguments=_sanitize_value(args),
                    status="failed" if is_err else "completed",
                    duration_ms=step_ms,
                    parallel_group=parallel_group,
                    observation=safe_obs,
                    error=str(safe_obs.get("error")) if is_err else None,
                    rationale=rationale,
                ))
                if not is_err:
                    if tool_name in ("workspace_write_file", "workspace_edit_file"):
                        rejected_pages.discard(str(args.get("file_path", "")).removeprefix("./"))
                    prev_art_len = len(artifacts)
                    self._collect_artifacts(tool_name, args, safe_obs, artifacts, files_changed)
                    last_error_sig = None
                    consecutive_same_errors = 0
                    if tool_name in {
                        "workspace_write_file",
                        "workspace_edit_file",
                        "workspace_delete_file",
                        "workspace_move_file",
                        "workspace_run_command",
                    }:
                        # Mutating files invalidates prior verify/inspect failure caches so the repair loop can re-verify.
                        failed_payload_fps.clear()
                        seen_error_fps.clear()
                    meta = describe_tool_call(tool_name, args)
                    latest_art = artifacts[-1] if len(artifacts) > prev_art_len else None
                    await _emit(
                        "tool.completed",
                        {
                            "step": step_num,
                            "toolName": tool_name,
                            "callId": f"{step_num}-{idx_c}",
                            **({"parallelGroup": parallel_group} if parallel_group else {}),
                            "durationMs": step_ms,
                            "status": "success",
                            "label": meta["label"],
                            "target": meta["target"],
                            "lane": meta["lane"],
                            **({"previewUrl": latest_art["previewUrl"]} if isinstance(latest_art, dict) and latest_art.get("previewUrl") else {}),
                        },
                    )
                    if tool_name in _RENDER_PROGRESS_TOOLS:
                        render_thumb = (
                            safe_obs.get("thumbnail_url")
                            or safe_obs.get("storyboard_url")
                            or safe_obs.get("screenshotDataUrl")
                            or (latest_art.get("previewUrl") if isinstance(latest_art, dict) else None)
                        )
                        render_evt: dict[str, Any] = {
                            "shot": meta["label"],
                            "pct": 1.0,
                            "toolName": tool_name,
                            "step": step_num,
                        }
                        if isinstance(render_thumb, str) and render_thumb.strip():
                            render_evt["thumb"] = render_thumb.strip()
                        await _emit("render.progress", render_evt)
                    if latest_art is not None:
                        await _emit("artifact.ready", {"step": step_num, "artifact": latest_art})
                else:
                    meta = describe_tool_call(tool_name, args)
                    await _emit(
                        "tool.failed",
                        {
                            "step": step_num,
                            "toolName": tool_name,
                            "callId": f"{step_num}-{idx_c}",
                            **({"parallelGroup": parallel_group} if parallel_group else {}),
                            "error": safe_obs.get("error"),
                            "label": meta["label"],
                            "target": meta["target"],
                            "lane": meta["lane"],
                        },
                    )
                    err_errs = safe_obs.get("errors")
                    if isinstance(err_errs, list) and err_errs:
                        err_sig = fingerprint(err_errs)
                    elif safe_obs.get("errorFingerprint"):
                        err_sig = str(safe_obs["errorFingerprint"])
                    else:
                        err_sig = fingerprint([{"type": str(safe_obs.get("code") or "error"), "msg": str(safe_obs.get("error") or ""), "loc": [tool_name, str(bool(args.get("mobile")))] if tool_name in {"workspace_verify_html", "workspace_verify_url"} else [tool_name]}])
                    payload_sig = f"{tool_name}:{_hash_args(tool_name, args)}"
                    if tool_name not in {"workspace_verify_html", "workspace_verify_url"}:
                        failed_payload_fps[payload_sig] = err_sig
                    seen_error_fps[err_sig] = seen_error_fps.get(err_sig, 0) + 1
                    consecutive_same_errors = consecutive_same_errors + 1 if err_sig == last_error_sig else 1
                    last_error_sig = err_sig
                    fail_limit = max(3, self.max_consecutive_failures + 1) if tool_name in {"workspace_verify_html", "workspace_verify_url"} else self.max_consecutive_failures
                    if seen_error_fps[err_sig] >= fail_limit or consecutive_same_errors >= fail_limit:
                        await _emit("agent.step.completed", {"step": step_num, "maxSteps": self.max_steps})
                        return AgenticRunResult(
                            run_id=rid,
                            status="blocked",
                            summary=f"Stopped after repeated identical failure on {tool_name}: {safe_obs.get('error')}",
                            steps_executed=len(steps),
                            steps=steps,
                            artifacts=artifacts,
                            files_changed=files_changed,
                            elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
                            blocker=str(safe_obs.get("error")),
                        )

                # Treat repository/tool output explicitly as untrusted data for next planner step
                transcript.append({
                    "role": "tool_observation",
                    "trusted": False,
                    "step": step_num,
                    "call_id": f"call_{step_num}_{idx_c}",
                    "tool": tool_name,
                    "arguments": _sanitize_value(args),
                    "observation": safe_obs,
                })
            await _emit("agent.step.completed", {"step": step_num, "maxSteps": self.max_steps})
            if stopped := await _stop_if_needed():
                return stopped

        return AgenticRunResult(
            run_id=rid,
            status="budget_exhausted",
            summary=f"Reached maximum step budget ({self.max_steps} steps).",
            steps_executed=len(steps),
            steps=steps,
            artifacts=artifacts,
            files_changed=files_changed,
            elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
            blocker="MAX_STEPS_REACHED",
        )
