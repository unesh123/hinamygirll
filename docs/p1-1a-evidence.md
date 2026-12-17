# Phase 1a evidence

## Changes
Base main ea7b1a8d, branch codex/p1-1a.
SecurityStore now owns one SQLite connection, serialized by its existing lock.
Connection setup and WAL/foreign-key/synchronous PRAGMAs run once per store.
All revocation reads and audit writes still occur. Transactions and commits are unchanged.
Explicit close releases the handle; finalization covers existing callers. The Postgres adapter path is unchanged.
Frontier tests now use conftest's function-scoped client and explicit test settings instead of a module-scoped client created with ambient settings.
Removed the four flaky decorators and the unused marker registration. The 25 ms threshold is unchanged.

## Evidence
| Check | Result | Evidence | Limitation |
| --- | --- | --- | --- |
| SQLite/PDP profile | Before p95 11.7526 ms, after 0.3560 ms | docs/evidence/p1-1a-profile.json | 100 calls per revision, one trial each, Windows |
| Connection opens inside measured loop | 400 before, 0 after | Same instrumented harness | Initialization excluded; candidate opens one connection before sampling |
| SQL statements | 1600 before, 400 after | Same harness | Removed setup PRAGMAs, not policy reads |
| Audit writes | 100 commits and 100 verified chain records in both | Profile checks hash chain after sampling | No remote provider calls |
| Focused suite | 89 passed, 1 existing skip | Security S15, store lifecycle, frontier and plan tests | Before full acceptance |
| Old frontier scope | Deterministic expected failure on ea7b1a8d | New regression copied onto baseline | VMC transport reset before test with old module fixture |
| New frontier scope | Three fresh lifecycle cycles passed | test_frontier_client_resources_are_owned_per_test | Historical portal cancellation stack not recovered |
| Full acceptance | Recorded in PR description | Two consecutive full backend invocations required | Both must report zero failures |
| Postgres | Recorded in PR checks | Existing full Postgres CI job | Not run locally |

## Mechanism
The old measured loop opened four connections per decision. Setup dominated the profile.
Every store operation already holds the same reentrant lock through its transaction, allowing connection reuse without caching authorization decisions.
Tests cover one open handle, unchanged SQLite settings, rollback recovery, committed state after reopen, close behavior and cross-thread serialization.

The old module fixture starts its app before function-scoped autouse fixtures run.
Those fixtures reset VMC, the brain ledger and (on CI) database state between tests.
The module app and portal therefore span resource lifetimes they do not own.
The baseline regression fails at vmc_bridge.listening == False while the app is active.
The replacement uses the existing per-test client/settings. Regression tests retain prior clients and assert their portals closed, a new app was created, and the current transport is alive.
This proves the scope mismatch and cleanup ordering, without claiming deterministic replay of every historical AnyIO error.

## Reproduction
Use the pinned API Python environment.
Run apps/api/scripts/profile_policy.py with --api-root pointing to ea7b1a8d/apps/api for the baseline and this checkout's apps/api for the candidate.
The helper accepts --samples and --output, records source fingerprints/platform versions, and verifies sampled audit records.
Run pytest from apps/api with --basetemp outside the source tree. Full-run commands and final counts are in the PR.
No step 1b, 1c trace, code moves, merge or deployment is included.

## Next
Obtain two consecutive full green backend runs and green CI, then await owner review/merge before 1b.
