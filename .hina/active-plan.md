# Hina active plan

## Phase 1 step 1d
Branch codex/p1-1d from main 086cf74c. Architecture decisions accepted.
A1 separate commit: mark simulated agents dispatch in API/events/receipts/UI. Simulated QA never claims tests passed.
A2 accepted order: 1e is autonomous chat tool loop first; memory follows in 1f.
Build runs/ contracts, SQL state/events/budgets, Alembic migration, sequenced replay/SSE, idempotency/hash chain and thin legacy adapters. Preserve IDs, owner checks and source rows.
Keep run_ledger telemetry. Link autopilot jobs to canonical runs.
CI kill tests: crash after write before receipt and with pending approval; restart/resume with one side effect.

## Acceptance
Targeted and full checks; six CI jobs green; push draft PR, report SHA. Do not merge or start 1e.
Checkpoint before edits captured at most 600 files; Git 086cf74c is complete source rollback.
Exactly-once claims are limited to reconciliable/idempotent effects; unknown external outcomes pause for reconciliation.

## Phase 1 item #2
Never silently replace the user's model choice.

## Next
Owner reviews and merges 1d before authorizing 1e.
