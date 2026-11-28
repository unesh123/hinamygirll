from __future__ import annotations

import logging
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger("hinaa.cognitive.context_manager")


@dataclass
class CompactionSummary:
    generation: int
    created_at: str
    tokens_before: int
    tokens_after: int
    tokens_saved: int
    summary_text: str
    preserved_goals: List[str]
    preserved_files: List[str]
    preserved_commands: List[str]
    uncompressed_turns_count: int


@dataclass
class ConversationContext:
    conversation_id: str
    max_tokens: int = 128_000
    pressure_threshold: float = 0.75
    generation: int = 0
    history: List[Dict[str, Any]] = field(default_factory=list)
    compaction_history: List[CompactionSummary] = field(default_factory=list)

    @property
    def estimated_tokens(self) -> int:
        total_chars = 0
        for turn in self.history:
            total_chars += len(str(turn.get("content", turn.get("text", ""))))
            if "tool_calls" in turn:
                total_chars += len(str(turn["tool_calls"]))
        # Approx 4 chars per token
        return max(1, total_chars // 4)

    @property
    def pressure_ratio(self) -> float:
        return self.estimated_tokens / max(1, self.max_tokens)

    @property
    def needs_compaction(self) -> bool:
        return self.pressure_ratio >= self.pressure_threshold


class ContextWindowManager:
    """Manages context window budgets, token pressure monitoring, and history compaction."""

    def __init__(self, default_max_tokens: int = 128_000, pressure_threshold: float = 0.75) -> None:
        self.default_max_tokens = default_max_tokens
        self.pressure_threshold = pressure_threshold
        self._lock = threading.RLock()
        self._contexts: Dict[str, ConversationContext] = {}

    def get_or_create(self, conversation_id: str, max_tokens: Optional[int] = None) -> ConversationContext:
        with self._lock:
            if conversation_id not in self._contexts:
                self._contexts[conversation_id] = ConversationContext(
                    conversation_id=conversation_id,
                    max_tokens=max_tokens or self.default_max_tokens,
                    pressure_threshold=self.pressure_threshold,
                )
            return self._contexts[conversation_id]

    def add_turn(self, conversation_id: str, role: str, content: str, metadata: Optional[Dict[str, Any]] = None) -> ConversationContext:
        with self._lock:
            ctx = self.get_or_create(conversation_id)
            turn_record: Dict[str, Any] = {
                "role": role,
                "content": content,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            if metadata:
                turn_record.update(metadata)
            ctx.history.append(turn_record)
            return ctx

    def compact(
        self,
        conversation_id: str,
        keep_fresh_turns: int = 3,
        force: bool = False,
    ) -> Optional[CompactionSummary]:
        """Perform surgical compaction of older conversation history while preserving salient facts."""
        with self._lock:
            ctx = self.get_or_create(conversation_id)
            if not force and not ctx.needs_compaction and len(ctx.history) <= keep_fresh_turns:
                return None

            tokens_before = ctx.estimated_tokens
            if len(ctx.history) <= keep_fresh_turns:
                return None

            older_turns = ctx.history[:-keep_fresh_turns]
            fresh_turns = ctx.history[-keep_fresh_turns:]

            # Extract salient state
            goals: List[str] = []
            files_touched: List[str] = []
            commands_run: List[str] = []
            summary_points: List[str] = []

            for turn in older_turns:
                text = str(turn.get("content", turn.get("text", "")))
                role = turn.get("role", "unknown")

                # Detect user goals
                if role == "user":
                    summary_points.append(f"- User request: {text[:140]}")
                    if any(kw in text.lower() for kw in ("goal", "phase", "build", "implement", "fix")):
                        goals.append(text[:120])
                elif role in ("assistant", "agent"):
                    # Detect tool actions or resolutions
                    summary_points.append(f"- Assistant action: {text[:140]}")

                # Detect tool calls / files / commands
                if "tool_calls" in turn and isinstance(turn["tool_calls"], list):
                    for tc in turn["tool_calls"]:
                        name = tc.get("name", "")
                        args = tc.get("arguments", {})
                        if "file_path" in args or "path" in args:
                            fp = args.get("file_path") or args.get("path")
                            files_touched.append(str(fp))
                        if "command" in args:
                            commands_run.append(str(args.get("command"))[:80])

            # Deduplicate items
            goals = list(dict.fromkeys(goals))
            files_touched = list(dict.fromkeys(files_touched))
            commands_run = list(dict.fromkeys(commands_run))

            ctx.generation += 1
            gen = ctx.generation

            summary_header = f"[Context Summary Generation {gen}]"
            bullets = "\n".join(summary_points[-12:]) if summary_points else "Previous discussion baseline."
            files_section = f"\nFiles touched: {', '.join(files_touched[:10])}" if files_touched else ""
            goals_section = f"\nActive goals: {'; '.join(goals[:5])}" if goals else ""

            compacted_turn_content = f"{summary_header}\n{bullets}{files_section}{goals_section}"

            # Replace older turns with compacted summary turn
            compacted_turn = {
                "role": "system",
                "content": compacted_turn_content,
                "is_compaction_summary": True,
                "generation": gen,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

            ctx.history = [compacted_turn] + fresh_turns
            tokens_after = ctx.estimated_tokens
            tokens_saved = max(0, tokens_before - tokens_after)

            summary = CompactionSummary(
                generation=gen,
                created_at=datetime.now(timezone.utc).isoformat(),
                tokens_before=tokens_before,
                tokens_after=tokens_after,
                tokens_saved=tokens_saved,
                summary_text=compacted_turn_content,
                preserved_goals=goals,
                preserved_files=files_touched,
                preserved_commands=commands_run,
                uncompressed_turns_count=len(fresh_turns),
            )

            ctx.compaction_history.append(summary)
            logger.info(
                "Compacted context for %s: generation %d, saved %d tokens (before=%d, after=%d)",
                conversation_id,
                gen,
                tokens_saved,
                tokens_before,
                tokens_after,
            )
            return summary

    def get_telemetry(self, conversation_id: str) -> Dict[str, Any]:
        """Telemetry on context tokens, capacity, and compaction generations."""
        with self._lock:
            ctx = self.get_or_create(conversation_id)
            return {
                "conversation_id": conversation_id,
                "tokens_estimated": ctx.estimated_tokens,
                "tokens_max": ctx.max_tokens,
                "utilization_percent": min(100.0, round(ctx.pressure_ratio * 100.0, 2)),
                "needs_compaction": ctx.needs_compaction,
                "total_turns": len(ctx.history),
                "generation": ctx.generation,
                "compactions_count": len(ctx.compaction_history),
                "latest_compaction": asdict(ctx.compaction_history[-1]) if ctx.compaction_history else None,
            }


# Global singleton
_GLOBAL_CONTEXT_MANAGER: Optional[ContextWindowManager] = None
_GLOBAL_CONTEXT_LOCK = threading.Lock()


def get_context_window_manager() -> ContextWindowManager:
    global _GLOBAL_CONTEXT_MANAGER
    if _GLOBAL_CONTEXT_MANAGER is None:
        with _GLOBAL_CONTEXT_LOCK:
            if _GLOBAL_CONTEXT_MANAGER is None:
                _GLOBAL_CONTEXT_MANAGER = ContextWindowManager()
    return _GLOBAL_CONTEXT_MANAGER
