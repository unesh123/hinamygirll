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

The owner initially confirmed a replacement key, then clarified it was NOT saved.
The existing keys were tested by the capped p1e eval: **0/1**, two requests,
both HTTP 401: Invalid or disabled ClientApiKey. No tools ran and no artifact was
created. Reported on PR42; this does not measure model reasoning quality.

Pre-implementation rollback ZIP: hina-p1h-before-impl.zip
SHA256 F24F57410298EC432503BB0C8C6ED8E343221B7CDD1178C498491CB50423B090.

Implementation is present; full-suite/CI results are tracked in [draft PR45](https://github.com/unesh123/hinamygirll/pull/45). Vercel migration is separate.

Initial real local encoder result on unchanged v2: retrieval-only **19/20** (v1 4/20);
end-to-end **8/30** (unchanged, selected offline mock cannot do LLM extraction).
This is not a live reasoning or multilingual extraction success claim.


## Implementation and setup

memory/ remains the public boundary. Versioned embedding envelopes identify the actual
model and dimension; old 128-float rows remain readable. The local default uses
checksum-pinned quantized [multilingual E5-small](https://huggingface.co/Xenova/multilingual-e5-small)
on ONNX Runtime CPU: 384 dimensions, attention-mask mean pooling, L2 normalization,
and the required [query/passage prefixes](https://huggingface.co/intfloat/multilingual-e5-small).
No downloads or remote code execution occur on chat requests.

Hosted OpenAI-compatible embeddings are opt-in, HTTPS-only, and model-pinned.
Unavailable assets/providers log MEMORY_EMBEDDING_FALLBACK and use an explicitly
identified hash vector space. Incompatible spaces are never compared. No hosted
embedding request was made during verification.

Startup and CLI backfill re-index approved, active rows in bounded batches, with
compare-and-swap writes. Owner, fact ID, content, consent and update timestamps stay
intact; deleted/edited/disabled rows are rechecked. A temporary failure never replaces
a good neural vector with a hash. No destructive schema migration is needed.

From apps/api, after installing API dependencies:

~~~powershell
.venv/Scripts/python.exe scripts/prepare_memory_embeddings.py --download
.venv/Scripts/python.exe scripts/prepare_memory_embeddings.py --backfill --env-file .env.local
~~~

The explicit download installs approximately 118 MB of pinned model/tokenizer assets
under .cache/hinaa/embeddings with SHA256 verification. Backfill uses the selected
database configuration; it never rewrites env files. Containers must prepare/mount
assets or will explicitly fall back with a warning. Assets are not committed.
Local embeddings need no key. Hosted mode uses the separate
HINAA_MEMORY_EMBEDDING_API_KEY, BASE_URL and MODEL settings.

Non-trivial turns prepare owner-scoped durable jobs; extraction starts after the final
HTTP response body. The selected model receives only the current USER message, never
history, assistant/tool output, retrieved facts or attachments. OpenAI-compatible
extraction is capped at 1,024 tokens and 10 seconds. An extra request can consume
tokens after a substantive reply; set HINAA_MEMORY_LLM_EXTRACTION_ENABLED=false to disable.
Casual turns skip extraction and encoding.

Strict JSON requires exactly key/value/category/confidence/evidence, rejects unknown
fields, duplicate keys, non-finite numbers and ungrounded quotes, and saves only
confidence >= 0.85. Evidence and value must literally occur in the user message.
Regex is the fallback; an authoritative empty model result does not first save regex
guesses. A failed chat provider does not trigger another paid extraction call.

Jobs recover with a bounded claim lease. Facts dedupe transactionally; late old jobs
cannot overwrite newer assertions. Consent/deletion are rechecked during writes.
Completion cannot recreate a cancelled job. Exactly-once upstream billing is NOT
claimed if a process dies after a model accepted its request.

The owner-protected status endpoint returns status/actual receipts, never raw input.
Completed/cancelled jobs drop raw messages. Chat polls actual work and verified Undo;
the existing Memory CRUD/export UI remains. Opt-out also blocks legacy continuity
promotion.

## Measurements

| Check | Merged v1 | Phase 1h |
| --- | ---: | ---: |
| Frozen v2 end-to-end API/memory integration | 8/30 | 8/30 |
| Recall subset, offline mock extraction | 2/20 | 2/20 |
| Contradiction subset, offline mock extraction | 1/5 | 1/5 |
| Deletion subset | 5/5 | 5/5 |
| Retrieval-only, approved fact + 12 distractors | 4/20 | 19/20 |
| Paired casual TTFT p50 | 24.897 ms | 25.438 ms |
| Paired casual TTFT p95 | 33.864 ms | 26.713 ms |
| Median SQL queries per casual turn | 29 | 29 |
| Mock calls per control | 110 | 110 |

Each latency control: 100 samples + 10 warmups, actual loopback HTTP, mock provider,
no local greeting shortcuts. Median +0.541 ms (2.2%); p95 improved. This is host-level
measurement, not a universal latency guarantee. Tests ensure no casual encoder/extractor calls.

The frozen eval is unchanged from the eval-first commit. No runtime patterns or
retrieval weights were tuned to its answers. Retrieval-only seeds approved gold facts
under a separate owner from end-to-end tests. **19/20 measures retrieval, not semantic
extraction or reasoning.** The mock lacks semantic extraction. Controlled provider
responses test the extraction protocol separately; live quality remains unverified.

The capped p1e attempt used original keys (owner later clarified no replacement was
saved): 0/1 tasks, 2/5 HTTP requests, both 401 Invalid or disabled ClientApiKey.
No tool steps or artifact. Clarified on
[PR42](https://github.com/unesh123/hinamygirll/pull/42#issuecomment-7835435042).

## Compatibility

main.py's repeated preserve_methods imports: 38 -> 1. Compat remains; physical modules
still resolve legacy live bindings. p1h-compat-patch-paths.json records test targets:

- main.probe_gateway_models and main.run_news_scheduler
- services.probe_gateway_models, services.build_turn_prompt, services._SILENCE_ACK_SECONDS
- config.get_settings
- tools.computer_operator.execute_computer_operator
- providers.elevenlabs.WS_CLOSE_GRACE_SECONDS and WS_KEEPALIVE_SECONDS

The immutable 1g manifest stays intact. Seven changed definitions have exact new digests
and rationale in p1h-intentional-ast-changes.json; the other 452 retain original digests.
The reviewed feature schema records 359 routes / 582 OpenAPI paths / 316 settings
(previously 357/581/310). Validator order is unchanged.

## Verification in progress

Focused checks cover protocol, ownership, opt-out, cancellation, lease recovery,
response-body order and late extraction ordering. Web: 855 passed + 2 existing TODOs;
production TypeScript/Vite build and Ruff F821 passed. Requirements-file pip-audit:
no known vulnerabilities. Local --local audit flags inherited bootstrap pip 26.0.1,
which is not an application requirement; CI audits its freshly installed environment.

Desktop 1440x900 and mobile 390x844: no horizontal overflow, no broken images, no JS
page exceptions. Actual mock API/SQLite verified chat receipt, reload, mobile Undo,
edit, exported contents, delete and reload. Four existing cloud speech requests
returned 503 because voice is unconfigured. See p1h-browser.json.
Existing large-bundle and lint warnings remain. Full backend and all six remote CI
results are recorded on PR45 against its exact head SHA; a queued/running check is not a pass.

CLI backfill was also exercised against an isolated legacy 128-float SQLite row with the actual local encoder: one row indexed to 384 dimensions; content, owner and update timestamp preserved. See p1h-cli-backfill.json.

Voice regression coverage: WebSocket turns enqueue extraction only after turn.complete, independently of the next voice turn. A mock voice protocol test verifies completion order and actual saved receipts; no configured cloud-voice claim is made.

Credential filtering rejects sensitive named properties even when their evidence is literal, including tested Nepali/Hindi credential phrases. The post-reply state transaction stays short and synchronous at the existing memory boundary; heavy neural indexing is separate, avoiding cross-thread rollback on SQLite in-memory connections.

Empty, disabled and unknown memory owners now skip embedding queries entirely. Empty retrieval also avoids a redundant validation scan; populated results still recheck for concurrent edits/deletion. The focused memory/privacy/schema/latency gate passes 67 tests. The first local full run was made before these fixes; its failures and reruns are disclosed in PR45, while exact-head full-suite CI is the final gate.
