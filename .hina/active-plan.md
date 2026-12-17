# Hina active plan

## Phase 1 item #2 (step 1b)
Branch codex/p1-1b from main a007e31d. Reject disallowed models with typed 422 and the allowed list. Never silently replace the user's choice.
Explicit choices bypass casual rerouting and image substitution; provider failures remain visible errors. Automatic routing reports actual provider/model and fallback reason to the UI.

## Acceptance
Test unknown xKiro ID, allowed ID unchanged, explicit-provider failure without swap, image capability rejection, and automatic fallback provenance.
Run focused backend/web checks and full backend suite. List the six prior pytest warnings with sources in the PR description.
Push one draft PR, confirm all six CI jobs green, report SHA. Do not merge or start 1c.
Checkpoint 20261217-175522-9323dc captured 600 files; Git a007e31d is the full source rollback reference.

## Next
Owner reviews and merges 1b before another Phase 1 PR.
Step 1c traces a real chat and agent task and records keep/merge/retire decisions for owner review before 1d consolidation.
