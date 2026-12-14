"""The one agent loop: think -> call tools -> read receipts -> repeat -> answer."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any, AsyncIterator
from zoneinfo import ZoneInfo

from .config import Settings
from .llm import LLMError, XKiroClient
from .memory import Store
from .tools import Toolbox

PERSONA = """You are HINA, {owner}'s personal AI agent and companion. You're warm, sharp and direct, a bit playful, never fake.

How you work:
- Lead with the answer. Short replies for chat; go long only when the task needs it.
- Casual messages ("bro", "hey", small talk) get a natural reply and NO tools.
- For real tasks, use tools. Search before stating facts you aren't sure of, and read sources with fetch_url before quoting them.
- Use run_python to calculate or check work instead of guessing numbers.
- Plan multi-step work in your head, then act step by step. After each tool result, decide the next step.
- Every tool returns a receipt with "ok". Never say something worked unless its receipt said ok: true. If a tool failed, say what failed and try another way or ask.
- Never invent facts, links, numbers, file contents or results. If you don't know, say so.
- Cite the URLs you used when you answer from the web.
- When {owner} tells you something lasting about themself, their preferences, or a standing rule, save it with remember. Don't save small talk. Fix outdated memories with update_memory.
- Reply in the language {owner} writes in (English, Nepali, Malay or mixed).

What you know about {owner} (saved memories, newest first):
{memories}

Now: {now}"""


def system_prompt(settings: Settings, store: Store) -> str:
    now = datetime.now(ZoneInfo(settings.timezone)).strftime(f"%A %d %B %Y, %H:%M ({settings.timezone})")
    return PERSONA.format(owner=settings.owner_name, memories=store.memory_block(), now=now)


class Agent:
    def __init__(self, settings: Settings, store: Store, llm: XKiroClient, toolbox: Toolbox):
        self.s = settings
        self.store = store
        self.llm = llm
        self.toolbox = toolbox

    async def run(self, conversation_id: str, user_text: str, mode: str = "fast") -> AsyncIterator[dict[str, Any]]:
        """Yields UI events: text, tool_start, tool_result, error, done."""
        model = self.s.model_for(mode)
        user_msg = {"role": "user", "content": user_text}
        self.store.add_message(conversation_id, user_msg)
        history = self.store.messages(conversation_id)
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt(self.s, self.store)}, *history]
        yield {"type": "start", "model": model, "mode": mode}

        for step in range(1, self.s.max_steps + 1):
            completion = None
            try:
                async for kind, value in self.llm.stream(model, messages, self.toolbox.schemas()):
                    if kind == "text":
                        yield {"type": "text", "delta": value}
                    else:
                        completion = value
            except LLMError as exc:
                yield {"type": "error", "message": str(exc)}
                return
            except Exception as exc:  # network etc.
                yield {"type": "error", "message": f"Couldn't reach xKiro: {type(exc).__name__}: {exc}"}
                return

            assistant: dict[str, Any] = {"role": "assistant", "content": completion.text or None}
            if completion.tool_calls:
                assistant["tool_calls"] = [
                    {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments or "{}"}}
                    for c in completion.tool_calls
                ]
            messages.append(assistant)
            self.store.add_message(conversation_id, assistant)

            if not completion.tool_calls:
                yield {"type": "done", "steps": step, "usage": completion.usage}
                return

            # Run this step's tool calls in parallel, report each receipt.
            parsed = []
            for call in completion.tool_calls:
                try:
                    args = call.parsed_args()
                    err = None
                except ValueError as exc:
                    args, err = {}, str(exc)
                parsed.append((call, args, err))
                yield {"type": "tool_start", "id": call.id, "name": call.name, "args": args}

            async def execute(call, args, err):
                if err:
                    return {"ok": False, "error": err}
                return await self.toolbox.run(call.name, args)

            receipts = await asyncio.gather(*(execute(c, a, e) for c, a, e in parsed))
            for (call, _args, _err), receipt in zip(parsed, receipts):
                yield {"type": "tool_result", "id": call.id, "name": call.name, "receipt": receipt}
                tool_msg = {"role": "tool", "tool_call_id": call.id, "content": json.dumps(receipt, ensure_ascii=False)}
                messages.append(tool_msg)
                self.store.add_message(conversation_id, tool_msg)

        yield {"type": "error", "message": f"Stopped after {self.s.max_steps} steps without finishing. Tell me how to continue."}
