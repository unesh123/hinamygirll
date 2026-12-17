# Phase 1e: autonomous chat tool loop
Base main: 72a98354. Branch: codex/p1-1e. Phase 1f is not started.

## Behavior
Use /agent, /workflow, automation mode, or an explicit local file task in chat.
The selected model proposes registered tools; original intent cancellation/negation,
host policy, workspace scope, argument checks and effect tier checks apply.
Tool discovery starts with file tools and read-only capability search, expanding only
from registered metadata. No implicit model fallback is added.
AgentRuntime is the shared tool execution boundary for dynamic chat and fixed plans.
EVERY TOOL step crosses runs/effects with run_id:step_id; existing 1d action keys are
retained when already claimed so upgrading cannot accidentally repeat an old effect.
Actual results are isolated as untrusted observations before the next model call.

Read and scoped write_local tools run automatically. External sending, paid and
privileged actions pause with an owner-bound, argument-bound approval. Pending state,
nonces and loop continuation survive restart. Step, wall and configured cost budgets
stop continuation; budget.update events expose measured state. Stop cancels active
async work and prevents later steps. Already committed effects cannot be undone.

## Persistence and streaming
The loop request, pending proposals, stable step IDs, observations and final plan live
in the canonical runs SQL store. Recovery resumes eligible queued/running/paused loops;
approval waits remain waits. Orphan or malformed legacy events are logged and skipped;
their source rows remain intact.
GET /v1/runs/{id}/events is resumable SSE (after or Last-Event-ID).
The existing chat NDJSON endpoint carries canonical RunEvents in run.event envelopes.
GET /v1/runs/{id}/chat exposes owner-scoped task state. POST cancel, resume and approve
are owner-scoped; stale approval cannot restart a cancelled or terminal task.
Stable owner-bound client request IDs make retries idempotent. Cancellation tombstones
stop work even if Stop arrives before the first run event; the browser sends cancellation
while the initial fetch is still pending.
Assistant plan runId survives conversation-history restoration, so reload preserves
the inline task panel. No browser re-execution of server tool proposals occurs.

## Supervisor honesty
App-bound Supervisor and HierarchicalSupervisor dispatch registered real tools through
AgentRuntime, including sandbox_read/file_read and sandbox_write/file_write aliases.
Unbound capabilities remain simulated:true. Mixed responses retain simulation markers,
and simulated QA has qa_passed:null and tests_executed:false. Real receipt keys use the
canonical run/step identity. Existing standalone simulation fixtures remain simulations and cannot perform filesystem writes. Real file writes are verified through the bound API, including their SHA-256 artifact receipt.

## Required configuration
- HINAA_PERSISTENCE_ENABLED=true and a named authenticated owner.
- HINAA_LOCAL_WORKSPACE_DIR scopes automatic file reads/writes. Credential files and
  repository-control paths are denied; symlinks cannot escape the workspace.
- HINAA_APPROVAL_SIGNING_KEY: at least 32 bytes as hexadecimal, required outside dev.
  It is never copied to SQL or exposed by Settings serialization. Dev-only fallback
  persists the generated key in SQL and logs a startup warning. Rotate keys deliberately;
  previously signed approved tokens may require a fresh approval.
- Working XKIRO_API_KEY and an approved Fast Chat model for live xKiro runs.
- HINAA_AGENT_MODEL_CALL_COST_BOUND_USD: trusted per-model-call upper bound including
  provider retries/repairs. Missing or nonpositive remote bounds fail closed.
- HINAA_AGENT_DEFAULT_MAX_COST_USD defaults to 0.10.
- Cost-bound settings load from apps/api/.env.local as well as process variables.
  Blank model bounds disable remote execution; negative or nonfinite bounds are rejected
  at startup. Paid-tool bounds must be positive and finite.
- HINAA_AGENT_TOOL_COST_BOUNDS_JSON supplies trusted bounds for paid tools. Unknown
  paid-tool cost is refused before execution, even after approval.

Cost accounting reserves configured upper bounds in integer microdollars. It does not
invent actual upstream billing or token usage. A financial guarantee requires the
configured bounds to match the provider's tariff and configured token limits.

## Evidence
- docs/evidence/p1e-offline.json: 10/10 deterministic offline integration tasks passed
  in 1.38 seconds. Scripted mock model, real API/tools/files/journal, not an intelligence
  or live-provider latency benchmark.
- docs/evidence/p1e-live.json: 0/1 live task completed. Pinned Fast Chat model
  minimax/minimax-m2.5-highspeed; two configured credential attempts both returned
  HTTP 401 with: Invalid or disabled ClientApiKey. Zero tool actions; no fallback model.
  Actual billing unavailable; one configured $0.02 model-call reservation recorded.
  Evaluation limits: one task, maximum five HTTP calls, 768 output tokens/request,
  60-second run wall budget, $0.10 configured reservation budget. No further live
  attempts were made and the original backend env file was not modified.
- Both original direct-tool and new autonomous-agent subprocess crash tests are
  explicit steps in SQLite and Postgres CI. Agent cases kill between two real file
  writes and during pending privileged approval. Each audited target is written once.
- Final pre-push vertical suite: 198 passed, including existing swarm tests, fixed-plan runtime approval/journaling, upgrade compatibility and both agent process-kill cases.
- Frontend full suite before the final stop-race fix: 842 passed, 2 existing todos; build/typecheck and lint passed. Final stop/provider/UI targeted suite: 16 passed.
- Final stop/crash backend regression batch: 17 passed.
- Task panel rendered against a real local offline API at 1440x900 and 390x844:
  zero horizontal overflow, broken images, page errors or console errors; two actual
  tool-result controls visible, restored after reload with no added file-write effects.
  Metrics: docs/evidence/p1e-browser.json. The browser check exposed and fixed history metadata loss.
- Initial full backend: 3451 passed, 7 skipped, 3 failures, 7 warnings. The failures were the obsolete agent-stream contract/deadline expectations and the missing shared runId schema field. Corrected cold-process regression run: 15 passed.
- Final configuration/agent/offline-eval/crash regression batch: 45 passed.
  Includes settings loaded from an actual temporary env file and strict cost-bound validation.
- Full latest-source CI job results are recorded in the PR after completion.

## Limits and next step
Unknown in-flight external outcomes require reconciliation; generic exactly-once remote
execution is not claimed. Cancelling a noncancellable synchronous worker cannot undo
an effect already underway. Multi-process worker ownership/leases are not established
by the single-process crash tests. Live model reasoning and performance remain unverified
because the saved xKiro credentials were rejected.
Owner reviews and merges 1e; memory consolidation remains 1f.
