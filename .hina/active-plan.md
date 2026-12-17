# Hina active plan
## Phase 1e - autonomous chat tools
Branch codex/p1-1e from main 72a98354. Do not merge or start 1f.
1. DONE: inspect paths; original checkout preserved. Checkpoint 20261217-225026-ebae7d (600-file cap); Git base is full rollback.
2. Signing key from environment; DB fallback only in dev with warning. Skip/log orphan legacy events.
3. Centralize EVERY agent tool effect in AgentRuntime -> runs/effects, keyed by run ID + step ID.
4. Durable chat continuation: model -> intent/policy -> tier/approval -> execution -> untrusted result -> model.
5. Enforce step/wall/cost budgets; stream actual RunEvents; cancel during/between calls; restore pending runs.
6. Real Supervisor tool dispatch when registered; simulated receipts for remaining actions.
7. Inline chat results/approval/resume/stop UI and desktop/mobile verification.
8. Ten offline task evals, two-step process-kill test in CI, one capped live Fast Chat eval (max 5 tasks).
9. IN PROGRESS: full checks, draft PR, six CI jobs green, SHA. Phase 1 item #2: Never silently replace the user's model.
## Limits
No generic exactly-once promise for unknown external outcomes. No simulated QA pass claims.
Keep memory consolidation for 1f. Record real measured results and unverified capabilities.
