"""Opt-in OpenAI Responses API LLM adapter (stateless ``store=false``).

Implements HINA's ``LLMProvider`` and ``LiveLLMProvider`` protocols over
``POST /v1/responses`` with SSE streaming, explicit token-usage extraction,
redacted HTTP error mapping (including 402 quota/credit limits), and zero
silent fallbacks.
"""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from ..errors import HinaaError, safe_error_text
from ..models import AssistantTurnPlan, CompanionId, Emotion, Language, Performance
from ..prompts.models import PromptPackage
from .base import ProviderResult

OPENAI_RESPONSES_DEFAULT_BASE_URL = "https://api.openai.com/v1"

_QUOTA_MARKERS: tuple[str, ...] = (
    "insufficient_quota",
    "credit_balance_exhausted",
    "insufficient_balance",
    "billing_hard_limit_reached",
    "payment required",
    "exceeded your current quota",
)


async def _noop_delta(_chunk: str) -> None:
    return None


class OpenAIResponsesLLMProvider:
    """Stateless OpenAI ``/v1/responses`` streaming adapter for opt-in turns."""

    id = "openai-responses"

    def __init__(
        self,
        key: str,
        model: str,
        *,
        base_url: str = OPENAI_RESPONSES_DEFAULT_BASE_URL,
        timeout_seconds: float = 90.0,
        reasoning_effort: str = "medium",
        client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        self._key = (key or "").strip()
        self._model = model
        self._base_url = (base_url or OPENAI_RESPONSES_DEFAULT_BASE_URL).strip().rstrip("/")
        self._timeout_seconds = max(5.0, float(timeout_seconds))
        normalized_effort = (reasoning_effort or "medium").strip().lower()
        self._reasoning_effort = normalized_effort if normalized_effort in {"low", "medium", "high"} else "medium"
        self._client_factory = client_factory
        self.id = "openai-responses"

    @property
    def model(self) -> str:
        return self._model

    def _responses_url(self) -> str:
        if self._base_url.endswith("/responses"):
            return self._base_url
        return f"{self._base_url}/responses"

    def _new_client(self) -> httpx.AsyncClient:
        if self._client_factory is not None:
            return self._client_factory()
        return httpx.AsyncClient(timeout=httpx.Timeout(self._timeout_seconds, connect=15.0))

    @staticmethod
    def _supports_reasoning(model: str) -> bool:
        m = (model or "").strip().lower()
        if "chat-latest" in m:
            return False
        return any(
            marker in m
            for marker in ("gpt-5", "gpt-6", "/o1", "/o3", "/o4", "o1-", "o3-", "o4-")
        ) or m in {"o1", "o3", "o4-mini"}

    @staticmethod
    def _build_payload(
        text: str,
        history: tuple[tuple[str, str], ...],
        prompt: PromptPackage | None,
        model: str,
        reasoning_effort: str = "medium",
    ) -> dict[str, Any]:
        input_items: list[dict[str, str]] = []
        instructions: str | None = None

        if prompt is not None:
            instructions = (prompt.system_instruction or "").strip() or None
            for role, content in prompt.recent_turns:
                if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
                    input_items.append({"role": role, "content": content.strip()})
            user_content = (prompt.user_contents or text or "").strip()
        else:
            instructions = "You are Hina."
            for role, content in history:
                if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
                    input_items.append({"role": role, "content": content.strip()})
            user_content = (text or "").strip()

        if user_content:
            input_items.append({"role": "user", "content": user_content})

        payload: dict[str, Any] = {
            "model": model,
            "input": input_items,
            "stream": True,
            "store": False,
        }
        if instructions:
            payload["instructions"] = instructions
        if OpenAIResponsesLLMProvider._supports_reasoning(model):
            effort = reasoning_effort if reasoning_effort in {"low", "medium", "high"} else "medium"
            payload["reasoning"] = {"effort": effort}
        return payload

    def _extract_upstream_message(self, body_text: str) -> str:
        secrets = [self._key] if self._key else []
        try:
            parsed = json.loads(body_text)
        except (TypeError, ValueError):
            return ""
        if not isinstance(parsed, dict):
            return ""
        err = parsed.get("error")
        if isinstance(err, dict):
            msg = str(err.get("message") or "").strip()
            return safe_error_text(msg, secrets)[:200] if msg else ""
        if isinstance(err, str):
            return safe_error_text(err, secrets)[:200]
        return ""

    def _raise_http_error(self, status_code: int, body_text: str) -> None:
        secrets = [self._key] if self._key else []
        redacted = safe_error_text(body_text, secrets)[:240]
        lowered = redacted.lower()
        upstream_msg = self._extract_upstream_message(body_text)

        if status_code == 402 or any(marker in lowered for marker in _QUOTA_MARKERS):
            msg = upstream_msg or (
                f"OpenAI Responses declined '{self._model}' "
                f"(HTTP {status_code} quota/billing limit)."
            )
            raise HinaaError(
                "PROVIDER_QUOTA_OR_TIER",
                msg,
                402,
                False,
                user_action_required=True,
                developer_message=redacted,
            )

        if status_code in (401, 403):
            raise HinaaError(
                "PROVIDER_KEY_INVALID",
                f"OpenAI Responses rejected the configured credential (HTTP {status_code}).",
                503,
                False,
                user_action_required=True,
                developer_message=redacted,
            )

        if status_code == 404:
            raise HinaaError(
                "MODEL_UNAVAILABLE",
                upstream_msg or f"OpenAI Responses model '{self._model}' was not found.",
                404,
                False,
                user_action_required=True,
                developer_message=redacted,
            )

        if status_code == 429:
            raise HinaaError(
                "PROVIDER_RATE_LIMIT",
                upstream_msg or "OpenAI Responses is rate limited right now.",
                429,
                True,
                developer_message=redacted,
            )

        raise HinaaError(
            "PROVIDER_UNAVAILABLE",
            upstream_msg or f"OpenAI Responses request failed (HTTP {status_code}).",
            502,
            retryable=status_code >= 500,
            developer_message=redacted,
        )

    async def create_plan(
        self,
        text: str,
        companion_id: CompanionId,
        language: Language,
        history: tuple[tuple[str, str], ...],
        prompt: PromptPackage | None = None,
    ) -> ProviderResult[AssistantTurnPlan]:
        return await self.create_live_plan(
            text,
            companion_id,
            language,
            history,
            _noop_delta,
            prompt=prompt,
        )

    async def create_live_plan(
        self,
        text: str,
        companion_id: CompanionId,
        language: Language,
        history: tuple[tuple[str, str], ...],
        emit_delta: Callable[[str], Awaitable[None]],
        prompt: PromptPackage | None = None,
    ) -> ProviderResult[AssistantTurnPlan]:
        del companion_id
        if not self._key or not self._model:
            raise HinaaError(
                "OPENAI_NOT_CONFIGURED",
                "OpenAI Responses provider requires an API key and model.",
                503,
                False,
                user_action_required=True,
            )

        started = time.perf_counter()
        payload = self._build_payload(
            text,
            history,
            prompt,
            self._model,
            reasoning_effort=self._reasoning_effort,
        )
        headers = {
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

        chunks: list[str] = []
        completed = False
        first_token_ms: int | None = None
        usage_stages: dict[str, int] = {}
        fallback_output_text = ""

        try:
            async with self._new_client() as client:
                async with client.stream(
                    "POST",
                    self._responses_url(),
                    headers=headers,
                    json=payload,
                ) as response:
                    if response.status_code >= 400:
                        raw_err = (await response.aread()).decode("utf-8", errors="replace")
                        self._raise_http_error(response.status_code, raw_err)

                    async for raw_line in response.aiter_lines():
                        line = raw_line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str:
                            continue
                        if data_str == "[DONE]":
                            break
                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError as exc:
                            raise HinaaError(
                                "MODEL_RESPONSE_INVALID",
                                "OpenAI Responses returned malformed JSON event data.",
                                502,
                                False,
                            ) from exc

                        if not isinstance(event, dict):
                            continue
                        kind = str(event.get("type") or "")

                        if kind == "response.output_text.delta":
                            delta = event.get("delta")
                            if isinstance(delta, str) and delta:
                                if first_token_ms is None:
                                    first_token_ms = int((time.perf_counter() - started) * 1000)
                                chunks.append(delta)
                                await emit_delta(delta)
                        elif kind in {"error", "response.failed", "response.incomplete"}:
                            err_payload = json.dumps(event, ensure_ascii=False)
                            redacted = safe_error_text(err_payload, [self._key])[:240]
                            lowered = redacted.lower()
                            if any(marker in lowered for marker in _QUOTA_MARKERS):
                                msg = (
                                    "OpenAI Responses declined request: quota/billing limit."
                                )
                                raise HinaaError(
                                    "PROVIDER_QUOTA_OR_TIER",
                                    msg,
                                    402,
                                    False,
                                    user_action_required=True,
                                    developer_message=redacted,
                                )
                            raise HinaaError(
                                "MODEL_RESPONSE_INVALID",
                                f"OpenAI Responses did not complete ({kind}).",
                                502,
                                False,
                                developer_message=redacted,
                            )
                        elif kind == "response.completed":
                            completed = True
                            resp_obj = event.get("response")
                            if isinstance(resp_obj, dict):
                                out_txt = resp_obj.get("output_text")
                                if isinstance(out_txt, str) and out_txt.strip():
                                    fallback_output_text = out_txt
                                usage = resp_obj.get("usage")
                                if isinstance(usage, dict):
                                    for src_key, dst_key in (
                                        ("input_tokens", "usage_input_tokens"),
                                        ("output_tokens", "usage_output_tokens"),
                                        ("total_tokens", "usage_total_tokens"),
                                    ):
                                        val = usage.get(src_key)
                                        if isinstance(val, int) and val >= 0:
                                            usage_stages[dst_key] = val
                            break
        except HinaaError:
            raise
        except httpx.TimeoutException as exc:
            raise HinaaError(
                "PROVIDER_UNAVAILABLE",
                "OpenAI Responses timed out while streaming.",
                504,
                True,
                developer_message=safe_error_text(exc, [self._key])[:240],
            ) from exc
        except httpx.HTTPError as exc:
            raise HinaaError(
                "PROVIDER_UNAVAILABLE",
                "OpenAI Responses transport request failed.",
                503,
                True,
                developer_message=safe_error_text(exc, [self._key])[:240],
            ) from exc

        if not completed:
            raise HinaaError(
                "MODEL_RESPONSE_INVALID",
                "OpenAI Responses stream ended without a completion event.",
                502,
                False,
            )

        display_text = "".join(chunks).strip() or fallback_output_text.strip()
        if not display_text:
            raise HinaaError(
                "MODEL_RESPONSE_INVALID",
                "OpenAI Responses completed with empty output text.",
                502,
                False,
            )

        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        stages: dict[str, int] = dict(usage_stages)
        stages["complete"] = latency_ms
        if first_token_ms is not None:
            stages["first_token"] = first_token_ms

        plan = AssistantTurnPlan(
            spokenText=display_text[:50000],
            displayText=display_text[:150000],
            language=language,
            emotion=Emotion(primary="neutral", intensity=0.35, valence=0.2, arousal=0.3),
            performance=Performance(
                facePreset="soft_smile",
                gesture="explain",
                gazeTarget="camera",
                headMotion="subtle",
                blinkRate=0.35,
            ),
            beats=[],
            memoryCandidates=[],
            toolRequests=[],
            requestedProvider="openai-responses",
            requestedModel=self._model,
            resolvedProvider="openai-responses",
            resolvedModel=self._model,
            fallback=False,
            latencyMs=latency_ms,
        )
        return ProviderResult(
            value=plan,
            provider=f"openai-responses:{self._model}",
            latency_ms=latency_ms,
            stages=stages,
        )

    @staticmethod
    def _convert_tools(tool_schemas: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        for schema in tool_schemas or []:
            if not isinstance(schema, dict):
                continue
            if schema.get("type") == "function" and isinstance(schema.get("function"), dict):
                fn = schema["function"]
                name = str(fn.get("name") or "").strip()
                if not name:
                    continue
                tools.append({
                    "type": "function",
                    "name": name,
                    "description": str(fn.get("description") or "")[:300],
                    "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
                })
            elif schema.get("type") == "function" and schema.get("name"):
                tools.append(dict(schema))
        return tools

    @staticmethod
    def _build_agentic_input(
        *,
        user_prompt: str,
        images: list[tuple[str, bytes]] | None = None,
        messages: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        img_parts: list[dict[str, Any]] = []
        for mime_type, raw_bytes in (images or [])[:8]:
            if raw_bytes:
                b64 = base64.b64encode(raw_bytes).decode("ascii")
                img_parts.append({
                    "type": "input_image",
                    "image_url": f"data:{mime_type or 'image/jpeg'};base64,{b64}",
                })

        if not messages:
            if img_parts:
                return [{"role": "user", "content": [{"type": "input_text", "text": user_prompt}, *img_parts]}]
            return [{"role": "user", "content": user_prompt}]

        input_items: list[dict[str, Any]] = []
        last_user_idx = -1
        for m in messages:
            role = str(m.get("role") or "")
            if role == "user":
                content = m.get("content")
                if isinstance(content, list):
                    converted: list[dict[str, Any]] = []
                    for part in content:
                        if not isinstance(part, dict):
                            continue
                        if part.get("type") in {"text", "input_text"}:
                            converted.append({"type": "input_text", "text": str(part.get("text") or "")})
                        elif part.get("type") in {"image_url", "input_image"}:
                            iu = part.get("image_url")
                            url = iu.get("url") if isinstance(iu, dict) else iu
                            if isinstance(url, str) and url:
                                converted.append({"type": "input_image", "image_url": url})
                    input_items.append({"role": "user", "content": converted or [{"type": "input_text", "text": ""}]})
                else:
                    input_items.append({"role": "user", "content": str(content or "")})
                last_user_idx = len(input_items) - 1
            elif role == "assistant":
                content = m.get("content")
                if isinstance(content, str) and content.strip():
                    input_items.append({"role": "assistant", "content": content})
                for idx_tc, tc in enumerate(m.get("tool_calls") or []):
                    if not isinstance(tc, dict):
                        continue
                    fn = tc.get("function") or {}
                    tname = str(fn.get("name") or "").strip()
                    if not tname:
                        continue
                    raw_args = fn.get("arguments")
                    args_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args or {}, ensure_ascii=False)
                    input_items.append({
                        "type": "function_call",
                        "call_id": str(tc.get("id") or f"call_{len(input_items)}_{idx_tc}"),
                        "name": tname,
                        "arguments": args_str,
                    })
            elif role == "tool":
                input_items.append({
                    "type": "function_call_output",
                    "call_id": str(m.get("tool_call_id") or f"call_{len(input_items)}"),
                    "output": str(m.get("content") or ""),
                })

        if img_parts:
            if last_user_idx >= 0:
                target = input_items[last_user_idx]
                c = target.get("content")
                if isinstance(c, list):
                    c.extend(img_parts)
                else:
                    target["content"] = [{"type": "input_text", "text": str(c or "")}, *img_parts]
            else:
                input_items.append({
                    "role": "user",
                    "content": [{"type": "input_text", "text": "Inspect the attached visual preview carefully."}, *img_parts],
                })
        return input_items

    async def complete_raw_agentic(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 8192,
        images: list[tuple[str, bytes]] | None = None,
        tool_schemas: list[dict[str, Any]] | None = None,
        messages: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto",
    ) -> str:
        """Native agentic completion over OpenAI `/v1/responses` with function tools and medium reasoning."""
        if not self._key or not self._model:
            raise HinaaError(
                "OPENAI_NOT_CONFIGURED",
                "OpenAI Responses provider requires an API key and model.",
                503,
                False,
                user_action_required=True,
            )

        tools_payload = self._convert_tools(tool_schemas)
        input_items = self._build_agentic_input(
            user_prompt=user_prompt,
            images=images,
            messages=messages,
        )
        payload: dict[str, Any] = {
            "model": self._model,
            "input": input_items,
            "instructions": (system_prompt or "You are Hina.").strip(),
            "max_output_tokens": max(256, int(max_tokens or 8192)),
            "stream": True,
            "store": False,
        }
        if tools_payload:
            payload["tools"] = tools_payload
            payload["tool_choice"] = tool_choice if tool_choice in {"auto", "required", "none"} else "auto"
        if self._supports_reasoning(self._model):
            payload["reasoning"] = {"effort": self._reasoning_effort}

        headers = {
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        text_chunks: list[str] = []
        fallback_text = ""
        function_calls: list[dict[str, Any]] = []
        seen_call_ids: set[str] = set()
        completed = False

        def _collect_output_item(item: Any) -> None:
            nonlocal fallback_text
            if not isinstance(item, dict):
                return
            itype = str(item.get("type") or "")
            if itype == "function_call":
                cid = str(item.get("call_id") or item.get("id") or f"call_{len(function_calls)}")
                tname = str(item.get("name") or "").strip()
                if not tname or cid in seen_call_ids:
                    return
                seen_call_ids.add(cid)
                function_calls.append({"name": tname, "arguments": item.get("arguments")})
            elif itype == "message":
                for part in item.get("content") or []:
                    if isinstance(part, dict) and part.get("type") in {"output_text", "text"}:
                        txt = part.get("text")
                        if isinstance(txt, str) and txt:
                            fallback_text = f"{fallback_text}{txt}"

        try:
            async with self._new_client() as client:
                async with client.stream(
                    "POST",
                    self._responses_url(),
                    headers=headers,
                    json=payload,
                ) as response:
                    if response.status_code >= 400:
                        raw_err = (await response.aread()).decode("utf-8", errors="replace")
                        self._raise_http_error(response.status_code, raw_err)

                    async for raw_line in response.aiter_lines():
                        line = raw_line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str:
                            continue
                        if data_str == "[DONE]":
                            break
                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError as exc:
                            raise HinaaError(
                                "MODEL_RESPONSE_INVALID",
                                "OpenAI Responses returned malformed JSON event data.",
                                502,
                                False,
                            ) from exc
                        if not isinstance(event, dict):
                            continue
                        kind = str(event.get("type") or "")
                        if kind == "response.output_text.delta":
                            delta = event.get("delta")
                            if isinstance(delta, str) and delta:
                                text_chunks.append(delta)
                        elif kind == "response.output_item.done":
                            _collect_output_item(event.get("item"))
                        elif kind in {"error", "response.failed", "response.incomplete"}:
                            err_payload = json.dumps(event, ensure_ascii=False)
                            redacted = safe_error_text(err_payload, [self._key])[:240]
                            if any(marker in redacted.lower() for marker in _QUOTA_MARKERS):
                                raise HinaaError(
                                    "PROVIDER_QUOTA_OR_TIER",
                                    "OpenAI Responses declined request: quota/billing limit.",
                                    402,
                                    False,
                                    user_action_required=True,
                                    developer_message=redacted,
                                )
                            raise HinaaError(
                                "MODEL_RESPONSE_INVALID",
                                f"OpenAI Responses did not complete ({kind}).",
                                502,
                                False,
                                developer_message=redacted,
                            )
                        elif kind == "response.completed":
                            completed = True
                            resp_obj = event.get("response")
                            if isinstance(resp_obj, dict):
                                out_txt = resp_obj.get("output_text")
                                if isinstance(out_txt, str) and out_txt.strip() and not fallback_text:
                                    fallback_text = out_txt
                                for out_item in resp_obj.get("output") or []:
                                    _collect_output_item(out_item)
                            break
        except HinaaError:
            raise
        except httpx.TimeoutException as exc:
            raise HinaaError(
                "PROVIDER_UNAVAILABLE",
                "OpenAI Responses timed out while streaming.",
                504,
                True,
                developer_message=safe_error_text(exc, [self._key])[:240],
            ) from exc
        except httpx.HTTPError as exc:
            raise HinaaError(
                "PROVIDER_UNAVAILABLE",
                "OpenAI Responses transport request failed.",
                503,
                True,
                developer_message=safe_error_text(exc, [self._key])[:240],
            ) from exc

        if not completed and not text_chunks and not function_calls:
            raise HinaaError(
                "MODEL_RESPONSE_INVALID",
                "OpenAI Responses stream ended without a completion event.",
                502,
                False,
            )

        if function_calls:
            normalized: list[dict[str, Any]] = []
            for fc in function_calls[:6]:
                tname = fc["name"]
                raw_args = fc.get("arguments")
                parsed_args: dict[str, Any] = {}
                if isinstance(raw_args, dict):
                    parsed_args = raw_args
                elif isinstance(raw_args, str) and raw_args.strip():
                    try:
                        cand = json.loads(raw_args)
                        if isinstance(cand, dict):
                            parsed_args = cand
                    except Exception:
                        return json.dumps({
                            "action": "_parse_error",
                            "error": f"Truncated JSON arguments for native tool '{tname}'. Retry concisely.",
                        })
                normalized.append({"tool": tname, "arguments": parsed_args})
            rationale = ("".join(text_chunks).strip() or "Native Responses tool call")[:240]
            if len(normalized) == 1:
                return json.dumps({
                    "action": "call_tool",
                    "tool": normalized[0]["tool"],
                    "arguments": normalized[0]["arguments"],
                    "rationale": rationale,
                }, ensure_ascii=False)
            return json.dumps({
                "action": "call_tools",
                "calls": normalized,
                "rationale": rationale,
            }, ensure_ascii=False)

        return ("".join(text_chunks).strip() or fallback_text.strip())
