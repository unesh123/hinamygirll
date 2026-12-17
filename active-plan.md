# PR 37 review corrections

Checkpoint 20261217-084036-5a8ee8 reached 600 files. Git HEAD 8ac75703 is the complete source rollback reference.

- Owner chose option A. Exact MiniMax and DeepSeek IDs are added to the existing configuration value, retaining rejection of other IDs.
- Root discovery verifies package location and ignores a stray apps/apps/api directory. Regression leaves that directory in place.
- Screenshot test writes into _TEST_STATE, with a generated image and explicit output-path assertion.
- Ambiguous launch stoplist and browser routing for dotted/slashed targets. Requested six examples covered.
- Pytest discovery defaults preserved alongside tests/manual.
- Explicit UTF-8 script I/O, editor configuration and CI Python UTF-8 environment.
- Vercel account restriction recorded in docs/phase0-vercel.md. No external settings changed.
- Targeted regression run passed 111 tests. Two clean full backend runs and latest CI acceptance pending.
- Remain on Phase 0 and keep PR draft until acceptance gates pass.

# Phase 0 integration baseline

## Changes
Branch codex/hina-phase0 is based on origin/main 26f48658. Snapshot 20261217-075050-3f68ba reached its 600-file cap. Original checkout retained untouched.
See docs/phase0-pr.md for the feature port table and docs/phase0-inventory.md for path overlaps.
Fast Chat prefers MiniMax in one configuration. Upstream Qwen allowlist remains an explicit configuration conflict.
Twelve loose provider scripts moved into tests/manual and excluded from default collection.
Root status reports moved to docs/archive. Remote branch review in docs/branches.md. No branch deletion or merge.

## Evidence
| Check | Result | Evidence | Limitation |
| --- | --- | --- | --- |
| Dependency pins | Pass | uv pip check, isolated Python 3.14 venv | pydantic 2.13.4, huggingface_hub 0.34.0 |
| Credential scan | Pass | Gitleaks 8.30.1, 211 MB tracked export | Original checkout env backups have other credentials |
| Backend first full run | 3316 passed, 17 failed, 7 skipped | hina0-api.log | Not acceptance |
| Backend targeted routing and identity | 88 passed | hina0instant test invocation | Prior to last browser harness correction |
| Backend provider verdicts | 24 passed | test_brain_ledger_badge.py | Offline fixtures |
| Web | 826 passed, 2 todo | hina0-final-web.log, 119 files | Existing todo tests remain |
| TypeScript and build | Pass | hina0-final-ts.log and hina0-final-build.log | Large bundle warnings |
| Browser | 9 passed, 90 skipped | hina0-e2e.log | Upstream suite quarantines legacy flows |
| Viewports | Pass | 390x844 and 1440x900 live browser checks | Initial chat and picker, zero console errors or overflow |
| Mobile avatar | Pass | One visible canvas, zero console errors | No real-device voice test |
| Backend clean full run | 3332 passed, 1 failed, 7 skipped | hina0-clean-api.log | Skill lookup saw old screenshot output directory |

## Secrets
Both temporary keys appeared in earlier user chat. Rotate them. Local source scans found no matching values in searched source and logs, but cannot certify every OS log or deleted file.
Other xKiro credentials exist in original .env.local, three env backups and a separate Claude worktree env. No secrets were copied into this checkout.

## Published review
Draft PR https://github.com/unesh123/hinamygirll/pull/37 is open on codex/hina-phase0. Git credentials support pushing although gh CLI has no login.
Security and web-tests CI passed on d0225979. Postgres CI is pending.
Fresh remote inventory lists 56 branches, including this integration branch.

## Blockers
WSL Kali command test timed out twice in earlier checks, then passed in the final full run. No assertion was relaxed or test skipped. Kali is installed but the bounded execution path remains unverified. Alternatives are inspect WSL execution startup and cancellation separately, or reproduce in a provisioned environment.
The clean full suite encountered a skill discovery failure while an old screenshot test output folder existed. That output was preserved outside source. The targeted skill/browser checks then passed 27 tests with only the WSL timeout remaining.

## Remaining
Final local full run completed in 941.76 seconds with 3332 passed, one skill-discovery failure and seven skipped. This is not a green local acceptance baseline. The skill failure was reproduced and traced to a generated apps/apps/api directory. The directory was preserved in .runtime and all six skill tests passed in the later targeted run. Remote Postgres CI remains pending. The original divergent branch has extensive unfinished and generated content and is excluded from this PR.
No paid provider calls, deployments or DNS changes were performed.

## Next three steps
1. Finish full-suite baseline and resolve reproducible failures.
2. Keep draft PR #37 updated with the final acceptance evidence.
3. Review remaining provider configuration differences before any next-phase implementation.
