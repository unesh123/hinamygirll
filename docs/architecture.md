# Hina architecture - Phase 1c measured decisions

Status: **ACCEPTED by owner after PR #40**, with A1/A2 below. Base main `cc388b6b`. No runtime moves, deletions, or Phase 1d consolidation are implemented here. The only product changes are the four requested pre-stream validators and provider-neutral error wording.

## Accepted amendments for Phase 1d and later

A1: Until agents dispatch is bound to real tools, simulated dispatch responses, events and receipts carry simulated:true, and UI receipts show Simulated. Simulated QA does not report tests passed. The honesty change is a separate tested commit in 1d.

A2: After 1d, step 1e implements the autonomous chat tool loop first: proposal, policy/approval, real AgentRuntime execution, result feedback and bounded continuation. The proposal-dropping gap is first priority. Memory consolidation follows in 1f.

## What was measured

Four independent, fresh local FastAPI servers ran on actual loopback TCP sockets with SQLite persistence and dev identities. The model was a subclass of the existing MockLLMProvider; routers, policy, approvals, registry, AgentRuntime, stores, scheduler and filesystem handlers were not replaced. Credentials were cleared in each child process, Hugging Face was offline, and an audit hook rejected non-loopback DNS/connect attempts. **All four flows recorded zero blocked external attempts.** The fixture supplies deterministic model output, not an intelligence or live-provider benchmark.

The profiler is standalone tooling in `apps/api/scripts/trace_architecture.py`, never imported by the app. `HINAA_ARCH_TRACE=1` is required. A regression verifies the default refusal, and a second verifies that 100 ordinary calls count as 100 while a coroutine with four suspensions counts once. Startup/import-time constructors are excluded. Every API thread is profiled during each flow. A frame is retained until capture stops, so coroutine resumes and recycled frame IDs do not inflate counts. Counts include Python helper/generator frames; C-level library calls are outside the measurement.

Runtime source SHA-256: `faa452da1bdbc7c898dad868000d0dcacecea9d5040deee802fa6810e9fd64b4`. Both trace and static inventory record the same digest. It covers all `hinaa_api/**/*.py` files, including the small 1b leftovers in this PR. Trace elapsed time includes instrumentation and is not a chat latency benchmark.

| Flow | Real API operations | Verified outcome | Boundary |
|---|---|---|---|
| A casual | POST /v1/conversations/turns:stream, mock, ordinary social question | Final plan; MockLLMProvider invoked once; turn recorded | Not the local instant-greeting shortcut |
| B agent/tools | Agent-marked streamed turn; two /v1/tools/execute actions with separate approval confirmations; /api/agents/tasks then /run | Actual file_write and file_read once each; saved bytes equal read bytes; separate swarm completes three dispatches with three receipts | The chat gate removed both fixture file-tool proposals. Direct tool calls were explicitly driven by the client fixture, not autonomous model dispatch. The separate swarm uses built-in simulations |
| C autopilot | POST /api/autopilot/schedules, ONE_SHOT, max_runs=1; poll /api/autopilot/jobs | Normal lifespan scheduler fires one job; worker records COMPLETED after project_continuation | This built-in workflow advances a checkpoint list. It does not execute code or call an agent loop |
| D memory | First conversation turn; POST /v1/privacy/memories with explicit preference; recall turn in a second conversation | Saved canary reaches the second assembled prompt and mock reply; separate conversation IDs | Fixture echoes only when the real assembled prompt contains the saved value; this proves retrieval wiring, not model reasoning |

B is deliberately split in the evidence: three **simulated** swarm dispatches (`sandbox_read`, `run_test_suite`, `synthesize_response`) plus two **actual** file tool executions through the normal API. The 409 approval challenges and their confirmations are retained as HTTP receipts; no policy bypass was installed. A completed swarm receipt is not proof that a sandbox or test process ran. The end-to-end autonomous two-tool chat loop is **not established** by this experiment, because the existing chat gate filters these proposals. That gap belongs in the owner-reviewed 1e plan, rather than being hidden by fixture patches.

Evidence:
- [Flow receipts, outcomes and configuration](evidence/p1c-trace.json)
- [Complete function/frame counts](evidence/p1c-calls.csv)
- [Complete class counts](evidence/p1c-classes.csv)
- [Measured caller-module edges](evidence/p1c-edges.csv)
- [Static import edges, importer lists and collected-test counts](evidence/p1c-static-map.json)

## Static map and traced paths

