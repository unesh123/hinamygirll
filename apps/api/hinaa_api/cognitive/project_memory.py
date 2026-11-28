from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

logger = logging.getLogger("hinaa.cognitive.project_memory")

MemoryCategory = Literal[
    "architecture",
    "convention",
    "decision",
    "preference",
    "fact",
    "security",
    "workflow",
]


@dataclass
class ProjectMemoryItem:
    id: str
    category: MemoryCategory
    title: str
    content: str
    tags: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    pinned: bool = False


class ProjectMemoryStore:
    """Persistent project memory store backed by `.hina/memory/` on disk."""

    def __init__(self, workspace_root: Optional[str] = None) -> None:
        self.workspace_root = Path(workspace_root or os.getcwd()).resolve()
        self.memory_dir = self.workspace_root / ".hina" / "memory"
        self._lock = threading.RLock()
        self._items: Dict[str, ProjectMemoryItem] = {}
        self._load_from_disk()

    def _load_from_disk(self) -> None:
        with self._lock:
            self.memory_dir.mkdir(parents=True, exist_ok=True)
            self._items.clear()
            for fpath in self.memory_dir.glob("*.json"):
                try:
                    data = json.loads(fpath.read_text(encoding="utf-8"))
                    item = ProjectMemoryItem(**data)
                    self._items[item.id] = item
                except Exception as exc:
                    logger.warning("Failed to parse project memory file %s: %s", fpath, exc)

    def _save_item_to_disk(self, item: ProjectMemoryItem) -> None:
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        fpath = self.memory_dir / f"{item.id}.json"
        fpath.write_text(json.dumps(asdict(item), indent=2), encoding="utf-8")

    def add_item(
        self,
        category: MemoryCategory,
        title: str,
        content: str,
        tags: Optional[List[str]] = None,
        pinned: bool = False,
    ) -> ProjectMemoryItem:
        with self._lock:
            item_id = f"mem_{uuid.uuid4().hex[:12]}"
            item = ProjectMemoryItem(
                id=item_id,
                category=category,
                title=title.strip(),
                content=content.strip(),
                tags=tags or [],
                pinned=pinned,
            )
            self._items[item.id] = item
            self._save_item_to_disk(item)
            logger.info("Added project memory [%s] %s (%s)", item.category, item.title, item.id)
            return item

    def get_item(self, item_id: str) -> Optional[ProjectMemoryItem]:
        with self._lock:
            return self._items.get(item_id)

    def update_item(
        self,
        item_id: str,
        title: Optional[str] = None,
        content: Optional[str] = None,
        category: Optional[MemoryCategory] = None,
        tags: Optional[List[str]] = None,
        pinned: Optional[bool] = None,
    ) -> Optional[ProjectMemoryItem]:
        with self._lock:
            item = self._items.get(item_id)
            if not item:
                return None
            if title is not None:
                item.title = title.strip()
            if content is not None:
                item.content = content.strip()
            if category is not None:
                item.category = category
            if tags is not None:
                item.tags = tags
            if pinned is not None:
                item.pinned = pinned
            item.updated_at = datetime.now(timezone.utc).isoformat()
            self._save_item_to_disk(item)
            return item

    def delete_item(self, item_id: str) -> bool:
        with self._lock:
            if item_id in self._items:
                del self._items[item_id]
                fpath = self.memory_dir / f"{item_id}.json"
                if fpath.exists():
                    fpath.unlink()
                logger.info("Deleted project memory %s", item_id)
                return True
            return False

    def list_items(
        self,
        category: Optional[MemoryCategory] = None,
        tag: Optional[str] = None,
    ) -> List[ProjectMemoryItem]:
        with self._lock:
            results = list(self._items.values())
            if category:
                results = [it for it in results if it.category == category]
            if tag:
                results = [it for it in results if tag.lower() in [t.lower() for t in it.tags]]
            # Sort: pinned first, then by updated_at descending
            results.sort(key=lambda x: (not x.pinned, x.updated_at), reverse=False)
            return results

    def search(self, query: str, limit: int = 10) -> List[ProjectMemoryItem]:
        """Keyword relevance search across titles, content, and tags."""
        with self._lock:
            if not query.strip():
                return self.list_items()[:limit]

            query_tokens = [tok.lower() for tok in query.split() if tok.strip()]
            scored: List[tuple[int, ProjectMemoryItem]] = []

            for item in self._items.values():
                score = 0
                title_lower = item.title.lower()
                content_lower = item.content.lower()
                tags_lower = [t.lower() for t in item.tags]

                for tok in query_tokens:
                    if tok in title_lower:
                        score += 5
                    if tok in tags_lower:
                        score += 3
                    if tok in content_lower:
                        score += 1

                if score > 0 or item.pinned:
                    if item.pinned:
                        score += 10
                    scored.append((score, item))

            scored.sort(key=lambda s: s[0], reverse=True)
            return [it for _, it in scored[:limit]]

    def compile_prompt_block(self, query: Optional[str] = None, max_items: int = 5) -> str:
        """Compile relevant project memory items into a structured prompt block."""
        items = self.search(query or "", limit=max_items) if query else self.list_items()[:max_items]
        if not items:
            return ""

        lines = ["<project_knowledge>"]
        for item in items:
            tag_str = f" [{', '.join(item.tags)}]" if item.tags else ""
            lines.append(f"<{item.category} title=\"{item.title}\"{tag_str}>")
            lines.append(item.content)
            lines.append(f"</{item.category}>")
        lines.append("</project_knowledge>")
        return "\n".join(lines)


# Singleton
_GLOBAL_PROJECT_MEMORY: Optional[ProjectMemoryStore] = None
_GLOBAL_MEMORY_LOCK = threading.RLock()


def get_project_memory_store(workspace_root: Optional[str] = None) -> ProjectMemoryStore:
    global _GLOBAL_PROJECT_MEMORY
    if _GLOBAL_PROJECT_MEMORY is None:
        with _GLOBAL_MEMORY_LOCK:
            if _GLOBAL_PROJECT_MEMORY is None:
                _GLOBAL_PROJECT_MEMORY = ProjectMemoryStore(workspace_root)
    return _GLOBAL_PROJECT_MEMORY
