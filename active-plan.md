# Phase 0 review corrections — December 17

## Changes
Branch codex/hina-phase0. Source acceptance commit 5219aa4b21654d9a4031c9540aff4579caca5637.
Checkpoint 20261217-084036-5a8ee8 reached its 600-file cap. Git reference 8ac75703 retains the complete earlier source.
- Root discovery verifies that a candidate contains this API package. The regression keeps a stray apps/apps/api directory in place and proves correct skill discovery.
- Screenshot test writes a generated image under _TEST_STATE and asserts the output directory.
- Launch stoplist covers it, this, that, up, file, link, tab and folder. Dotted and slashed targets route to the browser. Sentence punctuation preserves the Netflix alias.
- Owner selected A. The existing config value includes exact MiniMax Highspeed and DeepSeek V3.2 IDs without a wildcard.
- Pytest default exclusions retained with tests/manual.
- UTF-8 editor config, explicit script I/O and CI Python UTF-8 mode. PR text corrected.
- Vercel diagnosis and proposed actions recorded in docs/phase0-vercel.md. Settings unchanged.
- No Phase 1 work, deployment, merge, branch deletion or paid provider calls.

## Evidence
| Check | Result | Evidence | Limitation |
| --- | --- | --- | --- |
| Targeted regression run | 107 passed | test_feedback_routing, test_conversation_brain, test_runtime_skills, allowlist, intent and instant-action tests | Offline fixtures |
| Sequential clean run 1 | 3347 passed, 0 failed, 10 skipped, 6 warnings | run 1, 858.52 seconds | Source 5219aa4b |
| Sequential clean run 2 | 3343 passed, 4 failed, 10 skipped, 1 error, 6 warnings | run 2, 909.05 seconds | Source 5219aa4b |
| Machine-readable results | Saved | docs/phase0-review-results.json | JUnit teardown errors are separate from failed tests |
| Desktop and mobile | Passed | 1440x900 and 390x844, zero console errors, broken images and horizontal overflow | Layout and model menu; no live paid-provider benchmark |
| Earlier web suite | 826 passed, 2 todo | 119 files | No frontend source changes in review fixes |
| Baseline CI | All six named jobs passed | docs/phase0-review-ci.md, commit 8ac75703 | Latest correction commit must run CI |
| Vercel | Three failures | Exact diagnostic: Account is blocked. | Account restriction; settings unchanged |

Raw JUnit and logs are preserved locally under .runtime/phase0-review.
Ten skips cover hosted-media credentials (1), frontend build/dependencies (3), optional asyncpg (1) and local Postgres configuration (5). Remote Postgres CI passed on the baseline commit.

## Failed or unverified
- Policy p95 was 39.89 ms against the unchanged 25 ms threshold on run 2.
- test_frontier_pillars endpoint checks reported RuntimeError: This portal is not running. Three failures and one teardown error.
- Run 1 passed these checks. Stability remains unresolved; no test was weakened and failures were not retried away.
- Per the two-attempt limit, stop full-suite retries here. The two-green-run acceptance gate is unmet.
- Latest CI results remain pending after publication. Keep PR #37 in draft.
- Previously exposed chat credentials still require owner rotation. No credentials copied to source.

## Next three steps
1. Profile policy evaluation and its database I/O without changing the 25 ms requirement.
2. Diagnose the module-scoped TestClient lifecycle and background tasks behind the portal failures, then obtain two full green runs.
3. Recheck CI and have the owner resolve the Vercel account restriction or authorize removal of unused integrations before readiness.

Historical port scope remains in docs/phase0-pr.md and docs/phase0-inventory.md. Baseline dependency pins remain pydantic 2.13.4 and huggingface_hub 0.34.0.
