"""Shared registry dispatch and conservative agent effect classification."""

from __future__ import annotations
import asyncio
import inspect
from pathlib import Path
from typing import get_type_hints
from pydantic import BaseModel
from ..errors import HinaaError
from ..tools.registry import registry
from ..tools import policy

PAID_TOOLS = frozenset(
    {
        "image_generate",
        "video_generate",
        "image_upscale",
        "image_relight",
        "web_answer",
        "deep_research",
        "freepik_image_generate",
        "magnific_image_generate",
        "compose_music",
    }
)
LOCAL_READ = frozenset({"file_read", "workspace_list_files"})
LOCAL_WRITE = frozenset({"file_write"})
# Reversible actions scoped to the owner's own data: a free local render that only
# writes a new file into Hina's documents, and pausing/resuming the owner's schedules.
LOCAL_CREATE = frozenset({"render_html_video", "schedule_update", "build_game"})
SENSITIVE = frozenset(
    {".git", ".ssh", ".aws", ".env", ".env.local", "credentials", "id_rsa", "id_ed25519"}
)


def local_path(settings, value):
    root = Path(settings.local_workspace_dir).resolve()
    raw = Path(value)
    target = (raw if raw.is_absolute() else root / raw).resolve()
    if not target.is_relative_to(root):
        raise HinaaError(
            "AGENT_WORKSPACE_ESCAPE",
            "Agent file tools are scoped to the configured workspace.",
            403,
        )
    if any(
        part.lower() in SENSITIVE or part.lower().startswith(".env.")
        for part in target.relative_to(root).parts
    ):
        raise HinaaError(
            "AGENT_SENSITIVE_PATH",
            "Agent file tools cannot access credential or repository control files.",
            403,
        )
    return target


def classify(tool, arguments, settings):
    from ..tools.access import RISKY_TOOLS, enabled
    if tool in RISKY_TOOLS and not enabled(tool, settings):
        raise HinaaError("TOOL_DISABLED", "This tool is disabled by the instance's feature flag.", 403)
    definition = registry.get_tool(tool, settings=settings)
    if definition is None:
        raise HinaaError("UNKNOWN_TOOL", "Tool is not registered: " + tool, 422)
    if tool in LOCAL_READ | LOCAL_WRITE:
        arguments = dict(arguments)
        arguments["file_path"] = str(local_path(settings, arguments.get("file_path", ".")))
        return ("read" if tool in LOCAL_READ else "write_local"), arguments
    if tool == "make_video":
        # Rendering is local; only composing a new track spends money.
        args = arguments or {}
        return ("paid" if args.get("music_prompt") and not args.get("music_doc") else "write_local"), arguments
    if tool in LOCAL_CREATE:
        return "write_local", arguments
    if tool == "code_run":
        # A throwaway folder with no secrets; still code, so the owner approves each run
        # unless he set HINAA_CODE_RUN_AUTO_APPROVE=1.
        from ..tools.code_sandbox import auto_approved
        return ("write_local" if auto_approved() else "privileged"), arguments
    if tool == "web_search":
        from ..tools.search_policy import effective_search_provider
        return ("read" if effective_search_provider(settings) == "free" else "paid"), arguments
    if tool in policy.IRREVERSIBLE_EXTERNAL_TOOLS:
        return "external_send", arguments
    if tool in PAID_TOOLS:
        return "paid", arguments
    if definition.risk_tier >= 3 or definition.risk_level == "high":
        return "privileged", arguments
    if definition.is_read_only and not definition.requires_confirmation:
        return "read", arguments
    return "privileged", arguments


