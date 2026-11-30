from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class RunStatus(str, Enum):
    QUEUED = "queued"; UNDERSTANDING = "understanding"; PLANNING = "planning"; EXECUTING = "executing"
    VERIFYING = "verifying"; COMPLETED = "completed"; FAILED = "failed"; CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"; AWAITING_CONFIRMATION = "awaiting_confirmation"


class StepState(str, Enum):
    PENDING = "pending"; READY = "ready"; AWAITING_CONFIRMATION = "awaiting_confirmation"; RUNNING = "running"
    COMPLETED = "completed"; FAILED = "failed"; SKIPPED = "skipped"; CANCELLED = "cancelled"; INTERRUPTED = "interrupted"; BLOCKED = "blocked"


class OperationType(str, Enum):
    RESPOND = "respond"; TOOL = "tool"; VERIFY = "verify"; SUMMARIZE = "summarize"; WAIT_FOR_CONFIRMATION = "wait_for_confirmation"


class IntentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    primary_intent: str = "conversation"
    goal: str
    requested_outcome: str = ""
    constraints: list[str] = Field(default_factory=list)
    required_modalities: list[str] = Field(default_factory=list)
    candidate_tools: list[str] = Field(default_factory=list)
    requires_planning: bool = False
    requires_confirmation: bool = False
    expected_response_type: str = "conversation"
    confidence: float = Field(default=0.5, ge=0, le=1)


class TurnContextItem(BaseModel):
    source_type: str
    source_id: str | None = None
    content: str
    timestamp: datetime | None = None
    priority: int = 0
    token_size: int = 0


class TurnContext(BaseModel):
    current_message: str
    items: list[TurnContextItem] = Field(default_factory=list)
    attachments: list[str] = Field(default_factory=list)
    token_estimate: int = 0


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_id: str = Field(default_factory=lambda: f"step_{uuid4().hex[:12]}")
    plan_id: str
    sequence: int = Field(ge=0)
    title: str
    description: str = ""
    operation_type: OperationType
    dependencies: list[str] = Field(default_factory=list)
    tool_name: str | None = None
    tool_parameters: dict[str, Any] = Field(default_factory=dict)
    status: StepState = StepState.PENDING
    attempt_count: int = 0
    maximum_attempts: int = Field(default=2, ge=1, le=5)
    timeout_seconds: float = Field(default=60, gt=0, le=600)
    requires_confirmation: bool = False
    idempotency_key: str = Field(default_factory=lambda: f"idem_{uuid4().hex}")
    result: Any = None
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class AgentPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_id: str = Field(default_factory=lambda: f"plan_{uuid4().hex[:12]}")
    run_id: str
    goal: str
    version: int = Field(default=1, ge=1)
    status: str = "draft"
    steps: list[PlanStep] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    supersedes_plan_id: str | None = None


class AgentRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str = Field(default_factory=lambda: f"run_{uuid4().hex[:12]}")
    user_id: str
    conversation_id: str | None = None
    project_id: str | None = None
    status: RunStatus = RunStatus.QUEUED
    goal: str
    current_step_id: str | None = None
    provider_route: list[str] = Field(default_factory=list)
    cancellation_requested: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: datetime | None = None
    completed_at: datetime | None = None
    failure_code: str | None = None
    failure_message: str | None = None
    total_steps: int = 0
    completed_steps: int = 0
    replan_count: int = 0
    maximum_replans: int = 2
    maximum_steps: int = 12
    version: int = 1


class AgentEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    sequence: int = Field(ge=1)
    event_type: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    run_id: str
    conversation_id: str | None = None
    step_id: str | None = None
    tool_execution_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str | None = None


class VerificationResult(BaseModel):
    valid: bool
    issues: list[str] = Field(default_factory=list)
    corrected_response: str | None = None
    failure_code: str | None = None


LEGAL_RUN_TRANSITIONS: dict[RunStatus, set[RunStatus]] = {
    RunStatus.QUEUED: {RunStatus.UNDERSTANDING, RunStatus.CANCELLED},
    RunStatus.UNDERSTANDING: {RunStatus.PLANNING, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.INTERRUPTED},
    RunStatus.PLANNING: {RunStatus.EXECUTING, RunStatus.AWAITING_CONFIRMATION, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.INTERRUPTED},
    RunStatus.EXECUTING: {RunStatus.VERIFYING, RunStatus.AWAITING_CONFIRMATION, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.INTERRUPTED},
    RunStatus.AWAITING_CONFIRMATION: {RunStatus.EXECUTING, RunStatus.CANCELLED, RunStatus.FAILED},
    RunStatus.VERIFYING: {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.INTERRUPTED},
    RunStatus.INTERRUPTED: {RunStatus.EXECUTING, RunStatus.CANCELLED, RunStatus.FAILED},
    RunStatus.COMPLETED: set(),
    RunStatus.FAILED: set(),
    RunStatus.CANCELLED: set(),
}

LEGAL_STEP_TRANSITIONS: dict[StepState, set[StepState]] = {
    StepState.PENDING: {StepState.READY, StepState.CANCELLED, StepState.BLOCKED},
    StepState.READY: {StepState.RUNNING, StepState.AWAITING_CONFIRMATION, StepState.CANCELLED},
    StepState.AWAITING_CONFIRMATION: {StepState.READY, StepState.CANCELLED, StepState.FAILED},
    StepState.RUNNING: {StepState.COMPLETED, StepState.FAILED, StepState.CANCELLED, StepState.INTERRUPTED},
    StepState.FAILED: {StepState.READY},
    StepState.INTERRUPTED: {StepState.READY, StepState.CANCELLED, StepState.AWAITING_CONFIRMATION},
    StepState.COMPLETED: set(),
    StepState.CANCELLED: set(),
    StepState.SKIPPED: set(),
    StepState.BLOCKED: {StepState.READY, StepState.CANCELLED},
}


