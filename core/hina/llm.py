"""Streaming client for xKiro's OpenAI-compatible /chat/completions, with tool calls.

One model per request. If xKiro refuses it, HINA says so: no silent switching.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx


class LLMError(RuntimeError):
    pass


def explain_status(status: int, body: str) -> str:
    text = body[:300]
    if status == 401:
        return "xKiro rejected the API key. Check XKIRO_API_KEY in core/.env."
    if status == 402:
        return "Your xKiro balance or plan can't cover this request."
    if status == 403:
        return f"This model isn't available on your xKiro plan. ({text})"
    if status == 404:
        return f"xKiro doesn't know that model right now. Check HINA_MODEL_FAST / HINA_MODEL_DEEP. ({text})"
    if status == 429:
        return "xKiro is rate limiting. Wait a few seconds and try again."
    if status >= 500:
        return "xKiro is temporarily down. Try again shortly."
    return f"xKiro error {status}: {text}"


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str = ""

    def parsed_args(self) -> dict[str, Any]:
        if not self.arguments.strip():
            return {}
        try:
            value = json.loads(self.arguments)
        except json.JSONDecodeError as exc:
            raise ValueError(f"bad JSON arguments: {exc}") from exc
        return value if isinstance(value, dict) else {"value": value}


@dataclass
class Completion:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    usage: dict[str, Any] | None = None


class XKiroClient:
    def __init__(self, api_key: str, base_url: str, transport: httpx.AsyncBaseTransport | None = None, timeout: float = 120.0):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._transport = transport
        self._timeout = timeout

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self._timeout, transport=self._transport)

    async def list_models(self) -> list[str]:
        async with self._client() as client:
            res = await client.get(f"{self.base_url}/models", headers={"Authorization": f"Bearer {self.api_key}"})
            if res.status_code != 200:
                raise LLMError(explain_status(res.status_code, res.text))
            data = res.json()
            return [m.get("id") for m in data.get("data", []) if m.get("id")]

    async def stream(self, model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> AsyncIterator[tuple[str, Any]]:
        """Yields ("text", str) deltas, then one ("done", Completion)."""
        if not self.api_key:
            raise LLMError("XKIRO_API_KEY is empty. Add it to core/.env.")
        if not model:
            raise LLMError("No model set. Put a model id in HINA_MODEL_FAST in core/.env.")
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        out = Completion()
        calls: dict[int, ToolCall] = {}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        async with self._client() as client:
            async with client.stream("POST", f"{self.base_url}/chat/completions", headers=headers, json=payload) as res:
                if res.status_code != 200:
                    body = (await res.aread()).decode("utf-8", "replace")
                    raise LLMError(explain_status(res.status_code, body))
                async for line in res.aiter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("error"):
                        raise LLMError(f"xKiro stream error: {json.dumps(chunk['error'])[:300]}")
                    if chunk.get("usage"):
                        out.usage = chunk["usage"]
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        piece = delta.get("content")
                        if piece:
                            out.text += piece
                            yield "text", piece
                        for tc in delta.get("tool_calls") or []:
                            idx = tc.get("index", 0)
                            call = calls.setdefault(idx, ToolCall(id=tc.get("id") or f"call_{idx}", name=""))
                            if tc.get("id"):
                                call.id = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                call.name += fn["name"]
                            if fn.get("arguments"):
                                call.arguments += fn["arguments"]
                        if choice.get("finish_reason"):
                            out.finish_reason = choice["finish_reason"]
        out.tool_calls = [calls[i] for i in sorted(calls) if calls[i].name]
        yield "done", out
