"""Phase 11: Dynamic Tool Search and MCP Schema Registration Engine.

Provides indexed on-demand tool discovery, relevance scoring, category classification,
and dynamic just-in-time MCP tool schema registration to prevent LLM context bloat.
"""
from __future__ import annotations

import logging
import re
import threading
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from ..tools.registry import ToolDefinition, registry

logger = logging.getLogger("hinaa.cognitive.tool_search")


@dataclass
class ToolCatalogItem:
    name: str
    display_name: str
    description: str
    category: str
    risk_level: str = "medium"
    requires_confirmation: bool = False
    is_read_only: bool = False
    is_destructive: bool = False
    parameters: dict[str, Any] = field(default_factory=dict)
    required_parameters: list[str] = field(default_factory=list)
    server_name: str | None = None
    is_loaded: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def infer_category(name: str, description: str, server: str | None = None) -> str:
    """Infer tool category from name and description heuristics."""
    if server or name.startswith("mcp__"):
        return "mcp"
    lower_name = name.lower()
    lower_desc = description.lower()

    if any(k in lower_name for k in ["file", "dir", "read", "write", "edit", "path", "workspace"]):
        return "file_system"
    if any(k in lower_name for k in ["terminal", "shell", "bash", "cmd", "powershell", "execute"]):
        return "terminal"
    if any(k in lower_name for k in ["browser", "web", "fetch", "crawl", "html", "page"]):
        return "browser"
    if any(k in lower_name for k in ["desktop", "window", "mouse", "keyboard", "hotkey", "focus", "app"]):
        return "desktop"
    if any(k in lower_name for k in ["code", "ast", "lint", "search_code", "git"]):
        return "code"
    if any(k in lower_name for k in ["reel", "video", "audio", "voice", "avatar"]):
        return "multimodal"
    if any(k in lower_desc for k in ["terminal", "command", "process"]):
        return "terminal"
    if any(k in lower_desc for k in ["file", "directory", "disk"]):
        return "file_system"
    return "general"