The AST scanner examined **922 Python files**. It resolves absolute/relative imports and literal `import_module` / `__import__` calls. **2 variable/relative dynamic imports remain unresolved**, listed in the artifact. Only direct recognized import-call spellings are resolved; arbitrary custom loaders and registry lookups are outside this static analysis. Facade exports count as importers. Implicit parent-package initialization is not a direct import edge.

Definitions: lines are Python universal-newline lines including blanks; importer counts are unique files. “External runtime” excludes imports inside that component and tests/scripts. “Test files / cases” means **collected pytest cases in files that directly import that component**, not branch coverage, dedicated assertions, or a passing-test count. There were **3415 collected cases** in this local environment. Overlapping rows are intentional: `agent/persistence.py` is also inside `agent/`, and `agents/event_log.py` is inside `agents/`. Do not add these rows as independent totals.

A zero trace count means no function-frame entries during these four captures; it does not mean a module was never imported, instantiated at startup, or exposed through another endpoint.

| Target | Python files | Lines | All / external runtime importer files | Direct test files / collected cases | Trace A / B / C / D |
|---|---:|---:|---:|---:|---:|
| `agent/` | 25 | 6746 | 52 / 6 | 29 / 313 | 59 / 415 / 0 / 158 |
| `agents/` | 18 | 4493 | 25 / 3 | 6 / 262 | 0 / 214 / 0 / 0 |
| `memory/` | 11 | 2720 | 22 / 5 | 9 / 270 | 11 / 19 / 0 / 22 |
| `memory_v2/` | 3 | 416 | 5 / 1 | 2 / 10 | 0 / 0 / 0 / 0 |
| `brain/` | 4 | 1005 | 6 / 1 | 3 / 19 | 0 / 0 / 0 / 0 |
| `brain_ledger.py` | 1 | 357 | 9 / 2 | 6 / 122 | 4 / 4 / 0 / 8 |
| `run_ledger.py` | 1 | 451 | 11 / 6 | 3 / 74 | 12 / 12 / 0 / 21 |
| `durable/runtime.py` | 1 | 232 | 2 / 0 | 2 / 3 | 0 / 0 / 0 / 0 |
| `agents/event_log.py` | 1 | 142 | 7 / 5 | 2 / 160 | 0 / 14 / 0 / 0 |
| `agent/persistence.py` | 1 | 332 | 4 / 2 | 2 / 9 | 0 / 69 / 0 / 0 |
| `sandbox/docker_adapter.py` | 1 | 163 | 1 / 1 | 0 / 0 | 0 / 0 / 0 / 0 |
| `sandbox/process_adapter.py` | 1 | 337 | 3 / 2 | 1 / 6 | 0 / 0 / 0 / 0 |
| `agent/sandbox.py` | 1 | 390 | 6 / 3 | 3 / 13 | 0 / 0 / 0 / 0 |

### High-signal function calls

| Module and callable | A | B | C | D |
|---|---:|---:|---:|---:|
| `services.py:ConversationService.create_live_plan` | 1 | 1 | 0 | 2 |
| `providers/mock.py:MockLLMProvider.create_plan` | 1 | 1 | 0 | 2 |
| `agent/runtime.py:AgentRuntime.create_run` | 0 | 3 | 0 | 0 |
| `agent/runtime.py:AgentRuntime.begin_stream_turn` | 0 | 1 | 0 | 0 |
| `agent/runtime.py:AgentRuntime.execute` | 0 | 2 | 0 | 0 |
| `agent/persistence.py:AgentPersistenceService.save_run` | 0 | 20 | 0 | 0 |
| `agents/supervisor.py:SupervisorAgent.execute_tool_safely` | 0 | 3 | 0 | 0 |
| `tools/browser_automation.py:file_write` | 0 | 1 | 0 | 0 |
| `tools/browser_automation.py:file_read` | 0 | 1 | 0 | 0 |
| `autopilot/worker.py:AutopilotScheduler.tick_once` | 0 | 0 | 2 | 0 |
| `autopilot/worker.py:AutopilotWorker.execute_job` | 0 | 0 | 1 | 0 |
| `autopilot/workflows.py:WorkflowExecutor.run_project_continuation` | 0 | 0 | 1 | 0 |
| `persistence/memory_service.py:MemoryService.remember` | 0 | 0 | 0 | 1 |
| `persistence/memory_service.py:MemoryService.approved_memory_blocks` | 1 | 1 | 0 | 2 |
| `persistence/advanced_memory.py:AdvancedMemoryManager.process_turn` | 1 | 1 | 0 | 2 |

### Executed classes

Counts sum associated function frames, including helpers with the same class context; use the function CSV for individual entry points. Module-level functions appear in the CSV with an empty class.

