# Hina active plan

## Current task — Phase 0, PR #37
Fix cubic's listed regressions only, push, confirm all six GitHub CI jobs green and report the SHA. Do not merge or implement Phase 1.
The owner waived the two-local-green gate. Vercel's status is "Account is blocked." The owner accepted that account issue separately; no settings changes are authorized here.

## Phase 1 item #1
Investigate policy p95 variability and the frontier TestClient portal lifecycle. Keep the flaky tests running in CI. The 25 ms threshold remains unchanged.

## Phase 1 item #2
Reject an explicit xKiro model outside the allowlist with a typed 4xx response. Never silently replace it with active_xkiro_model. This fallback predates this PR and is deferred by owner instruction.

## Phase 0 corrections
- Whole chat row and icon select; Enter/Space select from row focus; edit/delete stay independent.
- Failed rename preserves typed input; failed load suppresses the empty-state claim.
- Known web TLDs or HTTP(S) schemes route to the browser. PDF/JSON names do not. Desktop extensions and multiword app names remain desktop requests.
- Empty identity-path override means unset.
- This is the only maintained plan. The root file points here.
- Fast Chat negative cases, env comments and branch alias/count cleanup are included.

## Phase 1 follow-ups
- Verify the xKiro token format and improve its secret regex.
- Reproduce the inventory merge-base counts or preserve the original source snapshot.
- Add owner, expiry, command, environment and timestamp metadata to flaky records without inventing historical values.

## Verification and history
Checkpoint 20261217-131100-11a355 reached its 600-file cap; 090e8317 is the complete source rollback reference.
Local verification passed 142 backend tests and 13 frontend tests. TypeScript and production build passed (existing large-chunk warnings remain). Browser checks at 390x844 and 1440x900 verified icon/keyboard selection and typed-title retention after an injected HTTP 503, with zero overflow or broken images.
An isolated pytest 9.2.0 proof collected the normal test and excluded a manual module that would raise if imported. The exclusion setting is unchanged. Latest CI links are recorded in PR #37.
Historical results remain in docs/phase0-review-results.json. Port scope and branch review remain in docs/phase0-pr.md and docs/branches.md.
No paid provider calls, merge, deployment, DNS change or branch deletion.
