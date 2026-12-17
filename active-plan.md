# Phase 0 final review — December 17

## Current scope
Branch codex/hina-phase0, PR #37. Finish Phase 0 only. No merge or Phase 1 implementation is authorized in this session.
The owner accepted green CI in place of the earlier two-consecutive-local-green gate and deferred the two flaky areas to Phase 1.
All six CI jobs were confirmed green on e9c83ef8 before these final corrections.
Checkpoint 20261217-121817-16884b reached 600 files; e9c83ef8 is the complete source rollback reference.

## Final corrections
- Restored desktop routing for executable and shortcut targets ending in .exe, .app and .lnk.
- Regression coverage includes launch myeditor.exe, open notepad.exe, .app, .lnk and uppercase extensions with sentence punctuation.
- Explicit HTTP(S) download URLs remain browser URLs.
- Registered the flaky marker on the policy p95 test and all three frontier portal tests.
- Marker metadata adds no skip, xfail or rerun. CI still executes these tests with their assertions intact.
- The 25 ms policy threshold is unchanged.
- Targeted validation passed 35 tests in 10.55 seconds, with one existing dependency deprecation warning.
- Final commit CI and readiness are recorded in the PR checks and PR description. Ready requires all six named CI jobs to pass.
- Vercel's Account is blocked. status is an owner-accepted account issue, not a Phase 0 code blocker. No Vercel setting or DNS changes were made.

## Phase 1 item #1
1. Diagnose policy p95 variability without changing the 25 ms requirement.
2. Diagnose the module-scoped TestClient/background-task portal lifecycle in test_frontier_pillars.
These remain running, marked flaky tests in CI. Phase 1 work is deferred until separately authorized.

## Historical evidence
Earlier sequential runs on 5219aa4b remain in docs/phase0-review-results.json. Their failures and warnings are retained as evidence, and the owner explicitly waived them as Phase 0 blockers.
Port decisions and branch inventory remain in docs/phase0-pr.md, docs/phase0-inventory.md and docs/branches.md.
Secrets remain excluded from source. No paid provider calls, merge, deployment or branch deletion was performed.
