# Hina active plan

## Phase 1 step 1a
Branch codex/p1-1a, based on main ea7b1a8d. Implementation is complete; validate acceptance and await owner review.
No merge, deployment or 1b–1g implementation in this task. Never more than one open Phase 1 PR.

## Acceptance
Keep the 25 ms policy benchmark. Flaky decorators are removed.
Two consecutive full backend runs must have zero failures. Final run counts and CI links are maintained in the PR description.
Connection reuse must preserve immediate revocation checks, audit writes, rollback and cross-thread safety.
Client lifetime must match per-test resource cleanup.
Evidence and reproducible profiling are in docs/p1-1a-evidence.md and apps/api/scripts/profile_policy.py.
Checkpoint 20261217-161627-ffd727 reached 600 files; Git ea7b1a8d is the complete source rollback reference.

## Phase 1 item #2 (step 1b, deferred)
Reject disallowed explicit models with typed 4xx. Never silently replace the user's choice.

## Next
Wait for owner review/merge of 1a before opening another Phase 1 PR.
Step 1c must trace a real chat and agent task and obtain owner-reviewed keep/merge/retire decisions before consolidation in 1d.
