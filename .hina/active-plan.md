# Phase 1h - memory quality
Branch codex/p1-1h from main 33ad6e2f. Do not merge.
1. DONE: frozen 30-case eval v2 committed before implementation (91f8ab23); v1 8/30 E2E, 4/20 retrieval.
2. DONE: pinned multilingual E5-small ONNX CPU; hosted opt-in; warned, versioned hash fallback; resumable backfill.
3. DONE: strict selected-model USER-only extraction after reply; durable owner jobs, consent/opt-out/cancellation, receipts and Undo.
4. DONE: main.py compat imports 38 -> 1; compat retained; legacy patch paths documented.
5. Verification receipt: [draft PR45](https://github.com/unesh123/hinamygirll/pull/45) tracks full backend and exact-head CI. Web 855 passed, build passed, desktop/mobile verified. Paired casual TTFT 24.897 -> 25.438 ms p50, 33.864 -> 26.713 ms p95, same 29 SQL/turn.
6. SHIPPED: one draft PR45. Gate before final handoff: all six CI jobs green on exact final SHA; report evidence in PR. Stop for owner review; never merge.
Quality limit: new frozen eval remains 8/30 E2E (mock lacks semantic extraction); retrieval 4/20 -> 19/20.
Live xKiro: owner clarified replacement NOT saved; existing keys returned two HTTP 401 Invalid or disabled ClientApiKey. No retries until replacement confirmed. Clarified on PR42.
Vercel account blocked and unconfigured cloud voice 503 remain separate.
Phase 1 item #2: Never silently replace the selected model.
