# Phase 1h memory quality
Base: 33ad6e2f5b93b265d8cadc281ee7cfd026601364.
Eval-first commit: 91f8ab2388a665e0c592ba42cf1e60d06ffe79e6.
Frozen fixture: 30 cases, 14 multilingual, 26 paraphrased, 5 contradiction, 5 deletion.
Unchanged v1 on v2: **8/30 end-to-end; 4/20 retrieval-only**.
No answer-aware extraction mock is used. The offline chat mock cannot perform semantic
extraction; these results assess API/SQL memory integration, not live reasoning.
Retrieval-only seeds an approved fact under a separate owner among 12 distractors.
All expected answers remain in eval fixtures only, outside the runtime.

Casual baseline: 100 samples + 10 warmups, real-loopback mock model;
median 37.477 ms, p95 46.269 ms; 29 SQL queries/turn median.
Final before/after controls will repeat together to account for host variation.

Live key confirmation received. Existing capped p1e eval: **0/1**, two requests,
both HTTP 401: Invalid or disabled ClientApiKey. No tools ran and no artifact was
created. Reported on PR42; this does not measure model reasoning quality.

Pre-implementation rollback ZIP: hina-p1h-before-impl.zip
SHA256 F24F57410298EC432503BB0C8C6ED8E343221B7CDD1178C498491CB50423B090.

Implementation and final verification remain in progress. Vercel migration is separate.
