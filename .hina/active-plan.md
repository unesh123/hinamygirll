# Hina active plan
## Phase 1g - pure module splits
Branch codex/p1-1g from main 5f781124. Do not merge or start 1h.
1. DONE: fresh isolated worktree; original dirty checkout untouched; source rollback ZIP + Git base.
2. DONE: inventory: 8 Python modules exceed 1500 lines; top 10 recorded in docs/evidence/p1g-size-before.json.
3. DONE: split composition/routes, conversation domains, durable memory and all 8 oversized modules; 459 moved definitions match baseline ASTs.
4. DONE: API/schema/validator/export contracts match; web 852 passed; build/lint pass; desktop/mobile CRUD/chat/Undo verified. Full backend: 3526 passed, 7 skipped, 0 failed. Remote CI remains a release gate.
5. DONE: top 10 before/after, zero over 1500, evidence/limits in docs/p1-1g-module-splits.md.
6. Push one draft PR; six CI green on its final SHA; report SHA; wait for owner merge.
## Held for 1h after merge
Write held-out multilingual/paraphrase eval v2 first; score v1; real multilingual embeddings, backfill and asynchronous selected-model JSON extraction. No memory quality changes in 1g.
Phase 1 item #2: Never silently replace the selected model.
Live xKiro rerun still awaits owner confirmation of a new key. No secrets overwritten.