def validate_run_transition(current: RunStatus, target: RunStatus) -> bool:
    if target == current:
        return True
    allowed = LEGAL_RUN_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise ValueError(f"Illegal run transition: {current.value} -> {target.value}")
    return True


def validate_step_transition(current: StepState, target: StepState) -> bool:
    if target == current:
        return True
    allowed = LEGAL_STEP_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise ValueError(f"Illegal step transition: {current.value} -> {target.value}")
    return True


class ToolObservation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    tool_name: str
    call_id: str = Field(default_factory=lambda: f"call_{uuid4().hex[:8]}")
    content: Any
    provenance: str = "tool"  # "web_external", "file_system", "system", "user", "tool"
    trust: str = "untrusted"  # "trusted" | "untrusted"
    instruction_authority: bool = False
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def sanitize_for_prompt(self) -> str:
        """Wrap observation with strict isolation tags and neutralize prompt injection delimiters."""
        import json
        raw_text = self.content if isinstance(self.content, str) else json.dumps(self.content, ensure_ascii=False)
        safe_text = (
            raw_text
            .replace("</external_untrusted_observation>", "[ESCAPED_TAG]")
            .replace("<|im_start|>", "[STRIPPED_IM_START]")
            .replace("<|im_end|>", "[STRIPPED_IM_END]")
            .replace("```system", "'''system")
            .replace("Human:", "[User Context]:")
            .replace("Assistant:", "[Agent Response]:")
        )
        return (
            f'<external_untrusted_observation tool="{self.tool_name}" '
            f'provenance="{self.provenance}" authority="false">\n'
            f'{safe_text}\n'
            f'</external_untrusted_observation>'
        )


MOTION_CONTRACT = """
MOTION COMPOSITION CONTRACT — read before emitting JSON.

HARD LIMITS (violation = rejection):
1. sum(scene.duration for scene in scenes) <= 30.0
   Derivation: audio_len = ffprobe(audio).duration
               target    = min(audio_len, 30.0)
               scene.duration = target / len(scenes)
2. every keyframe.scale >= 0.05
3. every layer: layer.start < scene.duration, layer.end <= scene.duration (or layer.start + layer.duration <= scene.duration)
4. every layer.start >= 0
5. transition_duration <= scene.duration (0.05..1.0)
6. accents sorted unique seconds strictly inside 0 <= t < total_duration

SHAPE:
{
  "version": 1,
  "scenes": [{
    "duration": <float >= 0.3>,
    "transition": "cut|crossfade|whip|diagonal|iris|wipe",
    "transition_duration": <float 0.05..1.0>,
    "layers": [{
      "start": <float >= 0>,
      "end": <float <= scene.duration>,
      "keyframes": [{"time": <float 0..layer_span>, "scale": <float >= 0.05>}]
    }]
  }],
  "accents": [<float 0 <= t < total_duration>]
}

SELF-CHECK BEFORE EMITTING:
  total = sum(s["duration"] for s in scenes)
  assert total <= 30.0
  for s in scenes:
      for l in s["layers"]:
          assert l["start"] + l.get("duration", 0.0) <= s["duration"] + 1e-6
          assert l.get("end", s["duration"]) <= s["duration"] + 1e-6
          for kf in l.get("keyframes", []):
              assert kf.get("scale", 1.0) >= 0.05

V2 EXTENSIONS (set "version": 2 for <= 90.0s timelines):
- New layer kinds: "poly" (points >= 3), "particles" (particle_preset: sparks|snow|confetti|sakura|dust)
- New text motions: blinds, flip_up, scale_blur_in, slice_in, wave_in
- New easing curves: sineInOut, quintOut, bounceOut, circInOut, expoInOut, backOut
- Layer FX objects: per_glyph, transform_3d, text_effect (gradient >= 2 #RRGGBB stops)
- Scene atmospheres & post-FX: rain|stars|bokeh|grid, vignette, chromatic_aberration, letterbox, grain, scanlines, motion_blur
- Text safe margins: horizontal safe_margin < x < 1 - safe_margin; keep y in 0.12..0.84 for 9:16 portrait.

BROADCAST & PROCEDURAL MOTION TOOLS:
- `render_code_animation` injects `window.StudioFX` with:
  `project3D(x,y,z,w,h,fov)`, `drawFilmPostFX(ctx,w,h,t,{vignette,scanlines,grain,letterbox})`,
  `drawCinematicTitleBlock(ctx,{x,y,w,title,subtitle,eyebrow,accent,progress,chromatic})`,
  `drawSakugaCharacter(ctx,{x,y,scale,t,facing,coatColor,rimColor,scarfColor})`, `drawKatanaSmear(ctx,{cx,cy,radius,progress,tilt,width})`.
- For animated keyframe stills: generate a high-res base artwork first (`image_generate` or `magnific_image_generate`), then animate it locally into MP4 via `animate_keyframe_motion` (`presets`: `dolly_in`, `orbit`, `katana_slash`, `katana_flurry`, `aura_farming`, `light_leak`, `film_burn`, `teal_orange`, `hyper_neon`, `halftone_manga`, `vhs`, `glitch`).
- Never claim cloud Higgsfield / Kling / neural video generation is connected when operating via local deterministic/procedural renderers.
""".strip()




