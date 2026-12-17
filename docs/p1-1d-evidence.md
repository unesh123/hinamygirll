# Phase 1d: canonical runs
Base: main 086cf74c. A1 simulation honesty is a separate preceding commit.

## State and migration
The accepted basis is retained: agent_runs, agent_plans and agent_steps keep their IDs,
ownership and state behavior. Their write implementation lives in runs/agent_state.py;
agent/persistence.py is a compatibility import. run_heads, run_events, run_values and
run_effects add budgets, ordered replay, approval persistence and effect intents.
Alembic 0002 imports old agent_events, preserving IDs, payloads and original cursors.
Source rows and durable JSON files remain intact. Downgrade refuses destructive removal.
Back up the database and legacy checkpoint/event directories before upgrading.
agents/event_log and durable/runtime delegate to runs/. run_ledger remains telemetry.
Autopilot retains its lease scheduler and projects each existing job ID into the canonical
run ID; its routes bind the authenticated owner. No autonomous chat loop changes.

## Contracts and access
RunStatus has the eight mission states. Budget includes steps, wall time, cost, parallelism
and depth. Costs use integer microdollars internally. Events use per-run transactional
sequence numbers and a SHA-256 previous-hash chain, checked before SSE headers.
GET /v1/runs/{id}/events supports Last-Event-ID or after, plus follow=false for snapshots.
Canonical reads and streams enforce ownership. Legacy states are mapped at the boundary.

## Crash evidence
tests/test_runs_kill_recovery.py starts an actual uvicorn subprocess, requests a real
file_write, SIGKILLs/TerminateProcesses it after writing before receipt commit, and restarts
on the same database. The second case kills while approval is pending. Both assert the
same run ID succeeds, content matches, the audited file-write count is exactly one, and
reusing the consumed approval cannot execute again. Both passed locally (41.01 seconds).
Both SQLite and Postgres workflows explicitly run these tests, in addition to the full
suite; the Postgres harness uses the CI database URL.

Exactly-once recovery is deliberately limited to verifiable file content and completed
idempotency receipts. Unknown in-flight external outcomes are refused pending reconciliation;
there is no claim of generic exactly-once delivery to arbitrary remote systems. A reconciled
effect never marks unrelated steps complete. Paid model usage integration and an autonomous
chat loop are not implemented here; zero-cost defaults do not grant a paid allowance.

## Verification ledger
- Frontend production build/typecheck: passed.
- Frontend unit tests: 121 files, 839 passed, 2 existing todos.
- Frontend lint: passed with existing warnings.
- API undefined-name lint: passed.
- Adapter checks before owner binding: 256 passed, one owner-link regression found and fixed.
- Initial full API run: 3419 passed, 7 skipped, 4 failures, 6 warnings. All four failures were reproduced and corrected: memory-disabled run persistence (PDF/image tools), replay mixing caches, and provider-error preservation. Combined regression rerun: 63 passed. Latest full CI is required before review.
- Six required CI jobs: results recorded in the PR after completion.
- Rendered shell: inspected at 1440x900 and 390x844; both have zero horizontal overflow, zero broken images and zero page errors. Interactive controls: 81 desktop, 66 mobile. This verifies the shell layout, not every connected service.
- Final targeted run: 17 passed, including both hard-kill cases, canonical store and legacy durable import.

## Next
Review and merge 1d only. Accepted 1e is the real autonomous chat tool loop through
AgentRuntime, policy/approval, result feedback and budgets. Memory consolidation follows in 1f.
