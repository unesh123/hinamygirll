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
| Backend clean full run | In progress | hina0-clean-api.log | Acceptance pending |

## Secrets
Both temporary keys appeared in earlier user chat. Rotate them. Local source scans found no matching values in searched source and logs, but cannot certify every OS log or deleted file.
Other xKiro credentials exist in original .env.local, three env backups and a separate Claude worktree env. No secrets were copied into this checkout.

## Remaining
Full backend acceptance and remote CI are pending. The original divergent branch has extensive unfinished and generated content and is excluded from this PR.
No paid provider calls, deployments or DNS changes were performed.

## Next three steps
1. Finish full-suite baseline and resolve reproducible failures.
2. Publish the reviewed integration branch and open a draft PR with evidence.
3. Obtain CI results before any next-phase implementation.
