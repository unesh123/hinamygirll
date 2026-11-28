"""HINAA OS — Typed tool registry for the loop agent.

Each tool declares:
- a pydantic args schema (validated before execution),
- whether it has side effects,
- an approval policy: read-only tools run auto-approved; side-effecting
  tools are refused unless the action payload carries ``confirm: true``.

The executor lives with the step (it owns workspace/shell state); this module
owns schemas, validation and the approval decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterator, Optional, Type

from pydantic import BaseModel, ConfigDict, Field, create_model


class WriteFileArgs(BaseModel):
    path: str = Field(min_length=1, description="Workspace-relative file path")
    content: str = Field(default="", description="Full file content")


class DeleteFileArgs(BaseModel):
    path: str = Field(min_length=1, description="Workspace-relative file path")


class RunCommandArgs(BaseModel):
    command: str = Field(min_length=1, pattern=r"\S", description="Shell command to run in the workspace")


class ReadFileArgs(BaseModel):
    path: str = Field(min_length=1, description="Workspace-relative file path")
    max_bytes: int = Field(default=16_000, ge=1, le=64_000)


class ListFilesArgs(BaseModel):
    pattern: str = Field(default="**/*", description="Glob pattern, workspace-relative")


class SearchFilesArgs(BaseModel):
    query: str = Field(min_length=2, description="Literal text to find (plain text, not regex)")
    glob: str = Field(default="**/*", description="Glob pattern limiting which files are searched")
    max_results: int = Field(default=40, ge=1, le=200)


class FetchUrlArgs(BaseModel):
    url: str = Field(min_length=8, description="Absolute https:// (or http://) URL to fetch")
    max_chars: int = Field(default=12_000, ge=200, le=40_000)


class BrowserCheckArgs(BaseModel):
    url: str = Field(min_length=8, description="Absolute URL of the page to render and inspect")
    viewport_width: int = Field(default=1280, ge=320, le=1920)
    viewport_height: int = Field(default=800, ge=400, le=1200)


class RunDevServerArgs(BaseModel):
    command: str = Field(min_length=1, pattern=r"\S", description="Bounded local dev server command (e.g. 'pnpm dev --port 3005')")
    subdir: str = Field(default=".", description="Workspace-relative working directory")
    port: int = Field(default=3005, ge=3000, le=3010, description="Loopback port in 3000..3010")


class ScreenshotPageArgs(BaseModel):
    url: str = Field(min_length=8, description="Absolute URL to capture screenshots for at 1280x800 and 390x844")
    label: str = Field(default="page", description="Short filename prefix for docs/evidence/<task_id>/")


class BuildWebsiteArgs(BaseModel):
    brief: str = Field(min_length=3, description="Brand, purpose, and styling brief for HINAA Foundry")
    palette: Optional[str] = Field(default=None, description="Optional Foundry palette name")
    logos: list[str] = Field(default_factory=list, description="Explicit client logos (only user-supplied)")


class ListMediaArgs(BaseModel):
    kind: Optional[str] = Field(default=None, description="Optional filter: image | video | audio | document")


class DescribeMediaArgs(BaseModel):
    media_id: str = Field(min_length=2, description="Media ID returned by upload or list_media")


class DigestDocumentArgs(BaseModel):
    path: str = Field(min_length=1, description="Workspace-relative file path to digest in bounded chunks")
    query: str = Field(default="", description="Optional focus query to extract relevant excerpts")
    max_chunks: int = Field(default=6, ge=1, le=20)


class ReviewDiffArgs(BaseModel):
    focus: str = Field(default="", description="Optional area to scrutinize in workspace changes")


@dataclass(frozen=True)
class ToolSpec:
    name: str
    args_model: Type[BaseModel]
    side_effect: bool
    description: str
    risk_tier: int = 0
    tool_effect: str = "none"
    source: str = "builtin"
    requires_confirmation: bool = False

    def approval(self, action: Dict[str, Any]) -> str:
        """Return "approved", "auto" or the reason the action is refused."""
        if not self.side_effect:
            return "auto"
        if action.get("confirm") is True:
            return "approved"
        return "blocked: side-effecting tool requires confirm: true"

    def describe_preview(self, action: Dict[str, Any]) -> str:
        """Human-readable pre-execution effect preview (tier, effect, sanitized args)."""
        args = {k: v for k, v in (action or {}).items() if k not in ("type", "confirm")}
        preview_items = ", ".join(f"{k}={str(v)[:60]!r}" for k, v in list(args.items())[:5])
        return f"[{self.name}] tier={self.risk_tier} effect={self.tool_effect} ({preview_items or 'no args'})"


TOOL_REGISTRY: Dict[str, ToolSpec] = {
    spec.name: spec
    for spec in (
        ToolSpec("write_file", WriteFileArgs, True, "Create or overwrite a file (requires confirm: true)", risk_tier=1, tool_effect="mutate_workspace", requires_confirmation=True),
        ToolSpec("delete_file", DeleteFileArgs, True, "Delete a file (requires confirm: true)", risk_tier=1, tool_effect="mutate_workspace", requires_confirmation=True),
        ToolSpec("run_command", RunCommandArgs, True, "Run a shell command (requires confirm: true; gated by env)", risk_tier=3, tool_effect="execute_process", requires_confirmation=True),
        ToolSpec("read_file", ReadFileArgs, False, "Read a file's contents (auto-approved)", risk_tier=0, tool_effect="read"),
        ToolSpec("list_files", ListFilesArgs, False, "List files matching a glob (auto-approved)", risk_tier=0, tool_effect="read"),
        ToolSpec(
            "search_files",
            SearchFilesArgs,
            False,
            "Search file contents for literal text; returns file:line matches (auto-approved)",
            risk_tier=0,
            tool_effect="read",
        ),
        ToolSpec(
            "fetch_url",
            FetchUrlArgs,
            False,
            "Fetch a public https URL and return its text (docs, APIs) (auto-approved)",
            risk_tier=2,
            tool_effect="external_network",
        ),
        ToolSpec(
            "browser_check",
            BrowserCheckArgs,
            False,
            "Render a URL headless (Playwright) and report title, text and console/page errors (auto-approved)",
            risk_tier=0,
            tool_effect="read",
        ),
        ToolSpec(
            "run_dev_server",
            RunDevServerArgs,
            True,
            "Start a bounded dev server on port 3000-3010 inside workspace and emit preview_ready (requires confirm: true + HINAA_LOOP_ALLOW_COMMANDS=1)",
            risk_tier=3,
            tool_effect="execute_process",
            requires_confirmation=True,
        ),
        ToolSpec(
            "screenshot_page",
            ScreenshotPageArgs,
            False,
            "Capture desktop (1280x800) and mobile (390x844) screenshots into docs/evidence/<task_id>/ for vision review (auto-approved)",
            risk_tier=0,
            tool_effect="read",
        ),
        ToolSpec(
            "build_website",
            BuildWebsiteArgs,
            True,
            "Generate a verified accessible multi-file site via HINAA Foundry and expose previewUrl (requires confirm: true)",
            risk_tier=2,
            tool_effect="mutate_workspace",
            requires_confirmation=True,
        ),
        ToolSpec(
            "list_media",
            ListMediaArgs,
            False,
            "List derived insights for attached images, videos, audio, and docs without raw binary payloads (auto-approved)",
            risk_tier=0,
            tool_effect="read",
        ),
        ToolSpec(
            "describe_media",
            DescribeMediaArgs,
            False,
            "Inspect full MediaInsight metadata, dimensions, palette, storyboard, or headings for a media_id (auto-approved)",
            risk_tier=0,
            tool_effect="read",
        ),
        ToolSpec(
            "digest_document",
            DigestDocumentArgs,
            False,
            "Chunk-digest large workspace files (100k+ words) into headings and targeted excerpts without flooding context (auto-approved)",
            risk_tier=0,
            tool_effect="read",
        ),
        ToolSpec(
            "review_diff",
            ReviewDiffArgs,
            False,
            "Inspect current workspace git status and diff summary for self-review before finishing (auto-approved)",
            risk_tier=0,
            tool_effect="read",
        ),
    )
}


_JSON_TYPE_MAP: Dict[str, Any] = {
    "string": str,
    "str": str,
    "integer": int,
    "int": int,
    "number": float,
    "float": float,
    "boolean": bool,
    "bool": bool,
    "array": list,
    "list": list,
    "object": dict,
    "dict": dict,
}


def _args_model_from_definition(tdef: Any) -> Type[BaseModel]:
    """Synthesize a permissive Pydantic model preserving required registry parameters."""
    params = getattr(tdef, "parameters", None) or {}
    required_set = set(getattr(tdef, "required_parameters", None) or [])
    fields: Dict[str, Any] = {}
    for pname, meta in params.items():
        if not isinstance(pname, str) or not pname.isidentifier():
            continue
        meta_dict = meta if isinstance(meta, dict) else {}
        py_type = _JSON_TYPE_MAP.get(str(meta_dict.get("type", "")).lower(), Any)
        desc = str(meta_dict.get("description") or "")[:240]
        if pname in required_set or meta_dict.get("required") is True:
            fields[pname] = (py_type, Field(..., description=desc))
        else:
            fields[pname] = (Optional[py_type], Field(default=None, description=desc))
    safe_cls_name = "".join(ch if ch.isalnum() else "_" for ch in f"Bridge_{tdef.name}") + "Args"
    return create_model(
        safe_cls_name,
        __config__=ConfigDict(extra="allow"),
        **fields,
    )


def registry_bridge(*, include_mcp: bool = False) -> Iterator[ToolSpec]:
    """Yield typed ToolSpec bridges from Runtime B (`tools/registry.py`) preserving RiskTier and ToolEffect."""
    from ..tools import QUARANTINED_DANGEROUS_TOOLS, load_all_tools
    from ..tools.registry import RiskTier, registry

    load_all_tools()
    for tdef in registry.get_all_tools():
        name = getattr(tdef, "name", "")
        if not name or name in QUARANTINED_DANGEROUS_TOOLS:
            continue
        if not include_mcp and name.startswith("mcp__"):
            continue
        tier = getattr(tdef, "risk_tier", None)
        if tier is None or int(tier) not in (
            RiskTier.TIER_0_READ_ONLY,
            RiskTier.TIER_1_REVERSIBLE,
            RiskTier.TIER_2_EXTERNAL,
            RiskTier.TIER_3_PROCESS,
            RiskTier.TIER_4_DESTRUCTIVE,
        ):
            continue
        if not callable(registry.get_handler(name)):
            continue
        eff_obj = getattr(tdef, "tool_effect", "none")
        eff_val = str(getattr(eff_obj, "value", eff_obj) or "none")
        is_side_effect = bool(
            getattr(tdef, "requires_confirmation", False)
            or int(tier) >= 2
            or not getattr(tdef, "is_read_only", False)
        )
        suffix = " (requires confirm: true)" if is_side_effect else " (auto-approved)"
        desc = f"{str(getattr(tdef, 'description', '')).strip()} [tier={int(tier)}, effect={eff_val}]{suffix}"
        yield ToolSpec(
            name=name,
            args_model=_args_model_from_definition(tdef),
            side_effect=is_side_effect,
            description=desc,
            risk_tier=int(tier),
            tool_effect=eff_val,
            source="mcp" if name.startswith("mcp__") else "registry",
            requires_confirmation=bool(getattr(tdef, "requires_confirmation", False)),
        )


def describe_tools() -> str:
    return "\n".join(f"- {name}: {spec.description}" for name, spec in TOOL_REGISTRY.items())


def validate_action(
    action: Any,
    *,
    surface: Optional[Dict[str, ToolSpec]] = None,
) -> tuple[Optional[ToolSpec], Optional[BaseModel], Optional[str]]:
    """Validate a raw model action against the active surface (defaults to built-in TOOL_REGISTRY).

    Returns (spec, parsed_args, error). Exactly one of parsed_args/error is set.
    """
    if not isinstance(action, dict):
        return None, None, "action is not an object"
    kind = action.get("type")
    lookup = surface if surface is not None else TOOL_REGISTRY
    spec = lookup.get(kind) if isinstance(kind, str) else None
    if spec is None:
        return None, None, f"unknown action type: {kind!r}"
    approval = spec.approval(action)
    if approval != "auto" and approval != "approved":
        return spec, None, approval
    try:
        args = spec.args_model.model_validate({k: v for k, v in action.items() if k not in ("type", "confirm")})
    except Exception as exc:
        return spec, None, f"invalid arguments: {str(exc)[:300]}"
    return spec, args, None