| Class | A | B | C | D |
|---|---:|---:|---:|---:|
| `hinaa_api.agent.bridge.DurableTaskBridge` | 0 | 2 | 0 | 0 |
| `hinaa_api.agent.compiler.CompiledContextBlock` | 1 | 1 | 0 | 4 |
| `hinaa_api.agent.compiler.CompiledContextFingerprint` | 2 | 2 | 0 | 4 |
| `hinaa_api.agent.compiler.CompiledPromptContext` | 1 | 1 | 0 | 2 |
| `hinaa_api.agent.compiler.ContextCompiler` | 5 | 5 | 0 | 16 |
| `hinaa_api.agent.context_items.ContextItem` | 5 | 5 | 0 | 24 |
| `hinaa_api.agent.context_items.ContextManifest` | 3 | 3 | 0 | 6 |
| `hinaa_api.agent.context_profiles.MemoryQueryRouter` | 6 | 6 | 0 | 12 |
| `hinaa_api.agent.context_profiles.ModelContextBudget` | 1 | 1 | 0 | 2 |
| `hinaa_api.agent.context_profiles.ProfileBudgets` | 1 | 1 | 0 | 2 |
| `hinaa_api.agent.context_profiles.RouteDecision` | 3 | 3 | 0 | 6 |
| `hinaa_api.agent.contracts.AgentEvent` | 0 | 62 | 0 | 0 |
| `hinaa_api.agent.contracts.AgentPlan` | 0 | 7 | 0 | 0 |
| `hinaa_api.agent.contracts.AgentRun` | 0 | 7 | 0 | 0 |
| `hinaa_api.agent.contracts.PlanStep` | 0 | 4 | 0 | 0 |
| `hinaa_api.agent.events.EventLog` | 0 | 35 | 0 | 0 |
| `hinaa_api.agent.persistence.AgentPersistenceService` | 0 | 69 | 0 | 0 |
| `hinaa_api.agent.runtime.AgentRuntime` | 0 | 51 | 0 | 0 |
| `hinaa_api.agent.scheduler.StepScheduler` | 0 | 4 | 0 | 0 |
| `hinaa_api.agent.validation.PlanValidator` | 0 | 1 | 0 | 0 |
| `hinaa_api.agent.verifier.AgentVerifier` | 0 | 3 | 0 | 0 |
| `hinaa_api.agents.budget.BudgetController` | 0 | 6 | 0 | 0 |
| `hinaa_api.agents.contracts.TaskEvent` | 0 | 14 | 0 | 0 |
| `hinaa_api.agents.contracts.ToolReceipt` | 0 | 3 | 0 | 0 |
| `hinaa_api.agents.dispatcher.TaskDispatcher` | 0 | 5 | 0 | 0 |
| `hinaa_api.agents.event_log.EventLogStore` | 0 | 14 | 0 | 0 |
| `hinaa_api.agents.planner.TaskPlanner` | 0 | 4 | 0 | 0 |
| `hinaa_api.agents.policy_bridge.PolicyBridge` | 0 | 3 | 0 | 0 |
| `hinaa_api.agents.reflection.AgentReflector` | 0 | 2 | 0 | 0 |
| `hinaa_api.agents.registry.SpecialistRegistry` | 0 | 45 | 0 | 0 |
| `hinaa_api.agents.resume.TaskStore` | 0 | 43 | 0 | 0 |
| `hinaa_api.agents.service.AgentOrchestrationService` | 0 | 2 | 0 | 0 |
| `hinaa_api.agents.supervisor.SupervisorAgent` | 0 | 15 | 0 | 0 |
| `hinaa_api.agents.verifier.IndependentVerifier` | 0 | 3 | 0 | 0 |
| `hinaa_api.agents.verifier.VerificationResult` | 0 | 3 | 0 | 0 |
| `hinaa_api.autopilot.worker.AutopilotScheduler` | 0 | 0 | 6 | 0 |
| `hinaa_api.autopilot.worker.AutopilotWorker` | 0 | 0 | 1 | 0 |
| `hinaa_api.memory.ingestion.KnowledgeIngestionPipeline` | 0 | 1 | 0 | 0 |
| `hinaa_api.memory.privacy.MemoryPrivacyGuard` | 0 | 3 | 0 | 0 |
| `hinaa_api.memory.repository.MemoryRepository` | 0 | 2 | 0 | 0 |
| `hinaa_api.memory.schemas.IngestionCandidate` | 0 | 1 | 0 | 0 |
| `hinaa_api.memory.session_memory.SessionMemory` | 11 | 11 | 0 | 22 |
| `hinaa_api.persistence.advanced_memory.AdvancedMemoryManager` | 8 | 8 | 0 | 16 |
| `hinaa_api.persistence.advanced_memory.Episode` | 1 | 1 | 0 | 2 |
| `hinaa_api.persistence.advanced_memory.EpisodicVectorStore` | 2 | 2 | 0 | 4 |
| `hinaa_api.persistence.advanced_memory.ProceduralMemory` | 1 | 1 | 0 | 2 |
| `hinaa_api.persistence.advanced_memory.SemanticKnowledgeGraph` | 3 | 3 | 0 | 5 |
| `hinaa_api.persistence.advanced_memory.WorkingMemory` | 4 | 4 | 0 | 7 |
| `hinaa_api.persistence.advanced_memory.WorkingMemoryTurn` | 2 | 2 | 0 | 4 |
| `hinaa_api.persistence.memory_service.MemoryService` | 15 | 31 | 0 | 35 |
| `hinaa_api.run_ledger.RunLedger` | 7 | 7 | 0 | 12 |

