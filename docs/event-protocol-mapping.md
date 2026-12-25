# HINA Stage 2 Event Protocol Mapping (`apps/api` -> `apps/web-v2`)

Canonical wire format exposed by `apps/api/hinaa_api/routers/chat_v2_router.py`:

- Endpoints:
  - `POST /api/v1/chat` (also `/v1/chat`) -> `text/event-stream` SSE wrapping `ConversationService.stream_turn`
  - `GET /api/v1/chat/runs/{run_id}/events` -> SSE replay & live tail honoring `Last-Event-ID` / `?after=<seq>`
  - `POST /api/v1/chat/runs/{run_id}/{steer,pause,resume,cancel}` -> run lifecycle controls
  - `POST /api/v1/cinema/storyboard` & `POST /api/v1/build/edit` -> routed into the same single-engine `ConversationService.stream_turn` pipeline (zero parallel engines)
- SSE Frame format:
  ```text
  id: <seq>
  event: <type>
  data: {"id":"<runId>:<seq>","runId":"<runId>","seq":<seq>,"ts":<ms>,"type":"<type>","stepId":"<optional>","parentId":"<optional>","payload":{...}}
  ```

## Depth to Reasoning Effort Mapping

| Chat v2 `depth` | `TurnRequest.reasoningEffort` | OpenAI Responses `reasoning.effort` |
| --- | --- | --- |
| `fast` | `low` | `low` |
| `balanced` | `medium` | `medium` |
| `deep` | `high` | `high` |

## Internal NDJSON -> Stage 2 SSE Event Mapping

| Internal NDJSON Event (`services.py` / `agentic_runner.py`) | Stage 2 SSE `type` | Stage 2 `payload` fields |
| --- | --- | --- |
| `thinking` | `run.status` | `{ phase: "understanding" }` |
| `run.started` | `run.started`, `run.status` | `{ model, provider, reasoningEffort, title, lite, unapproved }`, `{ phase: "understanding" }` |
| `planning.started`, `agentic.started` | `run.status`, `plan.set` | `{ phase: "planning" }`, `{ items: [{ id, title, status }] }` |
| `agent.step.started` | `step.started` | `{ title, step, maxSteps }` |
| `agent.step.completed` | `step.finished` | `{ status, durationMs, step }` |
| `thought.delta` | `thinking.delta` | `{ text, kind: "summary" \| "narration" }` |
| `thought.done` | `thinking.done` | `{ durationMs, summary }` |
| `planning.completed` | `plan.update` | `{ id: "step-plan", status: "done" }` |
| `tool.proposed`, `tool.started` | `run.status`, `tool.started`, `plan.set` | `{ phase: "executing" \| "inspecting" }`, `{ name, toolName, argsPreview, label, target, lane, parallelGroup }`, updated plan items |
| `tool.progress` | `tool.output.delta` | `{ stream: "status", text, toolName }` |
| `render.progress` | `render.progress` | `{ jobId, frame, totalFrames, fps, etaSec, stage, pct, shot, thumb, toolName }` |
| `tool.completed` | `tool.finished`, `plan.update`, optional `inspect.result` / `critique.result` | `{ ok: true, durationMs, summary, toolName, label, target, evidence }`, `{ id, status: "done" }` |
| `tool.failed` | `tool.finished`, `plan.update` | `{ ok: false, durationMs, summary, toolName, label, error }`, `{ id, status: "failed", note }` |
| `artifact.ready` | `artifact.created` / `artifact.updated`, optional `file.changed`, optional `ledger.claim` | `{ artifactId, kind, version, url, meta }`, `{ path, diff, additions, deletions }`, `{ text, label: "VERIFIED", evidenceRef }` |
| `inspect.result`, `critique.result`, `repair.round`, `ledger.claim` | Pass-through canonical Stage 2 type | Canonical Stage 2 payload (`checks`, `round`/`score`/`issues`, `round`/`maxRounds`/`action`, `text`/`label`/`evidenceRef`) |
| `confirmation.required` | `approval.required` | `{ approvalId, action, risk, details, costEstimate, argumentsHash, tool }` |
| `agent.steered` | `run.steered` | `{ message }` |
| `agent.run.cancelled` | `run.cancelled` | `{ summary }` |
| `text.delta` | `delta` | `{ text }` |
| `plan` | optional `fallback.used`, optional `ledger.claim` | `{ from, to, reason }`, `{ text, label, evidenceRef }` |
| `usage` | `usage` | `{ inputTokens, outputTokens, contextUsedPct, costUsd, latencyMs, stepsExecuted }` |
| `provider.waiting` / idle keepalive | `heartbeat` | `{ ts }` |
| `error` / `HinaaError` | `error`, `run.failed` | `{ code, message, recoverable }`, `{ reason, code }` |
| `run.completed` | `run.status`, `run.completed` / `run.partial` / `run.failed` / `run.cancelled` | `{ phase: "completed" }`, completion summary / done+remaining / reason |

## Reconnect Semantics (`Last-Event-ID`)

- Every frame includes an integer SSE `id: <seq>` scoped monotonically per `runId`.
- If the HTTP stream disconnects mid-run, the background producer continues buffering into `_RUN_BUFFERS[runId]`.
- Reconnecting via `GET /api/v1/chat/runs/{runId}/events` with header `Last-Event-ID: <lastSeq>` or query `?after=<lastSeq>` atomically replays every frame with `seq > lastSeq` and tails any remaining live events without gaps or duplicate frames.
