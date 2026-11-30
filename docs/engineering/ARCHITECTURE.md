# HINA OS Architecture Audit (`feat/hina-upstream-integration`)

## 1. High-Level System Topology
HINA is currently structured as a modular FastAPI monolith (`apps/api/hinaa_api/`) paired with a React 19 + TypeScript + Vite 8 web client (`apps/web/src/`) and an Electron desktop shell (`apps/desktop/`).

- **Backend Surface (`apps/api/hinaa_api/`)**: `70` subpackages, `307` registered HTTP/WebSocket routes, `216` registered tools across risk tiers `0..4` (`0` unmapped policy rules), and `19` SQLAlchemy migrations (`0001`–`0019`, `49` database tables).
- **Frontend Surface (`apps/web/src/`)**: `14` top-level directories, dual-mode shell (`Workspace` at `/workspace` vs `Companion` at `/companion`), right-hand `Inspector` pane (`Plan`, `Tools`, `Memory`, `Integrations`), VRM 3D canvas (`@pixiv/three-vrm`), KaTeX/Mermaid markdown renderer, and Zod-validated agent event contracts (`features/chat/contracts/agentEvents.ts`).
- **Desktop Shell (`apps/desktop/src/main.cjs`)**: Embedded static asset HTTP server + `/api`/`/v1`/`/health` reverse proxy with cloud failover and transparent companion overlay window.

## 2. Critical Duplications & Architectural Debt Found
1. **Fragmented Agent Execution Loops**:
   - **Runtime A** (`harness/agent_step.py` + `tool_surface.py` + `routers/loop_router.py`): JSON-in-text turn actions over 191 tools + `LoopEventBus`.
   - **Runtime B** (`agent/live_agentic_service.py` + `agent/agentic_runner.py`): Native OpenAI/Gemini `tool_calls` over 31 `DEFAULT_AGENTIC_TOOLS` + `.hina/agentic_runs/` traces.
   - **Project Engine** (`coding/project_engine.py`): Separate workspace synthesizer & preview manager.
   - **Codex Specialist** (`integrations/codex_specialist.py`): Pinned CLI `codex-cli 0.153.4` (`--sandbox read-only`) + `RunLedger`.
   - **Consolidation Target (Phase 2/5)**: Canonical typed event envelope across agent turns, single tool dispatch contract, and unified execution receipts in `RunLedger`.
2. **Four Overlapping Memory Implementations**:
   - `persistence/memory_service.py` (authoritative SQLite/Postgres ORM store) vs `persistence/advanced_memory.py` + `persistence/episode_service.py` vs `memory/` (`MemoryService`, graph, contradictions, retrieval) vs `memory_v2/` (pure in-memory `defaultdict` partitions).
   - **Consolidation Target (Phase 7)**: Route all partition writes/queries through DB-backed `persistence/` stores so memory survives restarts without split brain.
3. **Provider Routing & Identity Gaps**:
   - Live probes showed 5 working providers (`gemini`, `xkiro` w/ `openai/gpt-5.6-sol`, `coarena` w/ `deepseek-v4-1-flash-1017`, `toptools`, and `cantrust` w/ caveat on native `tool_calls`) and multiple exhausted/misconfigured gateways (`codecraft` 402, `agent-router` 429 credits + stale model ID, `claude` 403 balance, `seekai` silent swap `claude-sonnet` -> `MiniMax-M2.7`).
   - `ResilientProviderRouter` (`cognitive/resilient_router.py`) only scores 5 legacy providers and omits `coarena`, `xkiro`, `toptools`, and `cantrust`.
   - `OpenAILLMProvider` (`providers/openai_llm.py`) did not inspect the response `model` field to expose silent gateway model swaps.
4. **Workspace Containment Bugs (`str.startswith` without path separator)**:
   - Found 4 boundary bypass defects in: `agent/coding_agent.py:82`, `artifacts/packager.py:188`, `coding/project_engine.py:89`, `creative/assets/manager.py:43,222`. Must use `Path.is_relative_to(...)`.
5. **Frontend Adaptive Layout Defects (Verified Live)**:
   - `.shell-bar__nav` (`ShellBar.tsx`) overflows/clips right-side navigation links at `1440px`.
   - Opening the 340px `Inspector` squeezes the workspace width, clipping composer right-side action buttons.
   - `_HinaOsCommandStrip` + mobile transcript layout leaves insufficient separation above scrolled messages.

## 3. Dependency Highlights (AST-Measured)
Machine-readable package imports, 307 routes, and 216 tool audit counts are stored in `docs/engineering/DEPENDENCY_GRAPH.json`.
