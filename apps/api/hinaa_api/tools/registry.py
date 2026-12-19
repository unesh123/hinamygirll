from typing import Any, Callable, Awaitable
from pydantic import BaseModel, Field

class ToolParameter(BaseModel):
    type: str
    description: str
    required: bool = True

class ToolDefinition(BaseModel):
    timeout_seconds: float = Field(default=120.0, gt=0, le=600)
    name: str
    display_name: str
    description: str
    parameters: dict[str, dict[str, Any]]
    required_parameters: list[str]
    permission_level: str = "default"
    requires_confirmation: bool = False
    risk_level: str = "medium"  # low, medium, high
    cancellable: bool = True
    voice_aliases: list[str] = []
    # Claude Code-style execution metadata
    is_read_only: bool = False          # tool never mutates state (safe to parallelize)
    is_concurrency_safe: bool = True    # can run in parallel with other tools
    is_destructive: bool = False        # tool modifies/deletes persistent data
    is_long_running: bool = False       # tool may take >30s
    max_retries: int = 1                # how many times to retry on transient failure
    # Phase 05 Singularity Enhancements
    retry_policy: str = "exponential_backoff"  # exponential_backoff | immediate | none
    risk_tier: int = 1                         # 1=read, 2=scoped_mutation, 3=destructive, 4=boundary/system
    audit_category: str = "general"            # general | file_system | terminal | network | browser | code | media
    output_schema: dict[str, Any] = Field(default_factory=dict)

class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {}
        self._handlers: dict[str, Callable] = {}
    
    def register(self, tool_def: ToolDefinition, handler: Callable):
        self._tools[tool_def.name] = tool_def
        self._handlers[tool_def.name] = handler
    
    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)
        self._handlers.pop(name, None)

    def get_tool(self, name: str, *, settings=None, include_disabled=False) -> ToolDefinition | None:
        from .access import enabled
        return self._tools.get(name) if include_disabled or enabled(name, settings) else None

    def get(self, name: str) -> ToolDefinition | None:
        return self.get_tool(name)

    def get_handler(self, name: str) -> Callable | None:
        return self._handlers.get(name) if self.get_tool(name) else None
        
    def get_all_tools(self, *, settings=None, include_disabled=False) -> list[ToolDefinition]:
        from .access import enabled
        return [t for t in self._tools.values() if include_disabled or enabled(t.name, settings)]
        
    def generate_system_prompt(self, allowed_names: Any | None = None) -> str:
        if not self._tools:
            return "No tools are registered."

        tools = (
            [t for t in self.get_all_tools() if t.name in allowed_names]
            if allowed_names is not None
            else self.get_all_tools()
        )
        if not tools:
            return "No tools are available for this turn."

        prompt = "REGISTERED TOOLS:\n"
        for t in tools:
            param_names = [
                f"{p}{'*' if p in (t.required_parameters or []) else ''}"
                for p in (t.parameters or {}).keys()
            ]
            params_str = ", ".join(param_names) if param_names else "none"
            flags = []
            if t.is_read_only:
                flags.append("read-only")
            if not t.is_concurrency_safe:
                flags.append("serial-only")
            if t.is_destructive:
                flags.append("DESTRUCTIVE")
            if t.is_long_running:
                flags.append("long-running")
            flag_str = f" [{', '.join(flags)}]" if flags else ""
            prompt += f"- {t.name}({params_str}){flag_str}: {t.description}\n"
        return prompt

registry = ToolRegistry()