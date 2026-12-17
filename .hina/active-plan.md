# Hina active plan

Phase 0 implementation is complete. Await CI and owner review of PR #37. Do not repeat completed fixes, merge, deploy or implement Phase 1 without a new owner request.

## Phase 1 item #1
Investigate policy p95 variability and the frontier TestClient portal lifecycle. Keep the flaky tests running in CI and preserve the 25 ms threshold.

## Phase 1 item #2
Reject an explicit xKiro model outside the allowlist with a typed 4xx response. Never silently replace it with active_xkiro_model. This pre-existing fallback is deferred by owner instruction.

## Phase 1 follow-ups
- Verify xKiro token formats and strengthen secret scanning beyond the current exact-length regex.
- Reproduce inventory counts from a published baseline or preserve the original source snapshot.
- Add owner, expiry, command, environment and timestamp metadata to flaky records without inventing historical values.

## References
PR #37 contains the current SHA, CI links and review replies. Historical test results are in docs/phase0-review-results.json. Port scope and branch review are in docs/phase0-pr.md and docs/branches.md.
This is the single maintained plan; root active-plan.md is a pointer.