The active memory path extends beyond the requested directory names: `persistence.memory_service.MemoryService`, `persistence.advanced_memory.AdvancedMemoryManager`, and `memory.session_memory.SessionMemory` all execute. Choosing `memory_v2/` solely from its name would replace the path that actually supplies approved context.

## Dependency diagram

Solid arrows show captured calls. Dotted arrows show static wiring or proposed future consolidation, labeled accordingly. This diagram does not imply that every alternative is on the chat path.

```mermaid
flowchart TD
    HTTP["Local FastAPI API"] --> CHAT["ConversationService"]
    CHAT --> MODEL["MockLLMProvider fixture"]
    CHAT --> COMPILER["agent/compiler context compilation"]
    CHAT --> SESSION["memory/SessionMemory"]
    CHAT --> APPROVED["persistence/MemoryService"]
    CHAT --> ADVANCED["persistence/AdvancedMemoryManager"]
    CHAT --> HEALTH["brain_ledger provider health"]
    HTTP --> LEDGER["run_ledger turn telemetry"]
    HTTP --> TOOLS["tool execution + approval endpoints"]
    TOOLS --> RUNTIME["agent/AgentRuntime"]
    RUNTIME --> SQL["agent/persistence"]
    RUNTIME --> FILES["real file_write / file_read"]
    HTTP --> SWARM["agents/AgentOrchestrationService"]
    SWARM --> SUPERVISOR["SupervisorAgent simulated dispatcher"]
    SUPERVISOR --> EVENTS["agents/event_log"]
    HTTP --> SCHEDULE["autopilot schedule API"]
    SCHEDULE --> SCHEDULER["AutopilotScheduler"]
    SCHEDULER --> WORKER["AutopilotWorker"]
    WORKER --> CONTINUE["WorkflowExecutor checkpoint-list continuation"]
    HTTP -. "other registered kernel path" .-> V2["memory_v2"]
    HTTP -. "other registered brain path" .-> BRAIN["brain/coordinator"]
    TESTS["tests only"] -.-> DURABLE["durable/runtime"]
    CODING["coding/service"] -. "untraced static consumer" .-> PROCESS["sandbox/process_adapter"]
    CODINGTOOLS["coding_agent_tool + clean_room_loop"] -. "untraced static consumer" .-> AGENTSANDBOX["agent/sandbox"]
    EXPORT["sandbox package facade"] -. "export only" .-> DOCKER["sandbox/docker_adapter"]
    SQL -. "proposed migration" .-> RUNS["future runs/ contracts + authoritative store"]
    EVENTS -. "proposed migration" .-> RUNS
    DURABLE -. "proposed behavior port" .-> RUNS
    LEDGER -. "proposed telemetry projection" .-> RUNS
```

## Decisions for owner review

### Agent pair

**KEEP `agent/runtime.py::AgentRuntime` as the canonical runtime basis.** B calls execute twice for real filesystem tools and persists through AgentPersistenceService; the agent-marked chat also creates a run. The broader `agent/` count in ordinary chat comes mainly from context compilation, not an autonomous tool loop. Keeping this basis preserves real API execution and durable state with less migration risk than starting from a test-only orchestrator. It still needs a single planning/execution loop in 1e; this is a foundation choice, not a claim that its current default responder is a complete planner.