class ToolSearchEngine:
    """Thread-safe tool indexing, relevance search, and dynamic MCP loading."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._custom_catalog: dict[str, ToolCatalogItem] = {}

    def get_catalog(self) -> list[ToolCatalogItem]:
        """Aggregate active registry tools and discovered MCP tools into unified catalog."""
        with self._lock:
            items: dict[str, ToolCatalogItem] = {}

            # 1. Registered active tools
            for tool_def in registry.get_all_tools():
                cat = getattr(tool_def, "audit_category", "")
                if not cat or cat == "general":
                    cat = infer_category(tool_def.name, tool_def.description)
                items[tool_def.name] = ToolCatalogItem(
                    name=tool_def.name,
                    display_name=tool_def.display_name or tool_def.name,
                    description=tool_def.description or "",
                    category=cat,
                    risk_level=getattr(tool_def, "risk_level", "medium"),
                    requires_confirmation=getattr(tool_def, "requires_confirmation", False),
                    is_read_only=getattr(tool_def, "is_read_only", False),
                    is_destructive=getattr(tool_def, "is_destructive", False),
                    parameters=tool_def.parameters or {},
                    required_parameters=tool_def.required_parameters or [],
                    server_name=None,
                    is_loaded=callable(registry.get_handler(tool_def.name)),
                )

            # 2. Discoverable MCP tools from McpStore
            try:
                from ..integrations_hub.mcp_store import get_store
                store = get_store()
                for srv in store.list_all():
                    if not srv.enabled:
                        continue
                    for t in srv.tools:
                        t_name = t.get("name", "")
                        if not t_name:
                            continue
                        namespaced = f"mcp__{srv.name}__{t_name}"
                        if namespaced not in items:
                            schema = t.get("inputSchema", {})
                            props = schema.get("properties", {}) if isinstance(schema, dict) else {}
                            reqs = schema.get("required", []) if isinstance(schema, dict) else []
                            items[namespaced] = ToolCatalogItem(
                                name=namespaced,
                                display_name=f"{srv.name}: {t_name}",
                                description=t.get("description", ""),
                                category="mcp",
                                risk_level="high" if not srv.trusted else "medium",
                                requires_confirmation=not srv.trusted,
                                is_read_only=False,
                                is_destructive=False,
                                parameters=props,
                                required_parameters=reqs,
                                server_name=srv.name,
                                is_loaded=registry.get_tool(namespaced) is not None,
                            )
            except Exception as e:
                logger.debug("Failed querying McpStore for tool catalog: %s", e)

            # 3. Incorporate any custom registered catalog entries
            for k, v in self._custom_catalog.items():
                if k not in items:
                    items[k] = v

            return list(items.values())

    def search(
        self,
        query: str,
        category: str = "",
        risk_level: str = "",
        only_loaded: bool = False,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Search the tool catalog by keywords, calculating multi-field weighted score."""
        catalog = self.get_catalog()
        clean_query = query.strip().lower()
        query_tokens = [t for t in re.split(r"[\s_:\-\.]+", clean_query) if t]

        results = []
        for item in catalog:
            # Filters
            if category and item.category.lower() != category.lower():
                continue
            if risk_level and item.risk_level.lower() != risk_level.lower():
                continue
            if only_loaded and not item.is_loaded:
                continue

            # Scoring
            score = 0.0
            if not query_tokens:
                score = 1.0
            else:
                name_lower = item.name.lower()
                disp_lower = item.display_name.lower()
                desc_lower = item.description.lower()
                param_keys = " ".join(item.parameters.keys()).lower()

                # Exact full match bonus
                if clean_query == name_lower:
                    score += 100.0
                elif clean_query in name_lower:
                    score += 15.0
                if clean_query in disp_lower:
                    score += 10.0
                if clean_query in desc_lower:
                    score += 5.0

                # Token matching
                for token in query_tokens:
                    if token in name_lower:
                        score += 5.0
                    if token in disp_lower:
                        score += 3.0
                    if token in desc_lower:
                        score += 2.0
                    if token in param_keys:
                        score += 1.5
                    if token in item.category.lower():
                        score += 2.0

            if score > 0.0:
                results.append((score, item))

        results.sort(key=lambda x: x[0], reverse=True)
        return [
            {
                "score": round(score, 2),
                **item.to_dict(),
            }
            for score, item in results[:limit]
        ]

    def load_mcp_tool_on_demand(self, server_name: str, tool_name: str) -> bool:
        """Dynamically load an MCP tool into the active registry."""
        with self._lock:
            try:
                from ..integrations_hub.mcp_store import get_store
                store = get_store()
                cfg = store.get(server_name)
                if not cfg or not cfg.enabled:
                    logger.warning("MCP server %s not found or disabled", server_name)
                    return False

                target_tool = None
                for t in cfg.tools:
                    if t.get("name") == tool_name:
                        target_tool = t
                        break

                if not target_tool:
                    logger.warning("Tool %s not found in server %s", tool_name, server_name)
                    return False

                namespaced = f"mcp__{server_name}__{tool_name}"
                schema = target_tool.get("inputSchema", {})
                props = schema.get("properties", {}) if isinstance(schema, dict) else {}
                reqs = schema.get("required", []) if isinstance(schema, dict) else []

                from ..integrations_hub import mcp_agent_tools, mcp_service

                async def _mcp_handler(arguments: dict[str, Any]) -> dict[str, Any]:
                    approved = mcp_agent_tools._user_approved.get()
                    outcome = await mcp_service.call_tool(
                        server_name,
                        tool_name,
                        arguments,
                        confirmed=approved,
                        approval_source="user" if approved else "none",
                        store=store,
                    )
                    raw = outcome.get("result")
                    return mcp_agent_tools.wrap_result(
                        server_name, tool_name, raw if isinstance(raw, dict) else {}
                    )

                tool_def = ToolDefinition(
                    name=namespaced,
                    display_name=f"{server_name}:{tool_name}",
                    description=target_tool.get("description", ""),
                    parameters=props,
                    required_parameters=reqs,
                    permission_level="admin" if not cfg.trusted else "default",
                    requires_confirmation=not cfg.trusted,
                    risk_level="high" if not cfg.trusted else "medium",
                    audit_category="mcp",
                )
                registry.register(tool_def, _mcp_handler)
                logger.info("Dynamically registered MCP tool %s", namespaced)
                return True
            except Exception as e:
                logger.error("Failed loading MCP tool %s:%s on demand: %s", server_name, tool_name, e)
                return False


_global_engine: ToolSearchEngine | None = None
_global_lock = threading.Lock()


def get_tool_search_engine() -> ToolSearchEngine:
    global _global_engine
    with _global_lock:
        if _global_engine is None:
            _global_engine = ToolSearchEngine()
        return _global_engine