async def invoke_registered(name, arguments):
    from ..tools.search_policy import active_tool_settings
    definition = registry.get_tool(name, settings=active_tool_settings.get())
    handler = registry._handlers.get(name) if definition else None
    if definition is None or handler is None:
        raise HinaaError("UNKNOWN_TOOL", "Tool is not registered: " + name, 422)
    missing = [key for key in definition.required_parameters if key not in arguments]
    if missing:
        raise HinaaError("TOOL_ARGUMENT_INVALID", "Missing arguments: " + ", ".join(missing), 422)
    policy.check_arguments(name, arguments)
    signature = inspect.signature(handler)
    if len(signature.parameters) == 1:
        parameter = next(iter(signature.parameters.values()))
        hints = get_type_hints(handler)
        kind = hints.get(parameter.name, parameter.annotation)
        value = (
            kind(**arguments)
            if isinstance(kind, type) and issubclass(kind, BaseModel)
            else arguments
        )
        args = (value,)
        kwargs = {}
    else:
        args = ()
        kwargs = arguments
    if inspect.iscoroutinefunction(handler):
        return await handler(*args, **kwargs)
    # Cancellation stops waiting; the journal remains uncertain if a worker cannot stop.
    return await asyncio.to_thread(handler, *args, **kwargs)


class ApprovalPending(HinaaError):
    def __init__(self, token):
        super().__init__("APPROVAL_REQUIRED", "This tool step needs explicit approval.", 409)
        self.token = token


class RuntimeToolPolicy:
    """Server-side permits; request booleans cannot grant these."""

    def __init__(self, settings, store, approvals):
        self.settings = settings
        self.store = store
        self.approvals = approvals

    def _digest(self, tool, args):
        import hashlib
        from ..runs.store import encode

        return hashlib.sha256(encode({"tool": tool, "arguments": args}).encode()).hexdigest()

    def permit(self, run, step, source):
        self.store.put_value(
            "step-permit",
            run.run_id + ":" + step.step_id,
            {
                "owner": run.user_id,
                "digest": self._digest(step.tool_name, step.tool_parameters),
                "source": source,
            },
            run.run_id,
        )

    async def __call__(self, run, step):
        key = run.run_id + ":" + step.step_id
        permit = self.store.get_value("step-permit", key)
        valid = (
            permit
            and permit["owner"] == run.user_id
            and permit["digest"] == self._digest(step.tool_name, step.tool_parameters)
        )
        if valid and permit["source"] == "direct":
            return  # The direct API already applied its established policy and approval ceremony.
        tier, args = classify(step.tool_name, step.tool_parameters, self.settings)
        policy.enforce(step.tool_name, self.settings)
        policy.check_arguments(step.tool_name, args)
        if args != step.tool_parameters:
            step.tool_parameters = args
            valid = False
        if tier not in {"read", "write_local"} and not valid:
            pending = self.store.get_value("step-approval", key)
            binding = {"runId": run.run_id, "stepId": step.step_id, "arguments": args}
            if pending:
                ok, reason = self.approvals.redeem(
                    token=pending["token"],
                    user_id=run.user_id,
                    tool_name=step.tool_name,
                    parameters=binding,
                )
                if ok:
                    self.permit(run, step, "agent")
                    valid = True
            if not valid:
                if not pending:
                    challenge = self.approvals.issue(
                        user_id=run.user_id,
                        tool_name=step.tool_name,
                        parameters=binding,
                        run_id=run.run_id,
                    )
                    pending = {"token": challenge.token}
                    self.store.put_value("step-approval", key, pending, run.run_id)
                raise ApprovalPending(pending["token"])
        if tier == "paid" and not self.store.get_value("step-cost", key):
            bounds = self.settings.agent_tool_cost_bounds
            if step.tool_name not in bounds:
                raise HinaaError(
                    "TOOL_COST_BOUND_REQUIRED",
                    "No trusted cost bound configured for " + step.tool_name,
                    409,
                )
            amount = float(bounds[step.tool_name])
            self.store.charge(run.user_id, run.run_id, amount)
            self.store.put_value(
                "step-cost", key, {"reservedUsd": amount, "actualProviderCostUsd": None}, run.run_id
            )