**MERGE-INTO `agent/` the useful `agents/` DAG, specialist registry, budgets, approval and team contracts; RETIRE the parallel supervisor execution loop after parity gates.** B proves `agents/` is a separate live HTTP subsystem, so wholesale deletion would break endpoints and stored task/event data. However its three dispatches use deterministic canned outputs, including a QA success report without a test subprocess. Preserve the API/event adapters and useful scheduling semantics while binding execution and verification to the real tool runtime. `agents/orchestrator.py` has a test importer but no production importer or captured calls; retire that extra orchestration entry after its unique tests/behavior are accounted for. The same uniqueness check applies to `agent/kernel.py::HinaaAgent`, which is facade-exported and tested but untraced here.

### Memory and brain family

**KEEP `memory/` as the future public boundary, with its active SessionMemory working layer; MERGE-INTO it the currently active persistence MemoryService and AdvancedMemoryManager behavior during 1f.** A/B/D call these three facilities; D proves approved persisted context crosses conversations. Retain approval/privacy semantics, user scoping, exact archives and existing database records while exposing one working/episodic/semantic/procedural interface. A directory rename without preserving these paths would regress the demonstrated recall. This PR makes no memory code moves.

**MERGE-INTO `memory/working` only the unique useful `memory_v2/` capabilities; RETIRE its second store/manager after callers migrate.** The current main module constructs MemoryManagerV2 for a different cognitive kernel, but none of the four flows calls its methods. Its in-memory lists are not evidence of cross-session persistence. Preserve any useful project/procedural contract with explicit tests; do not replace the working persisted recall path with an untraced manager just because it has newer layer names.

**MERGE-INTO the canonical agent planner/specialist boundary the useful `brain/` coordinator; RETIRE its independent loop after endpoint parity.** It has a main.py importer and dedicated security/behavior tests, so zero captured calls do not establish dead code. It represents another registered entry point, not the active personal-memory store. Preserve the specialist semantics, endpoint authorization and UI event adapter while eliminating the extra run lifecycle in 1e. Review the untraced brain endpoint separately before deleting implementation.

**KEEP `brain_ledger.py` as a provider-health projection, excluded from personal-memory consolidation.** Its functions execute on every captured model turn and main/services consume it for routing/health evidence. The name “brain” does not make it a semantic-memory layer. Folding its health/fingerprint semantics into user facts would mix operational credentials/configuration provenance with personal context. A later telemetry namespace move may be appropriate, but it must preserve health callers and should not be disguised as memory unification. This is an explicit proposed refinement of the earlier “fold or retire brain_ledger” assumption.

### Run/state/event family

**MERGE-INTO future `runs/` the authoritative state behavior in `agent/persistence.py`.** B has 69 calls into that module in this capture, directly backing actual execution. Carry transactionality, ownership and recovery mappings into the new SQLite/Alembic/Postgres-compatible store and preserve old run IDs. Keep a thin compatibility adapter until existing main/runtime callers and their persistence tests are migrated. This is the observed state-store basis for 1d.

**MERGE-INTO `runs/` the replay/event behavior of `agents/event_log.py`.** B calls this store through the separate swarm path, and it also has a copy-to-Postgres consumer. Preserve sequencing, tenant/task identity, replay and existing data migration instead of introducing a second new event database. Its presence is not proof that ordinary chat uses this log: A/D use the turn ledger instead.

**MERGE-INTO `runs/` the unique idempotency/checkpoint/hash-chain behavior from `durable/runtime.py`; RETIRE that alternate runtime after its tests pass against the unified implementation.** It has two test importer files, zero production importer files, and zero captured entries. That supports porting required behavior without making this file the canonical live engine. In 1d verify crash resume, duplicate side-effect suppression and tamper detection against durable SQL state; do not simply copy the module's architectural claims or file-checkpoint design.

**MERGE-INTO `runs/telemetry` the `run_ledger.py` read/telemetry projections.** A/B/D call it, while the scheduled workflow C does not. Its documented best-effort/non-fatal error policy is appropriate for telemetry but unsuitable as the sole authoritative task store. Keep turn/TTS/motion/receipt consumers readable through adapters while separating critical run-state writes from optional UI/diagnostic writes. C additionally shows that autopilot has its own lifecycle/store; 1d must define a scheduler-to-canonical-run link, not assume it already exists.

### Sandbox family

**KEEP `sandbox/docker_adapter.py` as the optional stronger isolation implementation behind the shared sandbox boundary.** It has only the package facade as a direct importer and no captured executions or directly importing collected tests. This is insufficient to call it production ready or to delete it as dead code. Container capability, filesystem/network restrictions and real Docker smoke tests must gate deployment; do not silently downgrade to a process when required isolation is unavailable.

**KEEP `sandbox/process_adapter.py` as an explicitly bounded local-development implementation of that boundary.** It has a real `coding/service.py` consumer and six cases in a directly importing test file. None of the measured flows starts a coding sandbox, so this capture does not validate command isolation. Preserve executable resolution, environment scrubbing and filesystem/output limits, and label its weaker isolation honestly.

