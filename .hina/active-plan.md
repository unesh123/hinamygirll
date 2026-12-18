# Phase 1h - memory quality
Base 33ad6e2f; branch codex/p1-1h. Never merge.
1. DONE: 30-case held-out v2 committed first (91f8ab23). v1: 8/30 E2E, 4/20 retrieval.
2. DONE: pinned local multilingual E5-small; hosted opt-in; warned/versioned hash fallback; safe backfill.
3. DONE: selected-model USER-only JSON extraction after reply/voice completion; owner-scoped durable jobs, consent/opt-out, receipts and Undo.
4. DONE: main.py compat imports 38 -> 1; layer retained; patch paths documented.
5. Verification: web 855 pass; build/mobile/desktop checked. Paired casual p50 24.897 -> 25.438 ms, p95 33.864 -> 26.713 ms; 29 SQL/turn unchanged.
6. Draft PR45 tracks exact-head full backend + six CI checks: https://github.com/unesh123/hinamygirll/pull/45
Gate: six CI green before final handoff, report SHA and stop for owner review.
Quality limit: E2E remains 8/30 with mock extraction; retrieval 19/20 is not live reasoning.
Live xKiro: no replacement saved (owner clarified); old keys returned two 401 Invalid or disabled ClientApiKey. No retries until replaced; PR42 corrected.
Vercel blocked/cloud voice 503 are separate.
Phase 1 item #2: Never silently replace the selected model.
