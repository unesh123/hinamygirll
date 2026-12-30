"""Request-scoped timings shared with streaming provider tasks. No prompt data."""
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import perf_counter


@dataclass
class ChatTiming:
    started: float
    sent: float | None = None
    first_content: float | None = None
    attempts: int = 0
    usage: dict[str, int] = field(default_factory=dict)

    def add_usage(self, usage: object) -> None:
        if not isinstance(usage, dict):
            return
        details = usage.get("prompt_tokens_details")
        for key, value in (
            ("inputTokens", usage.get("prompt_tokens", usage.get("input_tokens"))),
            ("outputTokens", usage.get("completion_tokens", usage.get("output_tokens"))),
            ("cachedInputTokens", details.get("cached_tokens") if isinstance(details, dict) else None),
        ):
            if type(value) is int and value >= 0:
                self.usage[key] = self.usage.get(key, 0) + value

    def attempt(self) -> None:
        if self.first_content is None:
            if self.sent is None:
                self.sent = perf_counter()
            self.attempts += 1

    def content(self) -> None:
        if self.sent is not None and self.first_content is None:
            self.first_content = perf_counter()

    def fields(self) -> dict[str, float | int]:
        if self.sent is None or self.first_content is None:
            return {}
        return {
            "beforeProviderMs": round((self.sent - self.started) * 1000, 2),
            "providerWaitMs": round((self.first_content - self.sent) * 1000, 2),
            "providerAttempts": self.attempts,
        }


chat_timing: ContextVar[ChatTiming | None] = ContextVar("chat_timing", default=None)
