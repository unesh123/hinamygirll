"""HTTP request contracts; re-exported at hinaa_api.main."""
from __future__ import annotations
from datetime import datetime
from typing import Annotated, Any
from pydantic import BaseModel, Field

class RememberBody(BaseModel):
    content: Annotated[str, Field(min_length=1, max_length=500)]
    category: Annotated[str, Field(default="other", max_length=40)] = "other"
    sourceTurnRef: str | None = None


class UpdateMemoryBody(BaseModel):
    content: Annotated[str, Field(min_length=1, max_length=500)]
    expiresAt: datetime | None = None


class MemoryToggleBody(BaseModel):
    enabled: bool


class ConversationTitleBody(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]


class ReminderBody(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    at: Annotated[str, Field(min_length=1, max_length=40)]
    conversationId: str | None = None


class ProjectCreateBody(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=180)]
    description: Annotated[str, Field(max_length=50_000)] = ""


class ProjectPlanBody(BaseModel):
    goal: Annotated[str, Field(min_length=3, max_length=50_000)]


class ProjectTaskBody(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=240)]
    detail: Annotated[str, Field(max_length=200_000)] = ""
    parentTaskId: str | None = None
    requiresApproval: bool = False


class ProjectTaskStatusBody(BaseModel):
    status: Annotated[str, Field(pattern="^(pending|active|success|error|cancelled|waiting_approval)$")]


class ProjectAgentRunBody(BaseModel):
    goal: Annotated[str, Field(min_length=3, max_length=200_000)]
    rootTaskId: str | None = None


class DocumentPdfBody(BaseModel):
    title: Annotated[str, Field(default="HINAA Report", max_length=240)]
    markdown: Annotated[str, Field(min_length=1, max_length=120_000)]
    subtitle: Annotated[str, Field(max_length=240)] | None = None


class VisionReactBody(BaseModel):
    frame: str
    consent: bool = False
    sessionId: str | None = None
    context: str | None = None
    sedentaryMinutes: float | None = None
    storeObservations: bool = False


class VisionObserveBody(BaseModel):
    frame: str
    query: str | None = None
    conversationId: str | None = None
    companionId: str | None = "hinaa"


class SwarmExecutionBody(BaseModel):
    mission: str
    tasks: list[str] | None = None
    conversationId: str | None = None


class ProjectAgentRunStatusBody(BaseModel):
    status: Annotated[str, Field(pattern="^(queued|running|waiting_approval|completed|failed|cancelled)$")]
    summary: Annotated[str, Field(max_length=20_000)] | None = None


class ProjectAgentRunEventBody(BaseModel):
    kind: Annotated[str, Field(min_length=1, max_length=40)] = "progress"
    status: Annotated[str, Field(max_length=30)] | None = None
    label: Annotated[str, Field(min_length=1, max_length=240)]
    detail: Annotated[str, Field(max_length=20_000)] = ""


class ProjectCodeFileBody(BaseModel):
    path: Annotated[str, Field(min_length=1, max_length=600)]
    content: Annotated[str, Field(max_length=1_048_576)]
    overwrite: bool = False
    runId: str | None = None


class CreativeBudgetSnapshotBody(BaseModel):
    balance: Annotated[int, Field(ge=0)]


class CreativeEstimateBody(BaseModel):
    model: Annotated[str, Field(min_length=1, max_length=120)]
    width: Annotated[int, Field(default=1024, ge=1, le=16384)] = 1024
    height: Annotated[int, Field(default=1024, ge=1, le=16384)] = 1024
    scale: Annotated[float, Field(default=2.0, ge=1, le=8)] = 2.0


class CreativeJobBody(BaseModel):
    prompt: Annotated[str, Field(min_length=1, max_length=4000)]
    model: Annotated[str, Field(min_length=1, max_length=120)]


class ProjectArtifactBody(BaseModel):
    kind: Annotated[str, Field(pattern="^(note|research|image|document|export|link)$")]
    title: Annotated[str, Field(min_length=1, max_length=240)]
    content: Annotated[str, Field(max_length=100_000)] = ""
    sourceUrl: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SelectionRequestBody(BaseModel):
    resultSetId: Annotated[str, Field(min_length=1, max_length=120)]
    assetId: Annotated[str, Field(min_length=1, max_length=160)]
    index: Annotated[int, Field(ge=0)]
    projectId: str | None = None
    source: str = "UI_CLICK"


class CreateDocumentArtifactBody(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=240)]
    content: Annotated[str, Field(max_length=500_000)]
    format: str = "md"
    projectId: str | None = None
    conversationId: str | None = None
    taskId: str | None = None
    tags: list[str] = Field(default_factory=list)


class CreatePresentationArtifactBody(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=240)]
    subtitle: str = ""
    slides: list[dict[str, Any]]
    projectId: str | None = None
    conversationId: str | None = None
    taskId: str | None = None


class CreateSpreadsheetArtifactBody(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=240)]
    sheets: list[dict[str, Any]]
    projectId: str | None = None
    conversationId: str | None = None
    taskId: str | None = None


class PackageArtifactsBody(BaseModel):
    artifactIds: list[str]
    bundleTitle: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""


class ConversationResolveBody(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=200_000)]
    projectState: dict[str, Any] | None = None


class CreateTaskBody(BaseModel):
    goal: Annotated[str, Field(min_length=3, max_length=200_000)]
    conversationId: str | None = None
    projectId: str | None = None
    taskType: str = "general"
    priority: int = 0
    reasoningMode: str = "balanced"
    steps: list[dict[str, Any]] | None = None
    metadata: dict[str, Any] | None = None


class ResolveTaskBody(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=200_000)]
    conversationId: str | None = None
    projectId: str | None = None


class CompleteStepBody(BaseModel):
    outputArtifactIds: list[str] | None = None


class ClaimTaskBody(BaseModel):
    workerId: Annotated[str, Field(min_length=1, max_length=120)]
    leaseSeconds: Annotated[int, Field(default=60, ge=5, le=3600)] = 60
    conversationId: str | None = None
    projectId: str | None = None


class CompleteStepWithLeaseBody(BaseModel):
    leaseId: Annotated[str, Field(min_length=1, max_length=80)]
    fencingToken: int = Field(ge=0)
    outputArtifactIds: list[str] | None = None


class FailStepBody(BaseModel):
    reason: Annotated[str, Field(min_length=1, max_length=50_000)]
    retryLimit: int = 2


class SteerTaskBody(BaseModel):
    instruction: Annotated[str, Field(min_length=1, max_length=200_000)]


class CancelTaskBody(BaseModel):
    reason: str | None = None


class RollbackTaskBody(BaseModel):
    version: int = Field(ge=1)


class SideEffectPlannedBody(BaseModel):
    stepId: str | None = None
    idempotencyKey: Annotated[str, Field(min_length=1, max_length=160)]
    provider: Annotated[str, Field(min_length=1, max_length=80)]
    operationType: Annotated[str, Field(min_length=1, max_length=80)]
    requestPayload: dict[str, Any] = Field(default_factory=dict)


class SideEffectAcceptedBody(BaseModel):
    providerOperationId: Annotated[str, Field(min_length=1, max_length=160)]
    responsePayload: dict[str, Any] = Field(default_factory=dict)
