"""Bounded local directory observation for the autonomous chat loop."""

from pathlib import Path
from pydantic import BaseModel
from .registry import registry, ToolDefinition
from .browser_automation import resolve_tool_file
from ..errors import HinaaError


class ListFilesParams(BaseModel):
    file_path: str


async def workspace_list_files(params: ListFilesParams):
    root = resolve_tool_file(params.file_path)
    if not root.is_dir():
        raise HinaaError("NOT_DIRECTORY", "Requested path is not a directory.", 422)
    entries = sorted(root.iterdir(), key=lambda item: item.name.casefold())
    visible = [item for item in entries if not item.name.startswith(".")]
    return {
        "directory": str(root),
        "files": [{"name": p.name, "isDirectory": p.is_dir()} for p in visible[:500]],
        "truncated": len(visible) > 500,
    }


registry.register(
    ToolDefinition(
        name="workspace_list_files",
        display_name="List workspace files",
        description="List up to 500 visible entries in a workspace directory.",
        parameters={"file_path": {"type": "string"}},
        required_parameters=["file_path"],
        is_read_only=True,
        risk_level="low",
        risk_tier=1,
    ),
    workspace_list_files,
)


class ToolSearchParams(BaseModel):
    query: str


_STOP = frozenset(
    "the a an and or of to for in on at by with from into about this that these those it its is are be "
    "can could would should will please me my i you your we our hina need want make do does using use "
    "tool tools some any all new".split()
)


def _terms(text: str) -> list[str]:
    import re

    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1 and w not in _STOP]


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def _hit(term: str, tokens: set[str]) -> bool:
    # "videos" finds "video" and "rendering" finds "render", but "compose" does not find "computer".
    stem = _stem(term)
    return term in tokens or any(_stem(t) == stem for t in tokens)


def tool_score(tool, terms: list[str]) -> int:
    name = set(_terms(tool.name.replace("_", " ").replace(".", " ")))
    label = set(_terms(tool.display_name))
    aliases = set(_terms(" ".join(tool.voice_aliases)))
    desc = set(_terms(tool.description))
    score = 0
    for term in terms:
        score += 6 if _hit(term, name) else 3 if _hit(term, label) else 2 if _hit(term, aliases) else 1 if _hit(term, desc) else 0
    return score


async def agent_tool_search(params: ToolSearchParams):
    """Best matching tools first: a word in the tool's name counts most, its description least."""
    terms = _terms(params.query)
    scored = sorted(
        ((tool_score(tool, terms), tool) for tool in registry.get_all_tools()),
        key=lambda pair: (-pair[0], pair[1].name),
    )
    matches = [tool for score, tool in scored if score > 0]
    return {
        "tools": [tool.model_dump(exclude={"voice_aliases"}) for tool in matches[:8]],
        "truncated": len(matches) > 8,
    }


registry.register(
    ToolDefinition(
        name="agent_tool_search",
        display_name="Find a tool",
        description="Find registered capabilities and their parameter schemas by a few keywords (e.g. 'github pull request', 'render video', 'run python'). Read metadata only; does not execute the tools.",
        parameters={"query": {"type": "string"}},
        required_parameters=["query"],
        is_read_only=True,
        risk_level="low",
        risk_tier=1,
    ),
    agent_tool_search,
)
