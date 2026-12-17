# Hina active plan

## Phase 1 step 1c - evidence and decisions
Branch codex/p1-1c from main cc388b6b. No runtime moves or deletions.
Trace four local API flows with mock/offline providers: casual chat, agent task with 2+ actual tools, scheduled autopilot job, memory write/recall across two conversations.
Record module/class call counts and static importers, test counts, lines and trace hits for agent, memory, ledger and sandbox alternatives.
Write docs/architecture.md with trace evidence, Mermaid dependencies and proposed KEEP / MERGE-INTO / RETIRE decisions. Zero observed hits do not prove dead code.

## Phase 1 item #2 leftovers
Validate pgsgrove/seekai/tokentable/cavoti IDs before stream headers, with four regressions.
Remove the switch-to-Gemini error wording. Never silently replace the user's choice.

## Acceptance
Tracing is temporary and removed, or explicitly off by default with a test.
Push one draft PR; all six required CI jobs green; report SHA. Do not merge or start 1d.
Checkpoint 20261217-190911-554dea captured 600 files; Git cc388b6b is the complete source rollback reference.

## Next
Owner reviews the architecture decisions before 1d. No consolidation is authorized in this PR.