**MERGE-INTO `sandbox/` the unique security/result-parsing behavior from `agent/sandbox.py`; RETIRE its duplicate implementation after coding-agent and clean-room callers migrate.** Three production consumer files and three direct test files mean immediate removal would break existing coding surfaces. There are zero command-execution hits in the four traces; that is a coverage limit rather than proof of disuse. Before a later sandbox consolidation, run real command, timeout, traversal, credential-redaction and failure-parser tests against both the existing and chosen adapter. No sandbox implementation is moved here.

## Dead-code candidates and limits

No implementation module **inside the requested families** has both zero static importer files and zero captured entries under this inventory's definition. Facade exports and tests are counted, so test-only `agents/orchestrator.py` and `durable/runtime.py` are “not on a measured production path,” not “zero importers.”

The wider scan identifies these non-package implementation files with zero resolved static/literal importers and zero captured entries:

- `apps/api/hinaa_api/provider_capabilities.py`
- `apps/api/hinaa_api/providers/cx_quota.py`
- `apps/api/hinaa_api/providers/gemini_live.py`
- `apps/api/hinaa_api/tools/captcha_solver.py`
- `apps/api/hinaa_api/tools/cloud_image.py`

Treat them as **RETIRE candidates pending external/plugin/CLI lookup audit**, not proved unreachable code. Package `__init__.py` files are excluded because Python initializes parents implicitly; a missing direct AST edge cannot establish dead package code. Variable dynamic loaders and the four-flow boundary also limit the conclusion. No candidate is deleted in this PR.

## Reproduction and review gates

From the repo root, using the backend Python environment:

```powershell
$env:PYTHONUTF8 = "1"
$env:HINAA_ARCH_TRACE = "1"
& $python apps/api/scripts/trace_architecture.py --output .runtime/p1c-trace.json --export-dir docs/evidence
# Run in apps/api; capture full pytest node IDs, not just the summary.
& $python -m pytest --collect-only -q -o addopts= --basetemp=$collectionTemp > $collectionFile
# Back at repo root:
& $python apps/api/scripts/map_architecture.py --collection $collectionFile --output docs/evidence/p1c-static-map.json
```

Set `$python` to the repo backend interpreter; `$collectionTemp` and `$collectionFile` to unique temporary paths. On Windows, write redirected text as UTF-8. Each trace child creates isolated state under `.runtime/p1c-state/`; it does not use the owner's real memories or credentials. Startup still constructs several unmeasured singleton services. The scoped source digest lets a reviewer check that trace and static data describe the same runtime code.

The requested leftovers have four API regressions covering pgsgrove/seekai/tokentable/cavoti before stream headers, alongside the existing xKiro case. The PROVIDER_UNAVAILABLE message now asks for retry or a user-chosen model without naming Gemini. Tracing stays off by default.

Validation totals and all six final CI job links are in the PR description. Coding/sandbox execution, the alternate cognitive/brain endpoints, generic autopilot executor wiring, real paid models and autonomous tool-loop completion remain unverified by these four flows. Owner review of these decisions is required before 1d; this PR implements no new run engine or orchestrator.

## Complete direct importer lists

These lists include internal facade imports, tests and scripts. The JSON artifact adds exact target modules, static/dynamic-literal edge kinds, Python logical line numbers, direct test files and test-function definition counts.

### agent/

