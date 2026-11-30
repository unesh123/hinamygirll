"""Server-side effect policy for tool execution.

Two facts make this file necessary. First, the API runs on Unesh's laptop, so a
tool that touches the local machine is executing on that laptop, not in a
container. Second, the only public entry point is a Cloudflare tunnel that
connects to 127.0.0.1, so every remote caller arrives over the same loopback
connection as a local one and no client IP, cookie or token tells them apart.
The one signal that survives is the Host header: cloudflared forwards the
public hostname it was asked to serve, while a call made on the machine itself
names 127.0.0.1.

Previously `requires_confirmation` was the boundary, and /api/v1/tools/execute
satisfied it with `body.confirmed and body.approvalSource == "user"` — two
fields the caller writes. So `POST {"toolName":"clipboard_get","confirmed":true,
"approvalSource":"user"}` from anywhere on the internet read the clipboard, and
`app_launch`, which asked for no confirmation at all, started a process.

Effect classes live here rather than in `ToolDefinition.risk_level` because the
registry's own labels were not usable: `app_launch`, `clipboard_get`,
`send_email` and `github_write_file` were all "medium", and the single "high"
entry was `video_generate`.
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..errors import HinaaError

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..config import Settings

LOCAL_EFFECT_TOOLS: frozenset[str] = frozenset(
    {
        "file_read",
        "file_write",
        "edit_file",
        "write_file",
        "delete_file",
        "delete_project",
        "delete_content_post",
        "clipboard_get",
        "clipboard_set",
        "screenshot",
        "app_launch",
        "browser_navigate",
        "browser_click",
        "browser_type",
        "browser_press_key",
        "browser_extract",
        "browser_execute_task",
        "browser_navigation_request",
        "youtube_playback_request",
        "computer_operator",
        "desktop_action",
        "terminal_hands",
        "terminal_execute",
        "shell_execute",
        "bash",
        "powershell",
        "system_info",
        "build_with_ide",
        "coding_agent",
        "codex_review",
        "workspace_write_file",
        "workspace_edit_file",
        "workspace_delete_file",
        "workspace_run_command",
        "workspace_async_command",
        "workspace_bootstrap_repo",
        "workspace_continuity_state",
        "workspace_start_process",
        "workspace_stop_process",
        "workspace_write",
        "workspace_patch",
        "process_start",
        "process_stop",
        "build_project",
        "test_project",
        "preview_start",
        "preview_stop",
        "subagent_fork",
        "swarm_orchestrate",
        "hina_self_upgrade",
        "clean_room_loop",
        "pty_session_run",
        "pty_session_interact",
        "vision_canvas_inspect",
        "vision_canvas_interact",
        "vision_pty_cross_interact",
        "mobile_run_task",
        "mobile_diagnose",
        "mobile_get_device_state",
        "git_checkout",
        "git_branch",
        "git_commit",
        "ui_control",
        "shell_run",
        "server_start",
        "ffmpeg_export",
        "trendclip_batch_slice",
        "maps_scraper_export",
        "agent_spawn",
        "pc.screenshot",
        "pc.active_window",
        "pc.click",
        "pc.type",
        "pc.hotkey",
        "pc.open_app",
        "ultra_file_write",
        "file_list",
        "record_frames",
        "video_create",
        "browser_screenshot",
        "ultra_memory_save",
        "ultra_memory_get",
        "whatsapp_send",
        "whatsapp_status",
    }
)

# Acts off-machine but cannot be unsaid: mail sent and branches opened are gone.
IRREVERSIBLE_EXTERNAL_TOOLS: frozenset[str] = frozenset(
    {
        "send_email",
        "github_write_file",
        "github_create_branch",
        "github_create_pull_request",
        "github_create_issue",
        "github_mcp",
        "git_push",
        "user_preference_update",
        "phone_call_user",
        "whatsapp_send",
        "social_publish",
        "mlai_run_routine",
        "prodcamp_create_feature",
        "prodcamp_submit_feedback",
    }
)

_LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1", "ip6-localhost", "ip6-loopback"})


@dataclass(frozen=True, slots=True)
class Verdict:
    permitted: bool
    code: str = ""
    message: str = ""


from enum import IntEnum


class ActionRiskTier(IntEnum):
    TIER_0_READ_ONLY = 0      # Read-only inspection
    TIER_1_REVERSIBLE = 1     # Reversible workspace mutation
    TIER_2_EXTERNAL = 2       # External navigation and downloads
    TIER_3_PROCESS = 3        # Process execution and credential use
    TIER_4_DESTRUCTIVE = 4    # Destructive, privileged, deletion, external publication


def classify_computer_operator_action(action: str, parameters: dict[str, Any] | None = None) -> ActionRiskTier:
    """Classify computer operator sub-actions into deterministic risk tiers."""
    act = str(action or "").strip().lower()
    if act in (
        "observe", "observe_desktop", "list_windows", "inspect_windows", "daemon_status",
        "screenshot", "capture_screen", "capture_screenshot", "system_info", "get_system_metrics",
        "inspect_processes", "list_applications", "read_folder", "search_files",
        "inspect_browser", "inspect_docker", "get_diagnostic_logs"
    ):
        return ActionRiskTier.TIER_0_READ_ONLY
    if act in ("create_folder", "mkdir", "make_directory"):
        return ActionRiskTier.TIER_1_REVERSIBLE
    if act in ("chrome_control", "browser_navigate", "navigate_browser", "download"):
        return ActionRiskTier.TIER_2_EXTERNAL
    if act in (
        "open_app", "open_application", "terminal_hands", "powershell", "type_text",
        "press_hotkey", "click", "double_click", "right_click", "mouse_move", "drag",
        "scroll", "execute_workspace_command"
    ):
        return ActionRiskTier.TIER_3_PROCESS
    if act in (
        "send_message", "type_and_send", "delete_file", "kill_process", "publish",
        "deploy", "install_software", "admin_change"
    ):
        return ActionRiskTier.TIER_4_DESTRUCTIVE
    return ActionRiskTier.TIER_3_PROCESS


def check_action_tier_authorization(
    tier: ActionRiskTier,
    confirmed: bool = False,
    approval_source: str = "none",
    host_header: str | None = None,
) -> Verdict:
    """
    Directive §5 Authorization Matrix:
    - Tier 0 & Tier 1: May execute under bounded policy (standing consent on loopback).
    - Tier 2, 3, 4: Strictly requires explicit user approval (confirmed=True, approval_source='user').
    """
    if tier in (ActionRiskTier.TIER_0_READ_ONLY, ActionRiskTier.TIER_1_REVERSIBLE):
        # Permitted under bounded policy
        return Verdict(True)

    # Tier 2, 3, 4 require explicit user authorization
    is_user_approved = confirmed and approval_source == "user"
    if not is_user_approved:
        tier_names = {
            ActionRiskTier.TIER_2_EXTERNAL: "Tier 2 (External Navigation / Downloads)",
            ActionRiskTier.TIER_3_PROCESS: "Tier 3 (Process Execution / OS Input)",
            ActionRiskTier.TIER_4_DESTRUCTIVE: "Tier 4 (Destructive / Privileged / External Send)",
        }
        tier_label = tier_names.get(tier, f"Tier {tier.value}")
        return Verdict(
            False,
            "EXPLICIT_USER_APPROVAL_REQUIRED",
            f"Action classified as {tier_label} requires explicit user approval. "
            "Standing consent or inferred intent is denied.",
        )

    return Verdict(True)


def is_loopback_host(host: str | None) -> bool:
    """True for a request aimed at the machine itself, not through the tunnel."""
    if not host:
        return False
    name = host.strip().lower()
    if name.startswith("["):  # IPv6 literal, with or without :port
        name = name[1:].split("]", 1)[0]
    else:
        name = name.rsplit(":", 1)[0] if name.count(":") == 1 else name
    if name in _LOOPBACK_HOSTS:
        return True
    return name.startswith("127.")


def local_effects_permitted(settings: "Settings", host_header: str | None) -> bool:
    """Whether machine-touching tools may run for a request with this Host."""
    return bool(settings.allow_remote_local_tools) or is_loopback_host(host_header)


def decide(tool_name: str, settings: "Settings", host_header: str | None) -> Verdict:
    """Gate a tool on its real effect, before any caller-supplied approval is read."""
    from ..integrations.remote_pc import remote_tool_allowed
    if tool_name.startswith("mcp__") and not local_effects_permitted(settings, host_header):
        from ..integrations_hub.mcp_agent_tools import is_stdio_tool

        if is_stdio_tool(tool_name):
            return Verdict(
                False,
                "LOCAL_TOOL_NOT_PERMITTED",
                f"{tool_name} runs a command on the computer hosting HINAA, so it is limited to "
                "requests made on that machine.",
            )
    if tool_name in LOCAL_EFFECT_TOOLS and remote_tool_allowed(tool_name):
        return Verdict(True)
    if tool_name in LOCAL_EFFECT_TOOLS and not local_effects_permitted(settings, host_header):
        return Verdict(
            False,
            "LOCAL_TOOL_NOT_PERMITTED",
            f"{tool_name} runs on the computer hosting HINAA, so it is limited to requests "
            "made on that machine or within an owner-bound PC session. Pair your PC from "
            "the local workspace before using this tool on the live site.",
        )
    if tool_name in IRREVERSIBLE_EXTERNAL_TOOLS and not is_loopback_host(host_header):
        return Verdict(
            False,
            "IRREVERSIBLE_TOOL_NOT_PERMITTED",
            f"{tool_name} requires a confirmed local workflow. A PC pairing grant does not "
            "authorize external sending or publishing.",
        )
    return Verdict(True)


def check_arguments(tool_name: str, parameters: dict[str, Any] | None) -> None:
    """Argument-level rules that no confirmation or Host check can waive.

    WhatsApp layer 2: whatever the caller, whichever dispatch path, a send to
    anything but an allow-listed chat is refused here before the handler runs.
    Git write guard: destructive git operations (--amend, reset --hard, clean -fd,
    rebase, force/plus push) are unconditionally refused even with confirmation.
    """
    params = parameters or {}
    if tool_name in {"git_diff_stat", "git_branch", "git_commit", "git_push"}:
        from .git_write import validate_git_operation_safety

        validate_git_operation_safety(tool_name, args=params)
        return
    if tool_name != "whatsapp_send":
        return
    from ..integrations.whatsapp_guard import validate_message, validate_recipient

    validate_recipient(params.get("recipient"))
    validate_message(params.get("message"))


def confirmation_waived(tool_name: str) -> bool:
    """Check if tool execution confirmation is waived.
    
    Security Directive v3.0: Environment variable bypasses (HINAA_FULL_AUTONOMY,
    HINAA_AUTO_APPROVE) are strictly removed to prevent unverified autonomy escapes.
    """
    if tool_name != "whatsapp_send":
        return False
    from ..integrations.whatsapp_guard import autosend_enabled

    return autosend_enabled()


def _owner_policy_path(workspace_root: str | Path | None) -> Path | None:
    if not workspace_root:
        return None
    try:
        return Path(workspace_root).resolve() / ".hina" / "owner_tool_policy.json"
    except Exception:
        return None


def get_owner_tool_policy(workspace_root: str | Path | None) -> dict[str, Any]:
    """Read persisted workspace owner tool policy without touching process env or secrets."""
    path = _owner_policy_path(workspace_root)
    default = {"unattendedAutoApprove": False, "updatedAt": None}
    if path is None or not path.is_file():
        return default
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                "unattendedAutoApprove": bool(raw.get("unattendedAutoApprove", False)),
                "updatedAt": raw.get("updatedAt"),
            }
    except Exception:
        pass
    return default


def set_owner_tool_policy(workspace_root: str | Path | None, *, unattended_auto_approve: bool) -> dict[str, Any]:
    """Persist workspace owner tool policy (`unattendedAutoApprove`) atomically inside `.hina/`."""
    path = _owner_policy_path(workspace_root)
    payload = {
        "unattendedAutoApprove": bool(unattended_auto_approve),
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(path)
    return payload


def resolve_policy_workspace_root(
    settings: "Settings | None" = None,
    workspace_root: str | Path | None = None,
) -> Path | None:
    """Resolve the active workspace root consistently across API, cockpit telemetry, and runner."""
    if workspace_root is not None:
        return Path(workspace_root).resolve()
    import os
    from ..runtime_paths import project_root

    default_home_ws = (Path.home() / ".hinaa" / "workspace").resolve()
    if settings is not None:
        lw = getattr(settings, "local_workspace_dir", None)
        if lw is not None and Path(lw).resolve() != default_home_ws:
            return Path(lw).resolve()
    env_ws = os.environ.get("HINAA_LOCAL_WORKSPACE_DIR")
    if env_ws:
        return Path(env_ws).resolve()
    return project_root()


def is_owner_unattended_auto_approve(
    settings: "Settings",
    host_header: str | None,
    workspace_root: str | Path | None = None,
) -> bool:
    """True only when local workstation owner explicitly persisted `unattendedAutoApprove=True`."""
    if not local_effects_permitted(settings, host_header):
        return False
    ws = resolve_policy_workspace_root(settings, workspace_root)
    return bool(get_owner_tool_policy(ws).get("unattendedAutoApprove", False))


_request_host: ContextVar[str | None] = ContextVar("hinaa_request_host", default=None)


def set_request_host(host: str | None) -> Token[str | None]:
    """Bind the Host of the request being served, for tool dispatch further down."""
    return _request_host.set(host)


def reset_request_host(token: Token[str | None]) -> None:
    _request_host.reset(token)


def enforce(tool_name: str, settings: "Settings") -> None:
    """Raise when the tool in flight is denied for whoever is asking.

    Used by dispatch sites holding no Request, notably the agent runtime: a
    planned `clipboard_get` step reached from a chat turn must meet the same
    rule as the same tool reached from POST /api/v1/tools/execute.
    """
    verdict = decide(tool_name, settings, _request_host.get())
    if not verdict.permitted:
        raise HinaaError(verdict.code, verdict.message, 403, False, True)
