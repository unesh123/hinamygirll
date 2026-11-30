# HINA System & Database Baseline (`feat/hina-upstream-integration`)

## Audited References
- **Pack Audited Commit:** `6886133ad110cfd04cfd0b020c497d5e86b51175`
- **Current Base Commit:** `414ad036d6b04a99bb825be7bde1248014da8921` (`feature/hina-motion-upgrade`)
- **Integration Branch:** `feat/hina-upstream-integration`

## Runtime & Database Inventory
- **Backend Runtime:** Python `3.14.4` (`apps/api/.venv/Scripts/python.exe`), FastAPI modular monolith (`apps/api/hinaa_api/main.py`).
- **Frontend Client:** React `19.2.8`, TypeScript `7.0.2`, Vite `8.1.5`, Tailwind `^4.3.3` (`apps/web/package.json`).
- **Database Configuration (`apps/api/hinaa_api/persistence/db.py`):**
  - Supports PostgreSQL (`postgresql+psycopg://`, pooled via `QueuePool`) and local SQLite WAL (`sqlite+pysqlite://`).
  - Current `.env.local` setting resolves to `sqlite+pysqlite` (not a live remote production Postgres connection in this local session).
  - Migrations (`apps/api/hinaa_api/persistence/migrations.py`): `19` migration definitions (`0001` through `0019`), unmodified in this integration.
- **Auth & Tenant Isolation (`apps/api/hinaa_api/persistence/auth.py`):**
  - Clerk JWT / API key (`Bearer hk_...`) / loopback dev guard (`resolve_auth`, `conversation_auth`).
  - Rejects dev-auth bypass in production (`test_auth_tenant_boundaries.py`).
- **Agent Runtimes (Verified Status):**
  - `Runtime B` (`apps/api/hinaa_api/agent/live_agentic_service.py`, `agentic_runner.py`): native `tool_calls`, defaults to 31 tools (`DEFAULT_AGENTIC_TOOLS`).
  - `Runtime A` (`apps/api/hinaa_api/harness/agent_step.py`, `tool_surface.py`): exposes 191 unified tools (`build_surface()`), blocking POST JSON-in-text turns + `LoopEventBus` SSE.
  - `OpenAI Responses (Opt-In)`: implemented in `apps/api/hinaa_api/providers/openai_responses.py` (`providerMode="openai-responses"`).
  - `Codex Read-Only Specialist`: implemented in `apps/api/hinaa_api/integrations/codex_specialist.py` and `apps/api/hinaa_api/tools/codex_review_tool.py`. Preserves `agent/coding_agent.py` and `tools/coding_agent_tool.py` unchanged.

## Codex App-Server / SDK Edit-Capability Evaluation (`codex @ dfd76bb`)
- Pinned upstream `codex-rs/app-server` exposes structured JSON-RPC thread/turn flows (`experimentalApi: true`, `requiredHumanApproval: true`, `item/commandExecution/requestApproval` with explicit `accept` / `decline` / `cancel`, and `thread/list` account scoping).
- Decision: Keep `codex_review` strictly `--sandbox read-only` against server-selected secret-free checkouts initially; preserve HINA's existing `coding_agent` (`agent/coding_agent.py`) + git worktrees for verified edits until isolated App Server human-approval checkpoints are wired cleanly.

## Known Environment Blockers Observed
1. Docker Desktop daemon (`//./pipe/dockerDesktopLinuxEngine`) is not running locally; pinned LibreChat Compose containers cannot boot until Docker is started.
2. Local `codex login status` reported invalid JSON in pre-existing host `C:\Users\unesh\.codex\codex-models.json` (`map`, expected `sequence`). HINA's `codex_specialist` supports `HINAA_CODEX_HOME` isolation to avoid colliding with broken host global configs.

## Phase 2-3 Security, EditKit & Intent Hardening Summary
- **Boundary & Subprocess Hardening:** Replaced `str.startswith` path checks with `Path.is_relative_to()` across `coding_agent.py`, `project_engine.py`, `packager.py`, `creative/assets/manager.py`, and new `motion_studio/editkit_engine.py` (`asset://<id>` + workspace isolation, `shell=False` argv-only `ffmpeg`/`ffprobe`/SAPI invocations).
- **EditKit Creative Pipeline:** Integrated 5 server-confined tools (`editkit_probe`, `editkit_analyze`, `editkit_validate_timeline`, `editkit_render`, `editkit_qc`), extended `code_animation_tool.py` (`90.0s` cap, HTML-declared `DURATION`, `1080x1920` portrait verify), fixed libass Devanagari matra shaping (`Spacing: 0.0`, `Encoding: 0`, `\fsp0`), and verified end-to-end 15s vertical video production + frame contact-sheet inspection.
- **Identity & Correction Routing:** Self-capability inquiries and user correction rejections (`"No, I mean features"`) suppress pre-search and clear poisoned `DialogueState` tool results cleanly.
- **UI & Diagnostics:** Collapsed `hina-diagnostics`/`diff` markdown fences with XSS escaping, inline `VideoArtifact` rendering for both `render_code_animation` and `editkit_render`, `AppShell` flex containment under open `Inspector`, and `ShellBar` dropdown z-index above `TopBarV6`.