- `apps/api/hinaa_api/agent/__init__.py`
- `apps/api/hinaa_api/agent/bridge.py`
- `apps/api/hinaa_api/agent/cancellation.py`
- `apps/api/hinaa_api/agent/coding_agent.py`
- `apps/api/hinaa_api/agent/compiler.py`
- `apps/api/hinaa_api/agent/context.py`
- `apps/api/hinaa_api/agent/events.py`
- `apps/api/hinaa_api/agent/intent.py`
- `apps/api/hinaa_api/agent/kernel.py`
- `apps/api/hinaa_api/agent/persistence.py`
- `apps/api/hinaa_api/agent/planner.py`
- `apps/api/hinaa_api/agent/recovery.py`
- `apps/api/hinaa_api/agent/repair.py`
- `apps/api/hinaa_api/agent/runtime.py`
- `apps/api/hinaa_api/agent/scheduler.py`
- `apps/api/hinaa_api/agent/validation.py`
- `apps/api/hinaa_api/agent/verifier.py`
- `apps/api/hinaa_api/cognitive/context_compiler.py`
- `apps/api/hinaa_api/main.py`
- `apps/api/hinaa_api/repository/mapper.py`
- `apps/api/hinaa_api/services.py`
- `apps/api/hinaa_api/tools/clean_room_loop.py`
- `apps/api/hinaa_api/tools/coding_agent_tool.py`
- `apps/api/tests/context_ab_benchmark.py` (test)
- `apps/api/tests/test_advanced_architecture.py` (test)
- `apps/api/tests/test_agent_acceptance.py` (test)
- `apps/api/tests/test_agent_durability.py` (test)
- `apps/api/tests/test_agent_execution_v2.py` (test)
- `apps/api/tests/test_agent_kernel.py` (test)
- `apps/api/tests/test_agent_runtime_foundation.py` (test)
- `apps/api/tests/test_agent_stream_integration.py` (test)
- `apps/api/tests/test_behavioral_metrics.py` (test)
- `apps/api/tests/test_claude_level_parity.py` (test)
- `apps/api/tests/test_coding_agent_loop.py` (test)
- `apps/api/tests/test_cognitive_context_compiler.py` (test)
- `apps/api/tests/test_companion_repair.py` (test)
- `apps/api/tests/test_context_authority_p015.py` (test)
- `apps/api/tests/test_context_compiler.py` (test)
- `apps/api/tests/test_context_compiler_b2.py` (test)
- `apps/api/tests/test_context_compiler_b21.py` (test)
- `apps/api/tests/test_dogfood_live_repo.py` (test)
- `apps/api/tests/test_durable_continuous_loop.py` (test)
- `apps/api/tests/test_durable_recovery.py` (test)
- `apps/api/tests/test_e2e_200_turn_context.py` (test)
- `apps/api/tests/test_exa_tool.py` (test)
- `apps/api/tests/test_image_search_intent.py` (test)
- `apps/api/tests/test_prompt_injection_hardening.py` (test)
- `apps/api/tests/test_sandbox_security.py` (test)
- `apps/api/tests/test_tool_policy.py` (test)
- `apps/api/tests/test_untrusted_content_isolation.py` (test)
- `apps/api/tests/test_verification_engine.py` (test)
- `apps/api/tests/test_web_search_intent.py` (test)

### agents/

- `apps/api/hinaa_api/agents/__init__.py`
- `apps/api/hinaa_api/agents/budget.py`
- `apps/api/hinaa_api/agents/dispatcher.py`
- `apps/api/hinaa_api/agents/event_log.py`
- `apps/api/hinaa_api/agents/handoff.py`
- `apps/api/hinaa_api/agents/hierarchy_planner.py`
- `apps/api/hinaa_api/agents/hierarchy_supervisor.py`
- `apps/api/hinaa_api/agents/planner.py`
- `apps/api/hinaa_api/agents/policy_bridge.py`
- `apps/api/hinaa_api/agents/reflection.py`
- `apps/api/hinaa_api/agents/registry.py`
- `apps/api/hinaa_api/agents/resume.py`
- `apps/api/hinaa_api/agents/service.py`
- `apps/api/hinaa_api/agents/supervisor.py`
- `apps/api/hinaa_api/agents/verifier.py`
- `apps/api/hinaa_api/main.py`
- `apps/api/hinaa_api/persistence/copy_sqlite_to_postgres.py`
- `apps/api/hinaa_api/routers/agents_router.py`
- `apps/api/scripts/run_mode_comparison_benchmark.py`
- `apps/api/tests/agents/test_a11_suite.py` (test)
- `apps/api/tests/agents/test_h12_suite.py` (test)
- `apps/api/tests/autopilot/test_a13_suite.py` (test)
- `apps/api/tests/test_advanced_architecture.py` (test)
- `apps/api/tests/test_specialist_agent_harness.py` (test)
- `apps/api/tests/test_worker_hive_results.py` (test)

### memory/

- `apps/api/hinaa_api/agents/reflection.py`
- `apps/api/hinaa_api/main.py`
- `apps/api/hinaa_api/memory/__init__.py`
- `apps/api/hinaa_api/memory/contradictions.py`
- `apps/api/hinaa_api/memory/graph.py`
- `apps/api/hinaa_api/memory/ingestion.py`
- `apps/api/hinaa_api/memory/lifecycle.py`
- `apps/api/hinaa_api/memory/repository.py`
- `apps/api/hinaa_api/memory/retrieval.py`
- `apps/api/hinaa_api/memory/service.py`
- `apps/api/hinaa_api/persistence/copy_sqlite_to_postgres.py`
- `apps/api/hinaa_api/routers/memory_p10_router.py`
- `apps/api/hinaa_api/services.py`
- `apps/api/tests/agents/test_a11_suite.py` (test)
- `apps/api/tests/memory/test_m10_suite.py` (test)
- `apps/api/tests/memory/test_postgres_memory_search.py` (test)
- `apps/api/tests/security/test_s15_suite.py` (test)
- `apps/api/tests/test_context_compaction.py` (test)
- `apps/api/tests/test_contracts.py` (test)
- `apps/api/tests/test_conversation_brain.py` (test)
- `apps/api/tests/test_hina_conversation_eval.py` (test)
- `apps/api/tests/test_hina_single_model_fix.py` (test)

