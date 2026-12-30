"""Stage 2 canonical SSE chat & agentic event protocol router (/api/v1/chat).

Wraps `ConversationService.stream_turn` without creating a parallel AI engine:
every turn executes through the single primary engine and emits canonical SSE
frames (`id`, `event`, `data`) with `Last-Event-ID` cursor replay.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from ..errors import HinaaError
from ..models import Language, TurnRequest
from ..routing_policy import (
    get_approved_fallback_models,
    is_adaptionlabs_approved_model,
    is_databricks_approved_model,
    is_denylisted_model,
    is_hard_denylisted_model,
    is_xkiro_blocked_model,
    resolve_primary_config,
    resolve_user_facing_primary,
)

logger = logging.getLogger(__name__)

from ..depth_profiles import DepthTier

_DEPTH_TO_EFFORT: dict[str, Literal["low", "medium", "high"]] = {
    "fast": "low",
    "balanced": "medium",
    "deep": "high",
    "ultra": "high",
    "max": "high",
    "persistent": "high",
}

_VERIFY_TOOL_NAMES = {
    "workspace_verify_html",
    "workspace_verify_url",
    "editkit_qc",
}

_MOTION_TOOL_NAMES = {
    "remotion_plan_shots",
    "remotion_render_video",
    "animate_keyframe_motion",
    "render_code_animation",
    "create_motion_video",
}

_TERMINAL_TYPES = {"run.completed", "run.partial", "run.failed", "run.cancelled"}
_MAX_RUN_BUFFERS = 150
_MAX_EVENTS_PER_RUN = 2000


class ChatV2Attachment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    assetId: str | None = Field(
        default=None, validation_alias=AliasChoices("assetId", "asset_id")
    )
    name: str | None = None
    kind: str | None = None
    mime: str | None = Field(default=None, validation_alias=AliasChoices("mime", "mimeType"))
    url: str | None = None
    previewUrl: str | None = None
    size: int | None = None
    duration: float | None = None


class ChatV2Request(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    message: str = Field(
        default="",
        validation_alias=AliasChoices("message", "text", "prompt", "brief"),
    )
    conversationId: str | None = Field(
        default=None,
        validation_alias=AliasChoices("conversationId", "convId"),
    )
    sessionId: str | None = None
    model: str | None = Field(
        default=None,
        validation_alias=AliasChoices("model", "brainModel"),
    )
    providerMode: str | None = None
    depth: DepthTier = "balanced"
    reasoningEffort: Literal["low", "medium", "high"] | None = Field(
        default=None,
        validation_alias=AliasChoices("reasoningEffort", "reasoning_effort"),
    )
    attachments: list[ChatV2Attachment] = Field(default_factory=list)
    attachmentIds: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("attachmentIds", "attachment_ids"),
    )
    history: list[dict[str, Any]] | None = None
    personaMode: str | None = None
    language: Language = "mixed"
    allowFallback: bool | None = None
    agenticMode: bool | None = None
    activeAgentRunId: str | None = None
    runId: str | None = None
    routeHint: str | None = None


class RunSteerBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message: str = Field(default="", validation_alias=AliasChoices("message", "direction"))


def make_stage2_event(
    *,
    run_id: str,
    seq: int,
    event_type: str,
    payload: dict[str, Any],
    step_id: str | None = None,
    parent_id: str | None = None,
    ts: int | None = None,
) -> dict[str, Any]:
    """Build canonical Stage 2 SSE envelope."""
    ev: dict[str, Any] = {
        "id": f"{run_id}:{seq}",
        "runId": run_id,
        "seq": seq,
        "ts": ts if ts is not None else int(time.time() * 1000),
        "type": event_type,
        "payload": payload,
    }
    if step_id is not None:
        ev["stepId"] = step_id
    if parent_id is not None:
        ev["parentId"] = parent_id
    return ev


def format_sse_frame(ev: dict[str, Any]) -> bytes:
    """Serialize envelope to standard SSE frame with id, event, and data."""
    seq = int(ev.get("seq") or 0)
    ev_type = str(ev.get("type") or "message")
    body = json.dumps(ev, ensure_ascii=False)
    return f"id: {seq}\nevent: {ev_type}\ndata: {body}\n\n".encode("utf-8")


@dataclass
class _RunBuffer:
    run_id: str
    next_seq: int = 1
    events: list[dict[str, Any]] = field(default_factory=list)
    subscribers: set[asyncio.Queue[dict[str, Any] | None]] = field(default_factory=set)
    closed: bool = False
    paused: bool = False
    resume_event: asyncio.Event = field(default_factory=asyncio.Event)
    producer_task: asyncio.Task[Any] | None = None

    def __post_init__(self) -> None:
        self.resume_event.set()

    def publish(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        step_id: str | None = None,
        parent_id: str | None = None,
    ) -> dict[str, Any]:
        ev = make_stage2_event(
            run_id=self.run_id,
            seq=self.next_seq,
            event_type=event_type,
            payload=payload,
            step_id=step_id,
            parent_id=parent_id,
        )
        self.next_seq += 1
        self.events.append(ev)
        if len(self.events) > _MAX_EVENTS_PER_RUN:
            del self.events[: len(self.events) - _MAX_EVENTS_PER_RUN]
        for sub_q in list(self.subscribers):
            sub_q.put_nowait(ev)
        return ev

    def attach_subscriber(self, after_seq: int) -> tuple[list[dict[str, Any]], asyncio.Queue[dict[str, Any] | None]]:
        replay = [ev for ev in self.events if int(ev.get("seq") or 0) > after_seq]
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        if not self.closed:
            self.subscribers.add(q)
        return replay, q

    def detach_subscriber(self, q: asyncio.Queue[dict[str, Any] | None]) -> None:
        self.subscribers.discard(q)

    def pause(self) -> None:
        if self.closed or self.paused:
            return
        self.paused = True
        self.resume_event.clear()
        self.publish("run.paused", {"runId": self.run_id})

    def resume(self) -> None:
        if self.closed or not self.paused:
            return
        self.paused = False
        self.resume_event.set()
        self.publish("run.resumed", {"runId": self.run_id})

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.paused = False
        self.resume_event.set()
        for sub_q in list(self.subscribers):
            sub_q.put_nowait(None)


_RUN_BUFFERS: OrderedDict[str, _RunBuffer] = OrderedDict()


def get_run_buffer(run_id: str) -> _RunBuffer | None:
    return _RUN_BUFFERS.get(run_id)


def _allocate_run_buffer(run_id: str) -> _RunBuffer:
    while len(_RUN_BUFFERS) >= _MAX_RUN_BUFFERS:
        closed_key = next((k for k, v in _RUN_BUFFERS.items() if v.closed), None)
        if closed_key is not None:
            _RUN_BUFFERS.pop(closed_key, None)
        else:
            _RUN_BUFFERS.popitem(last=False)
    buf = _RunBuffer(run_id=run_id)
    _RUN_BUFFERS[run_id] = buf
    return buf


def _parse_after_seq(request: Request, after_query: int | None) -> int:
    if after_query is not None and after_query >= 0:
        return after_query
    raw_hdr = (request.headers.get("Last-Event-ID") or "").strip()
    if raw_hdr:
        try:
            return max(0, int(raw_hdr))
        except ValueError:
            return 0
    return 0


def _count_diff_lines(diff_text: str) -> tuple[int, int]:
    adds = 0
    dels = 0
    for line in (diff_text or "").splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            adds += 1
        elif line.startswith("-"):
            dels += 1
    return adds, dels


def _extract_verify_checks(data: dict[str, Any]) -> list[dict[str, Any]]:
    raw_checks = data.get("checks")
    if isinstance(raw_checks, list):
        return [
            {
                "name": str(c.get("name") or "check"),
                "ok": bool(c.get("ok")),
                "value": c.get("value"),
                "expected": c.get("expected"),
            }
            for c in raw_checks
            if isinstance(c, dict)
        ]
    checks: list[dict[str, Any]] = []
    if "hasVisualRender" in data:
        checks.append({
            "name": "visualRender",
            "ok": bool(data.get("hasVisualRender")),
            "value": data.get("hasVisualRender"),
            "expected": True,
        })
    if "horizontalOverflow" in data:
        checks.append({
            "name": "horizontalOverflow",
            "ok": data.get("horizontalOverflow") is False,
            "value": data.get("horizontalOverflow"),
            "expected": False,
        })
    if "brokenImageCount" in data:
        broken = int(data.get("brokenImageCount") or 0)
        checks.append({
            "name": "brokenImages",
            "ok": broken == 0,
            "value": broken,
            "expected": 0,
        })
    return checks


class Stage2AdapterState:
    """Stateful translator mapping internal HINA NDJSON events to Stage 2 SSE events."""

    def __init__(
        self,
        *,
        run_id: str,
        requested_model: str,
        requested_provider: str,
        reasoning_effort: Literal["low", "medium", "high"],
        title: str,
        approved_models: set[str] | None = None,
    ) -> None:
        self.run_id = run_id
        self.requested_model = requested_model
        self.resolved_model = requested_model
        self.resolved_provider = requested_provider
        self.reasoning_effort = reasoning_effort
        self.title = title
        self.approved_models = approved_models or set()
        self.start_monotonic = time.monotonic()
        self.last_phase: str | None = None
        self.thinking_started_at: float | None = None
        self.active_step_id: str | None = None
        self.step_started_at: float | None = None
        self.plan_items: list[dict[str, Any]] = []
        self.active_tool_plan_id: str | None = None
        self.tool_plan_queues: dict[str, list[str]] = {}
        self.tool_seq = 0
        self.seen_artifacts: dict[str, int] = {}
        self.terminal_emitted = False

    def _is_unapproved_model(self, model_id: str) -> bool:
        if not model_id:
            return False
        if is_hard_denylisted_model(model_id):
            return True
        if self.resolved_provider in {"adaptionlabs", "databricks"}:
            return False
        if (
            self.resolved_provider == "xkiro"
            and not is_xkiro_blocked_model(model_id)
            and not is_denylisted_model(model_id)
        ):
            return False
        if is_denylisted_model(model_id):
            return True
        if self.approved_models and model_id not in self.approved_models:
            return True
        return False

    def _emit_phase(self, out: list[tuple[str, dict[str, Any], str | None]], phase: str) -> None:
        if phase == self.last_phase:
            return
        self.last_phase = phase
        out.append(("run.status", {"phase": phase}, self.active_step_id))

    def adapt(self, ndjson_type: str, data: dict[str, Any]) -> list[tuple[str, dict[str, Any], str | None]]:
        """Translate one internal NDJSON event into zero or more (event_type, payload, step_id) tuples."""
        out: list[tuple[str, dict[str, Any], str | None]] = []

        # Direct canonical Stage 2 pass-through if already shaped by inner layers.
        if ndjson_type in {
            "inspect.result",
            "critique.result",
            "repair.round",
            "ledger.claim",
            "plan.set",
            "plan.update",
            "approval.resolved",
            "run.paused",
            "run.resumed",
            "fallback.used",
            "tool.output.delta",
        }:
            out.append((ndjson_type, data, self.active_step_id))
            return out

        if ndjson_type == "thinking":
            self._emit_phase(out, "understanding")
            return out

        if ndjson_type == "run.started":
            prov = str(data.get("providerMode") or data.get("provider") or self.resolved_provider)
            mod = str(data.get("brainModel") or data.get("model") or self.resolved_model)
            self.resolved_provider = prov
            self.resolved_model = mod
            is_unapproved = self._is_unapproved_model(mod)
            is_lite = False if prov in {"adaptionlabs", "databricks"} else is_denylisted_model(mod)
            out.append((
                "run.started",
                {
                    "model": mod,
                    "provider": prov,
                    "reasoningEffort": self.reasoning_effort,
                    "title": str(data.get("title") or self.title),
                    "lite": is_lite,
                    "unapproved": is_unapproved,
                },
                None,
            ))
            self._emit_phase(out, "understanding")
            return out

        if ndjson_type in {"planning.started", "agentic.started"}:
            self._emit_phase(out, "planning")
            if ndjson_type == "agentic.started" and not self.plan_items:
                item = {"id": "step-plan", "title": "Analyze & plan execution", "status": "in_progress"}
                self.plan_items = [item]
                out.append(("plan.set", {"items": [dict(item)]}, None))
            return out

        if ndjson_type in {"agent.specialist.started", "agent.specialist.progress", "agent.specialist.finished"}:
            out.append((ndjson_type, data, self.active_step_id))
            return out

        if ndjson_type == "agent.step.started":
            step_num = int(data.get("step") or 1)
            self.active_step_id = f"step-{step_num}"
            self.step_started_at = time.monotonic()
            out.append((
                "step.started",
                {
                    "title": str(data.get("title") or f"Step {step_num}"),
                    "step": step_num,
                    "maxSteps": data.get("maxSteps"),
                },
                self.active_step_id,
            ))
            return out

        if ndjson_type == "agent.step.completed":
            dur = data.get("durationMs")
            if dur is None and self.step_started_at is not None:
                dur = int((time.monotonic() - self.step_started_at) * 1000)
            out.append((
                "step.finished",
                {
                    "status": str(data.get("status") or "completed"),
                    "durationMs": int(dur or 0),
                    "step": data.get("step"),
                },
                self.active_step_id,
            ))
            self.active_step_id = None
            return out

        if ndjson_type == "thought.delta":
            if self.thinking_started_at is None:
                self.thinking_started_at = time.monotonic()
            txt = str(data.get("text") or "")
            if txt:
                kind = "summary" if (data.get("kind") == "summary" or data.get("source") == "provider") else "narration"
                out.append(("thinking.delta", {"text": txt, "kind": kind}, self.active_step_id))
            return out

        if ndjson_type == "thought.done":
            dur = data.get("durationMs")
            if dur is None:
                dur = int((time.monotonic() - (self.thinking_started_at or self.start_monotonic)) * 1000)
            self.thinking_started_at = None
            out.append((
                "thinking.done",
                {"durationMs": int(dur), "summary": data.get("summary")},
                self.active_step_id,
            ))
            return out

        if ndjson_type == "planning.completed":
            for it in self.plan_items:
                if it.get("id") == "step-plan" and it.get("status") == "in_progress":
                    it["status"] = "done"
                    out.append(("plan.update", {"id": "step-plan", "status": "done"}, self.active_step_id))
            return out

        if ndjson_type in {"tool.proposed", "tool.started"}:
            tool_name = str(data.get("toolName") or data.get("tool") or data.get("name") or "tool")
            label = str(data.get("label") or tool_name)
            target = str(data.get("target") or "")
            args_preview = target or str(data.get("argsPreview") or label)[:160]
            self._emit_phase(out, "inspecting" if tool_name in _VERIFY_TOOL_NAMES else "executing")
            out.append((
                "tool.started",
                {
                    "name": tool_name,
                    "toolName": tool_name,
                    "argsPreview": args_preview,
                    "label": label,
                    "target": target,
                    "lane": data.get("lane"),
                    "parallelGroup": data.get("parallelGroup"),
                    "callId": data.get("callId"),
                },
                self.active_step_id,
            ))
            self.tool_seq += 1
            plan_id = f"tool-{self.tool_seq}"
            self.active_tool_plan_id = plan_id
            self.tool_plan_queues.setdefault(tool_name, []).append(plan_id)
            for it in self.plan_items:
                if it.get("id") == "step-plan" and it.get("status") == "in_progress":
                    it["status"] = "done"
                    out.append(("plan.update", {"id": "step-plan", "status": "done"}, self.active_step_id))
            new_item = {"id": plan_id, "title": label, "status": "in_progress", "note": target or None}
            self.plan_items.append(new_item)
            out.append(("plan.set", {"items": [dict(i) for i in self.plan_items]}, self.active_step_id))
            return out

        if ndjson_type == "tool.progress":
            txt = str(data.get("message") or data.get("status") or data.get("text") or "")
            if txt:
                out.append((
                    "tool.output.delta",
                    {
                        "stream": "status",
                        "text": txt,
                        "toolName": data.get("toolName"),
                    },
                    self.active_step_id,
                ))
            return out

        if ndjson_type == "render.progress":
            pct = data.get("pct")
            frame = data.get("frame")
            total_frames = data.get("totalFrames")
            out.append((
                "render.progress",
                {
                    "jobId": str(data.get("jobId") or self.run_id),
                    "frame": int(frame) if frame is not None else int(round(float(pct or 0.0) * 100)),
                    "totalFrames": int(total_frames) if total_frames is not None else 100,
                    "fps": float(data.get("fps") or 0.0),
                    "etaSec": data.get("etaSec"),
                    "stage": str(data.get("stage") or data.get("shot") or data.get("toolName") or "render"),
                    "pct": pct,
                    "shot": data.get("shot"),
                    "thumb": data.get("thumb"),
                    "toolName": data.get("toolName"),
                },
                self.active_step_id,
            ))
            return out

        if ndjson_type == "tool.completed":
            tool_name = str(data.get("toolName") or data.get("name") or "tool")
            out.append((
                "tool.finished",
                {
                    "ok": True,
                    "durationMs": int(data.get("durationMs") or 0),
                    "summary": str(data.get("label") or tool_name),
                    "toolName": tool_name,
                    "label": data.get("label"),
                    "target": data.get("target"),
                    "evidence": data.get("previewUrl"),
                    "callId": data.get("callId"),
                    "lane": data.get("lane"),
                    "parallelGroup": data.get("parallelGroup"),
                },
                self.active_step_id,
            ))
            q = self.tool_plan_queues.get(tool_name)
            done_plan_id = q.pop(0) if q else self.active_tool_plan_id
            if done_plan_id:
                for it in self.plan_items:
                    if it.get("id") == done_plan_id:
                        it["status"] = "done"
                        out.append(("plan.update", {"id": done_plan_id, "status": "done"}, self.active_step_id))
                        break
            checks = _extract_verify_checks(data)
            if checks:
                out.append(("inspect.result", {"checks": checks}, self.active_step_id))
            if isinstance(data.get("critique"), dict):
                out.append(("critique.result", data["critique"], self.active_step_id))
            return out

        if ndjson_type == "tool.failed":
            tool_name = str(data.get("toolName") or data.get("name") or "tool")
            err_msg = str(data.get("error") or data.get("label") or f"{tool_name} failed")
            out.append((
                "tool.finished",
                {
                    "ok": False,
                    "durationMs": int(data.get("durationMs") or 0),
                    "summary": err_msg,
                    "toolName": tool_name,
                    "label": data.get("label"),
                    "error": err_msg,
                    "callId": data.get("callId"),
                    "lane": data.get("lane"),
                    "parallelGroup": data.get("parallelGroup"),
                },
                self.active_step_id,
            ))
            q = self.tool_plan_queues.get(tool_name)
            fail_plan_id = q.pop(0) if q else self.active_tool_plan_id
            if fail_plan_id:
                for it in self.plan_items:
                    if it.get("id") == fail_plan_id:
                        it["status"] = "failed"
                        it["note"] = err_msg[:120]
                        out.append((
                            "plan.update",
                            {"id": fail_plan_id, "status": "failed", "note": err_msg[:120]},
                            self.active_step_id,
                        ))
                        break
            return out

        if ndjson_type == "artifact.ready":
            art = data.get("artifact") if isinstance(data.get("artifact"), dict) else data
            if not isinstance(art, dict):
                return out
            raw_kind = str(art.get("kind") or "file")
            tool_name = str(art.get("tool") or "")
            if raw_kind == "diff" and art.get("filePath"):
                diff_txt = str(art.get("diff") or "")
                adds, dels = _count_diff_lines(diff_txt)
                out.append((
                    "file.changed",
                    {
                        "path": str(art["filePath"]),
                        "diff": diff_txt,
                        "additions": adds,
                        "deletions": dels,
                    },
                    self.active_step_id,
                ))
            kind = "motion" if (raw_kind == "video" and tool_name in _MOTION_TOOL_NAMES) else raw_kind
            art_id = str(
                art.get("asset_id")
                or art.get("artifactId")
                or art.get("filePath")
                or f"{kind}-{data.get('step', 1)}"
            )
            ver = self.seen_artifacts.get(art_id, 0) + 1
            self.seen_artifacts[art_id] = ver
            ev_name = "artifact.created" if ver == 1 else "artifact.updated"
            art_url = str(
                art.get("download_url")
                or art.get("downloadUrl")
                or art.get("previewUrl")
                or art.get("url")
                or ""
            )
            meta = {
                k: v
                for k, v in art.items()
                if k not in {"kind", "asset_id", "artifactId"}
            }
            out.append((
                ev_name,
                {
                    "artifactId": art_id,
                    "kind": kind,
                    "version": ver,
                    "url": art_url,
                    "meta": meta,
                },
                self.active_step_id,
            ))
            if art_url or art.get("output"):
                target_label = str(art.get("filename") or art.get("filePath") or art_id)
                out.append((
                    "ledger.claim",
                    {
                        "text": f"Produced {kind} artifact ({target_label})",
                        "label": "VERIFIED",
                        "evidenceRef": art_id,
                    },
                    self.active_step_id,
                ))
            return out

        if ndjson_type == "confirmation.required":
            out.append((
                "approval.required",
                {
                    "approvalId": str(data.get("approvalId") or data.get("argumentsHash") or self.run_id),
                    "action": str(data.get("tool") or data.get("label") or "tool"),
                    "risk": str(data.get("risk") or "high"),
                    "details": str(data.get("reason") or data.get("target") or "Explicit approval required"),
                    "costEstimate": data.get("costEstimate"),
                    "argumentsHash": data.get("argumentsHash"),
                    "tool": data.get("tool"),
                },
                self.active_step_id,
            ))
            return out

        if ndjson_type == "agent.steered":
            out.append(("run.steered", {"message": str(data.get("message") or "")}, self.active_step_id))
            return out

        if ndjson_type == "agent.run.cancelled":
            out.append(("run.cancelled", {"summary": str(data.get("summary") or "Cancelled by user.")}, None))
            self.terminal_emitted = True
            return out

        if ndjson_type == "text.delta":
            delta_txt = str(data.get("delta") or "")
            if delta_txt:
                out.append(("delta", {"text": delta_txt}, self.active_step_id))
            return out

        if ndjson_type == "plan":
            plan_obj = data.get("plan") if isinstance(data.get("plan"), dict) else {}
            resolved_prov = str(plan_obj.get("resolvedProvider") or self.resolved_provider)
            resolved_mod = str(plan_obj.get("resolvedModel") or self.resolved_model)
            self.resolved_provider = resolved_prov
            self.resolved_model = resolved_mod
            req_prov = str(plan_obj.get("requestedProvider") or self.resolved_provider)
            req_mod = str(plan_obj.get("requestedModel") or self.requested_model)
            if plan_obj.get("fallback") and (req_prov != resolved_prov or req_mod != resolved_mod):
                out.append((
                    "fallback.used",
                    {
                        "from": f"{req_prov}:{req_mod}",
                        "to": f"{resolved_prov}:{resolved_mod}",
                        "reason": str(plan_obj.get("fallbackReason") or "provider fallback"),
                    },
                    None,
                ))
            if isinstance(data.get("claims"), list):
                for cl in data["claims"]:
                    if isinstance(cl, dict) and cl.get("text"):
                        out.append(("ledger.claim", cl, None))
            return out

        if ndjson_type == "usage":
            out.append((
                "usage",
                {
                    "inputTokens": int(data.get("inputTokens") or 0),
                    "outputTokens": int(data.get("outputTokens") or 0),
                    "contextUsedPct": float(data.get("contextUsedPct") or 0.0),
                    "costUsd": data.get("costUsd"),
                    "latencyMs": data.get("latencyMs"),
                    "stepsExecuted": data.get("stepsExecuted"),
                },
                None,
            ))
            return out

        if ndjson_type == "provider.waiting":
            out.append(("heartbeat", {"ts": int(time.time() * 1000)}, None))
            return out

        if ndjson_type == "error":
            out.append((
                "error",
                {
                    "code": str(data.get("code") or "ERROR"),
                    "message": str(data.get("message") or "Unknown provider error"),
                    "recoverable": bool(data.get("retryable", data.get("recoverable", True))),
                },
                None,
            ))
            self.terminal_emitted = True
            return out

        if ndjson_type == "run.completed":
            status = str(data.get("status") or "completed").lower()
            self._emit_phase(out, "completed")
            if status in {"blocked", "budget_exhausted"}:
                out.append((
                    "run.partial",
                    {
                        "done": data.get("done") or [],
                        "remaining": data.get("remaining") or [str(data.get("summary") or status)],
                    },
                    None,
                ))
            elif status == "failed":
                out.append(("run.failed", {"reason": str(data.get("summary") or "Run failed")}, None))
            elif status == "cancelled":
                out.append(("run.cancelled", {"summary": str(data.get("summary") or "Cancelled")}, None))
            else:
                out.append((
                    "run.completed",
                    {
                        "summary": str(data.get("summary") or "Completed"),
                        "model": self.resolved_model,
                        "provider": self.resolved_provider,
                        "latencyMs": data.get("latencyMs"),
                        "totalDurationMs": data.get("totalDurationMs"),
                    },
                    None,
                ))
            self.terminal_emitted = True
            return out

        return out


def _sanitize_session_id(raw: str | None) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "-", (raw or "").strip())
    return (cleaned[:72] or f"v2-{uuid.uuid4().hex[:12]}")


def _build_turn_request(
    body: ChatV2Request,
    *,
    settings: Any,
    user_id: str | None,
) -> tuple[TurnRequest, str, str, Literal["low", "medium", "high"]]:
    prim_provider, prim_model = resolve_primary_config(settings)
    if body.providerMode:
        req_provider = body.providerMode.strip().lower()
    elif body.model and is_adaptionlabs_approved_model(body.model, settings):
        req_provider = "adaptionlabs"
    elif body.model and is_databricks_approved_model(body.model, settings):
        req_provider = "databricks"
    else:
        req_provider = prim_provider.strip().lower()
    req_model = (body.model or (settings.active_xkiro_model if req_provider == "xkiro" else prim_model)).strip()
    if (
        body.model
        and is_denylisted_model(body.model)
        and not is_adaptionlabs_approved_model(body.model, settings)
        and not is_databricks_approved_model(body.model, settings)
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Requested model '{body.model}' matches backend denylist.",
        )

    eff_mode, eff_model, _ = resolve_user_facing_primary(
        req_provider, req_model, settings, lambda _mode, _model: prim_model
    )
    effort: Literal["low", "medium", "high"] = (
        body.reasoningEffort
        if body.reasoningEffort in {"low", "medium", "high"}
        else _DEPTH_TO_EFFORT.get(body.depth, "medium")
    )

    attachment_ids: list[str] = list(body.attachmentIds)
    serialized_attachments: list[dict[str, Any]] = []
    ref_images: list[str] = []
    first_image_url: str | None = None

    for att in body.attachments:
        aid = (att.assetId or "").strip()
        if aid and aid not in attachment_ids:
            attachment_ids.append(aid)
        if not aid and att.id and not str(att.id).startswith("local-"):
            if att.id not in attachment_ids:
                attachment_ids.append(att.id)
        item = {
            k: v
            for k, v in {
                "id": aid or att.id,
                "asset_id": aid or None,
                "name": att.name,
                "kind": att.kind,
                "mime": att.mime,
                "url": att.url or att.previewUrl,
                "size": att.size,
                "duration": att.duration,
            }.items()
            if v is not None
        }
        serialized_attachments.append(item)
        img_candidate = att.url or att.previewUrl or ""
        if (
            (att.kind == "image" or (att.mime or "").startswith("image/"))
            and img_candidate
            and not img_candidate.startswith("blob:")
        ):
            ref_images.append(img_candidate)
            if first_image_url is None:
                first_image_url = img_candidate

    agentic_mode = body.agenticMode
    if body.routeHint in {"cinema_storyboard", "build_edit", "remotion_plan"} and agentic_mode is None:
        agentic_mode = True
    if body.depth == "fast" and agentic_mode is None:
        agentic_mode = False

    session_id = _sanitize_session_id(body.sessionId or body.conversationId)
    req = TurnRequest(
        sessionId=session_id,
        text=body.message.strip(),
        providerMode=eff_mode,  # type: ignore[arg-type]
        brainModel=eff_model,
        reasoningEffort=effort,
        conversationId=body.conversationId or session_id,
        userId=user_id,
        persona_mode=body.personaMode,
        language=body.language,
        allowFallback=body.allowFallback,
        agenticMode=agentic_mode,
        activeAgentRunId=body.activeAgentRunId,
        attachment_ids=attachment_ids,
        attachments=serialized_attachments,
        reference_images=ref_images,
        imageUrl=first_image_url,
        history=body.history,
    )
    return req, eff_mode, eff_model, effort


def create_chat_v2_router(
    *,
    service: Any,
    settings: Any,
    resolve_user_fn: Callable[[Request], str | None],
    reached_through_edge_fn: Callable[[Request], bool],
) -> APIRouter:
    """Create the unified Stage 2 SSE chat router backed by ConversationService."""
    router = APIRouter(tags=["chat-v2"])

    async def _produce_run(
        buf: _RunBuffer,
        turn_req: TurnRequest,
        *,
        owner_id: str | None,
        eff_mode: str,
        eff_model: str,
        effort: Literal["low", "medium", "high"],
        title: str,
    ) -> None:
        approved = {eff_model, settings.resolve_primary_brain()[1], *get_approved_fallback_models(settings)}
        adapter = Stage2AdapterState(
            run_id=buf.run_id,
            requested_model=eff_model,
            requested_provider=eff_mode,
            reasoning_effort=effort,
            title=title,
            approved_models=approved,
        )
        try:
            async for raw_chunk in service.stream_turn(
                turn_req, buf.run_id, user_id=owner_id
            ):
                if buf.closed:
                    break
                await buf.resume_event.wait()
                for line in raw_chunk.decode("utf-8", errors="replace").splitlines():
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        parsed = json.loads(stripped)
                    except json.JSONDecodeError:
                        continue
                    ev_type = str(parsed.get("type") or "")
                    payload = parsed.get("payload")
                    if not isinstance(payload, dict):
                        payload = {k: v for k, v in parsed.items() if k != "type"}
                    for stage2_type, stage2_payload, step_id in adapter.adapt(ev_type, payload):
                        buf.publish(stage2_type, stage2_payload, step_id=step_id)
            if not buf.closed and not adapter.terminal_emitted:
                buf.publish("run.status", {"phase": "completed"})
                buf.publish(
                    "run.completed",
                    {
                        "summary": "Completed",
                        "model": adapter.resolved_model,
                        "provider": adapter.resolved_provider,
                    },
                )
        except asyncio.CancelledError:
            if not buf.closed and not adapter.terminal_emitted:
                buf.publish("run.cancelled", {"summary": "Cancelled by user."})
        except HinaaError as err:
            logger.warning("Chat v2 run %s failed (%s): %s", buf.run_id, err.code, err.message)
            if not buf.closed:
                buf.publish(
                    "error",
                    {
                        "code": err.code,
                        "message": err.message,
                        "recoverable": err.retryable,
                    },
                )
                buf.publish("run.failed", {"reason": err.message, "code": err.code})
        except Exception as exc:
            logger.exception("Chat v2 run %s unexpected failure", buf.run_id)
            if not buf.closed:
                buf.publish(
                    "error",
                    {
                        "code": "STREAM_ERROR",
                        "message": str(exc),
                        "recoverable": False,
                    },
                )
                buf.publish("run.failed", {"reason": str(exc), "code": "STREAM_ERROR"})
        finally:
            buf.close()

    async def _stream_buffer_sse(
        buf: _RunBuffer,
        after_seq: int,
    ):
        replay, q = buf.attach_subscriber(after_seq)
        last_sent = after_seq
        try:
            for ev in replay:
                seq_num = int(ev.get("seq") or 0)
                if seq_num > last_sent:
                    last_sent = seq_num
                    yield format_sse_frame(ev)
                    if str(ev.get("type") or "") in _TERMINAL_TYPES:
                        return
            if buf.closed:
                return
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    if buf.closed:
                        return
                    yield format_sse_frame(
                        make_stage2_event(
                            run_id=buf.run_id,
                            seq=last_sent,
                            event_type="heartbeat",
                            payload={"ts": int(time.time() * 1000)},
                        )
                    )
                    continue
                if ev is None:
                    return
                seq_num = int(ev.get("seq") or 0)
                if seq_num <= last_sent:
                    continue
                last_sent = seq_num
                yield format_sse_frame(ev)
                if str(ev.get("type") or "") in _TERMINAL_TYPES:
                    return
        finally:
            buf.detach_subscriber(q)

    async def _start_or_resume_chat_sse(
        request: Request,
        body: ChatV2Request,
        *,
        forced_route_hint: str | None = None,
    ) -> StreamingResponse:
        after_seq = _parse_after_seq(request, None)
        if body.runId and body.runId in _RUN_BUFFERS and after_seq > 0:
            buf = _RUN_BUFFERS[body.runId]
            return StreamingResponse(
                _stream_buffer_sse(buf, after_seq),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Accel-Buffering": "no",
                    "X-Run-Id": buf.run_id,
                },
            )

        if not (body.message or "").strip():
            raise HTTPException(status_code=422, detail="message must not be empty")

        if forced_route_hint and not body.routeHint:
            body = body.model_copy(update={"routeHint": forced_route_hint})

        user_id = resolve_user_fn(request)
        owner_id = user_id or (
            settings.dev_auth_subject
            if (settings.allow_tunnel_dev_auth or not reached_through_edge_fn(request))
            else None
        )
        turn_req, eff_mode, eff_model, effort = _build_turn_request(
            body, settings=settings, user_id=owner_id
        )
        run_id = body.runId or getattr(request.state, "correlation_id", None) or f"run-{uuid.uuid4().hex[:12]}"
        buf = _allocate_run_buffer(run_id)
        title = (body.message.strip().splitlines()[0] or "Chat")[:80]
        buf.producer_task = asyncio.create_task(
            _produce_run(
                buf,
                turn_req,
                owner_id=owner_id,
                eff_mode=eff_mode,
                eff_model=eff_model,
                effort=effort,
                title=title,
            )
        )
        return StreamingResponse(
            _stream_buffer_sse(buf, 0),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                "X-Run-Id": run_id,
            },
        )

    @router.post("/api/v1/chat")
    @router.post("/v1/chat")
    async def chat_v2(request: Request, body: ChatV2Request) -> StreamingResponse:
        return await _start_or_resume_chat_sse(request, body)

    @router.post("/api/v1/cinema/storyboard")
    @router.post("/v1/cinema/storyboard")
    async def cinema_storyboard_via_chat(request: Request, body: ChatV2Request) -> StreamingResponse:
        return await _start_or_resume_chat_sse(request, body, forced_route_hint="cinema_storyboard")

    @router.post("/api/v1/build/edit")
    @router.post("/v1/build/edit")
    async def build_edit_via_chat(request: Request, body: ChatV2Request) -> StreamingResponse:
        return await _start_or_resume_chat_sse(request, body, forced_route_hint="build_edit")

    @router.get("/api/v1/chat/runs/{run_id}/events")
    @router.get("/v1/chat/runs/{run_id}/events")
    async def replay_chat_run_events(
        request: Request,
        run_id: str,
        after: int | None = Query(default=None, ge=0),
    ) -> StreamingResponse:
        buf = _RUN_BUFFERS.get(run_id)
        if buf is None:
            raise HTTPException(status_code=404, detail="Run not found")
        after_seq = _parse_after_seq(request, after)
        return StreamingResponse(
            _stream_buffer_sse(buf, after_seq),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                "X-Run-Id": run_id,
            },
        )

    @router.post("/api/v1/chat/runs/{run_id}/steer")
    @router.post("/v1/chat/runs/{run_id}/steer")
    async def steer_chat_run(run_id: str, body: RunSteerBody) -> dict[str, Any]:
        msg = body.message.strip()
        if not msg:
            raise HTTPException(status_code=422, detail="Steer message cannot be empty")
        from ..agent.live_agentic_service import (
            _ACTIVE_CANCELS,
            _STEER_QUEUES,
            steer_agentic_run,
        )

        delivered = steer_agentic_run(run_id, msg)
        if not delivered and run_id in _ACTIVE_CANCELS:
            _STEER_QUEUES.setdefault(run_id, asyncio.Queue()).put_nowait(msg)
            delivered = True
        buf = _RUN_BUFFERS.get(run_id)
        if buf is not None and not buf.closed:
            buf.publish("run.steered", {"message": msg})
            if not delivered:
                delivered = True
        return {"ok": delivered, "runId": run_id, "message": msg}

    @router.post("/api/v1/chat/runs/{run_id}/pause")
    @router.post("/v1/chat/runs/{run_id}/pause")
    async def pause_chat_run(run_id: str) -> dict[str, Any]:
        buf = _RUN_BUFFERS.get(run_id)
        if buf is None:
            raise HTTPException(status_code=404, detail="Run not found")
        buf.pause()
        return {"ok": True, "runId": run_id, "paused": buf.paused}

    @router.post("/api/v1/chat/runs/{run_id}/resume")
    @router.post("/v1/chat/runs/{run_id}/resume")
    async def resume_chat_run(run_id: str) -> dict[str, Any]:
        buf = _RUN_BUFFERS.get(run_id)
        if buf is None:
            raise HTTPException(status_code=404, detail="Run not found")
        buf.resume()
        return {"ok": True, "runId": run_id, "paused": buf.paused}

    @router.post("/api/v1/chat/runs/{run_id}/cancel")
    @router.post("/v1/chat/runs/{run_id}/cancel")
    async def cancel_chat_run(run_id: str) -> dict[str, Any]:
        from ..agent.live_agentic_service import cancel_active_agentic_run

        cancelled = cancel_active_agentic_run(run_id)
        buf = _RUN_BUFFERS.get(run_id)
        if buf is not None:
            if not buf.closed:
                buf.publish("run.cancelled", {"summary": "Stopped by user."})
                buf.close()
            if buf.producer_task is not None and not buf.producer_task.done():
                buf.producer_task.cancel()
            cancelled = True
        return {"ok": cancelled, "runId": run_id}

    return router
