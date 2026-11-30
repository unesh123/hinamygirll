# Architectural & Upstream Integration Decisions (`PROJECT INFINITY`)

## ADR-001: Preserve HINA PostgreSQL/SQLite Schema as Single Authority
- **Decision**: Keep `apps/api/hinaa_api/persistence/migrations.py` (`0001`–`0019`, 49 tables) and Clerk/API-key auth (`persistence/auth.py`) as the sole source of truth. Never merge LibreChat's MongoDB/Meilisearch schemas or Auth layers.
- **Status**: Enforced.

## ADR-002: Provider Independence Over Single-Vendor Lock-In
- **Decision**: Treat `openai-responses` strictly as an explicit opt-in adapter. Route general and autonomous turns through verified operational custom gateways (`gemini`, `xkiro`, `coarena`, `toptools`, `cantrust`) with strict response-model honesty checks and capability-aware routing (`PROVIDER_CAPABILITIES.json`).
- **Rationale**: Official OpenAI credits and several secondary aggregator accounts are currently exhausted, whereas custom gateways (`coarena`, `xkiro`, `toptools`, `gemini`) passed live 200 OK probes including native tool calls.

## ADR-003: Selective Upstream Adoption vs Redundant Frameworks
Evaluated against §06 candidate list:
- **Adopt / Keep**:
  - `openai/codex` (`dfd76bb`): Read-only review specialist live; evaluate App-Server JSON-RPC with explicit HINA human-approval bridge in Phase 5 alongside existing `coding_agent.py` + worktrees.
  - `LibreChat` (`4700c44`): Reuse conversation UX patterns (branching/editing, citations, search) natively inside HINA React components instead of framing external apps; keep Compose instance externally isolated.
  - `playwright`, `FFmpeg`, `three` + `@react-three/fiber` + `@pixiv/three-vrm`, `mermaid`, `katex`, `openpyxl`, `reportlab`, `opentelemetry-sdk`: Already installed and integrated cleanly.
  - Selective next additions (when justified in Phase 3–5): `@monaco-editor/react` (Developer Studio editor), `echarts` or `plotly.js` + `duckdb` (Analytics Studio deterministic compute), `@tanstack/react-table` (structured data grids), AG-UI compatible event fields in `agentEvents.ts`.
- **Skip / Defer to Prevent Duplication**:
  - `langgraph` (redundant with HINA's `AgenticLoopRunner` + `DurableRuntime` hash-chained workflows).
  - External `temporalio` cluster / standalone `redis` / `mongodb` (unnecessary operational weight locally until multi-host horizontal scaling is needed; SQLite WAL + PostgreSQL + `DurableRuntime` satisfy checkpointing).

## ADR-004: Replace `str.startswith` Path Checks with `Path.is_relative_to`
- **Decision**: Eliminate all remaining prefix-based filesystem containment checks (`coding_agent.py`, `packager.py`, `project_engine.py`, `creative/assets/manager.py`) using `Path.is_relative_to()` + regression tests.
