# Phase 1h - memory quality
Branch codex/p1-1h from main 33ad6e2f. Do not merge.
1. IN PROGRESS: freeze and commit 30-case multilingual/paraphrase eval v2 before implementation; report v1 score.
2. Real multilingual local embeddings, optional hosted interface, explicit hash fallback warning and versioned backfill.
3. Strict selected-model extraction from USER evidence only; consent/deletion/owner isolation; run after reply.
4. Dedupe main.py compat imports; keep compat and document dependent legacy patch paths.
5. Evals before/after, casual mock TTFT control, privacy/background/extraction tests; full checks and desktop/mobile.
6. Push one draft PR; all six CI green on final SHA; report scores and unverified live paths.
Phase 1 item #2: Never silently replace the selected model.
Live xKiro remains pending owner confirmation of a replacement key. Vercel account work is separate.