### memory_v2/

- `apps/api/hinaa_api/main.py`
- `apps/api/hinaa_api/memory_v2/__init__.py`
- `apps/api/hinaa_api/memory_v2/manager.py`
- `apps/api/tests/test_cognitive_core.py` (test)
- `apps/api/tests/test_memory_v2.py` (test)

### brain/

- `apps/api/hinaa_api/brain/__init__.py`
- `apps/api/hinaa_api/brain/coordinator.py`
- `apps/api/hinaa_api/main.py`
- `apps/api/tests/security/test_brain_run_endpoint_gate.py` (test)
- `apps/api/tests/security/test_brain_run_gate.py` (test)
- `apps/api/tests/test_hina_brain_coordinator.py` (test)

### brain_ledger.py

- `apps/api/hinaa_api/main.py`
- `apps/api/hinaa_api/services.py`
- `apps/api/tests/conftest.py` (test)
- `apps/api/tests/test_brain_ledger_badge.py` (test)
- `apps/api/tests/test_capability_honesty.py` (test)
- `apps/api/tests/test_coarena_provider.py` (test)
- `apps/api/tests/test_omniroute_fallback.py` (test)
- `apps/api/tests/test_provider_completeness.py` (test)
- `scripts/check_configured_chat.py`

### run_ledger.py

- `apps/api/hinaa_api/main.py`
- `apps/api/hinaa_api/services.py`
- `apps/api/hinaa_api/tools/action_guard.py`
- `apps/api/hinaa_api/tools/browser_agent.py`
- `apps/api/hinaa_api/tools/ide_workflow.py`
- `apps/api/hinaa_api/tools/whatsapp.py`
- `apps/api/tests/test_action_guard.py` (test)
- `apps/api/tests/test_desktop_ide_whatsapp.py` (test)
- `apps/api/tests/test_run_ledger.py` (test)
- `scripts/hina_demo.py`
- `scripts/ledger_report.py`

### durable/runtime.py

- `apps/api/tests/test_durable_runtime_temporal.py` (test)
- `apps/api/tests/test_osworld_scorecard_eval.py` (test)

### agents/event_log.py

- `apps/api/hinaa_api/agents/__init__.py`
- `apps/api/hinaa_api/agents/hierarchy_supervisor.py`
- `apps/api/hinaa_api/agents/service.py`
- `apps/api/hinaa_api/agents/supervisor.py`
- `apps/api/hinaa_api/persistence/copy_sqlite_to_postgres.py`
- `apps/api/tests/agents/test_a11_suite.py` (test)
- `apps/api/tests/agents/test_h12_suite.py` (test)

### agent/persistence.py

- `apps/api/hinaa_api/agent/runtime.py`
- `apps/api/hinaa_api/main.py`
- `apps/api/tests/test_agent_durability.py` (test)
- `apps/api/tests/test_durable_recovery.py` (test)

### sandbox/docker_adapter.py

- `apps/api/hinaa_api/sandbox/__init__.py`

### sandbox/process_adapter.py

- `apps/api/hinaa_api/coding/service.py`
- `apps/api/hinaa_api/sandbox/__init__.py`
- `apps/api/tests/coding/test_phase09_autonomous_workflow.py` (test)

### agent/sandbox.py

- `apps/api/hinaa_api/agent/coding_agent.py`
- `apps/api/hinaa_api/tools/clean_room_loop.py`
- `apps/api/hinaa_api/tools/coding_agent_tool.py`
- `apps/api/tests/test_coding_agent_loop.py` (test)
- `apps/api/tests/test_dogfood_live_repo.py` (test)
- `apps/api/tests/test_sandbox_security.py` (test)


## Phase 1f implementation

The accepted memory consolidation is implemented in [Phase 1f evidence](p1-1f-memory.md).
The trace above is the historical 1c baseline. Active personal-memory callers now share
`memory.MemorySystem`; the persistence paths are adapters, cognitive working views use
that system, and memory_v2 has been removed. brain_ledger remains provider-health only.
