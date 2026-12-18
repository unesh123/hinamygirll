# Phase 1f - one memory boundary

Base: main e5a8a935. Branch: codex/p1-1f. Do not merge or start 1g.

## Runtime decision

memory.MemorySystem (also exported as memory.MemoryService) is the public personal-memory facade.
main.py, ConversationService, cognitive WorkingContext and agent tool consolidation share it.
The old persistence/memory_service.py and persistence/advanced_memory.py are import adapters.
The active implementations moved under memory/ without changing existing memory IDs or ownership.
brain_ledger.py is unchanged and remains provider-health telemetry.

| Layer | Implementation / persistence |
|---|---|
| Working | Existing SessionMemory plus memory/working owner-bound cognitive views; conversation SQL archives remain authoritative across reloads. Project metadata is working context, not a fifth engine. |
| Episodic | Existing conversational episodes plus owner-scoped persistent layer records; no unfiltered transcript injection into durable fact recall. |
| Semantic | Existing explicit_memories, consent/privacy and supersession; confidence, fact keys and local embedding metadata added. Existing knowledge-catalog storage remains an internal semantic knowledge component. |
| Procedural | Verified, prioritized rules and tool constraints persist under the owner's layer records. Rules supply context, never bypass tool policy or approval. |

memory_v2 implementation is removed. Its useful working bounds, temporal record views,
project metadata and procedural rule contracts now use the same SQL-backed system.
The cognitive kernel binds a fresh owner view per turn, rather than switching a global user.

Legacy sleep-consolidation code remains as an offline data-compatibility utility under memory/.
Its registered agent handler uses authenticated AgentRuntime context and canonical SQL only:
it cannot choose another user, ingest model-supplied personal assertions, revive deleted facts,
or write a second live knowledge graph.

## Writes, privacy and Undo

Only bounded user assertions produce deterministic fact/preference candidates. Assistant
replies and tool observations are never promoted to user facts. Confidence is a heuristic
extraction score, not a calibrated probability or model-training claim.
The existing memory-enabled toggle and sensitive-content filter gate writes.

Candidates deduplicate by normalized hash. Supported profile/preference keys supersede older
facts transactionally. Deleted hashes/rows block automatic re-learning; a new explicit owner
request can restore a fact. Fresh memory.created receipts are durable and stream to chat.
The chat receipt verifies it still refers to a saved memory before showing Hina remembered X.
Connected mock-mode chat now uses the backend mock provider, so actual typed turns reach
memory and approval handling. Browser-only mock replies remain an offline development fallback;
forcing backend mock execution preserves the selected mock provider.
Undo removes the new fact and can restore the fact it superseded. Receipts are versioned;
a stale Undo cannot remove a fact edited since it was created.

Pending legacy records remain stored and visible; only approved records enter long-term recall.
All memory endpoints bind identity from authentication, ignoring client owner/tenant headers or
JSON fields. Canonical user IDs take precedence over legacy auth-subject aliases.
Unattributed legacy knowledge-catalog records remain stored; they are never assigned to an
arbitrary signed-in user. An explicit owner mapping is needed before importing such records.

## Reads and configuration

Hybrid retrieval combines 128-dimensional deterministic local text-feature embeddings,
keyword overlap and recency, weighted by confidence. This is not a pretrained neural encoder.
Candidate retrieval is bounded; selected context fits a conservative UTF-8-byte token upper
bound. No embedding download or paid embedding API is required. Casual turns skip long-term
retrieval and candidate extraction.

- HINAA_MEMORY_TOKEN_BUDGET=1024 controls memory context allocation.
- HINAA_WEB_SEARCH_PROVIDER=auto|free|bright_data|exa|youcom is the single search selector.
  auto chooses a configured provider; free restricts web_search to public HTML search and
  cannot call a paid provider. Paid providers remain behind approval. Policy classification
  and actual handler dispatch use the same Settings snapshot. Automatic pre-search/recovery
  cannot bypass approval: ordinary paid-search chat enters the durable agent loop;
  paid search from concise voice or a disabled agent runtime returns typed APPROVAL_REQUIRED.
  Existing 1e trusted cost-bound configuration is required for any paid execution.
- HINAA_PERSISTENCE_ENABLED=true is required for the saved-memory UI/API and durable recall.
  The example env now enables it, matching the code default. Persistence-disabled compatibility
  mode retains session-only behavior and does not expose the saved-memory endpoints.
- Existing approval-signing-key configuration from 1e still applies.

## Data upgrade

Alembic head: 0003_unified_memory. Startup also performs the idempotent additive upgrade.
explicit_memories retains its rows and adds confidence (default 1), nullable fact_key and
embedding_json. memory_layers stores owner-scoped layer records, receipts and tombstones.
Migration tests reconstruct an old schema, insert a legacy row, upgrade twice, and verify its
ID, owner, content and approval state are unchanged. Postgres is a required CI gate.

## Evidence

- p1f-memory-evals.json: actual API/SQL/prompt integration with a scripted mock provider:
  cross-session recall 10/10; newer-fact supersession 5/5; deleted-source reprocessing 5/5.
  These validate integration, not general model intelligence or arbitrary-language extraction.
- p1f-ttft-before.json / after.json retain the initial sequential measurements.
- p1f-ttft-paired-before.json / paired-after.json compare the original runtime and new runtime
  on the same machine after a contemporaneous control showed host timing had changed.
  Each run has 60 samples, 10 warmups and 70 verified mock-model calls; no greeting shortcut.
  Paired p95: before 39.148 ms, after 39.146 ms. SQL queries per turn: 31 -> 29.
  Paired median: 37.502 -> 37.548 ms. There is no measurable p95 regression in this paired run;
  the small median difference is within sample variation. Raw samples and source digests are retained.
- Browser verification uses a real local mock-provider API, real SQL and native browser fetch:
  desktop 1440x900 and mobile 390x844; list/edit/reload/delete/search/JSON export and chat Undo.
  Final metrics: p1f-memory-browser-final.json. Both viewports have zero horizontal overflow,
  zero broken images, zero console/page errors; edit/reload/delete/export and chat Undo pass.
  A stale Undo returns 409 and preserves the manually edited value. Screens are committed.
- Final source, reversed-order 300-sample control: median 25.296 -> 25.234 ms;
  p95 26.516 -> 26.776 ms (+0.260 ms). SQL 31 -> 29; 310 actual mock-model calls per run.
  The earlier final 60-sample pair is retained too: p95 26.000 -> 26.874 ms.
  These small absolute tail differences and the earlier paired run show host variance;
  they do not establish a literal zero-regression guarantee or live-provider latency.
- Local final full backend: 3512 passed, 7 skipped, 0 failed. Targeted backend: 69 passed.
  Full frontend after connected-chat follow-up: 852 passed, 2 existing TODOs.
  Typecheck/production build/lint and API F821 lint pass. SQLite and Postgres CI
  remain release gates; their final results are recorded in the PR description.
  Final approval/UI-routing targeted checks: 72 passed. Its full-suite counts and
  CI evidence are recorded in the PR description.
  Local warnings: google-genai types.py:42 (1), test_lyric_video.py:250/262 Pillow (2),
  Alembic config.py:598 path_separator (3), and one Windows closed-subprocess-pipe
  deallocator warning reported during test_tool_dispatch.py. None were suppressed.

- Latest approval/UI-routing source: 300-sample mock control (310 model calls each):
  median 25.382 -> 25.497 ms; p95 26.595 -> 26.637 ms (+0.042 ms); SQL 31 -> 29.
  See p1f-ttft-approval-before-300.json / approval-after-300.json.
- Actual typed chat (not API-seeded history) now reaches the backend mock on desktop/mobile.
  Durable receipt, reload and Undo pass; see p1f-typed-memory-browser.json.
- Paid-search UI approval reaches completion on desktop/mobile with a deliberately offline
  paid-tool fixture; no real paid API is called. See p1f-paid-search-browser.json.
  Its trusted $0.01 bound is a test fixture, not a provider-price recommendation.
- These typed-chat tests also surface the existing unconfigured cloud speech stream:
  HTTP 503 at /api/v1/speech/synthesis/stream, reported as browser console resource errors.
  This is retained in the browser evidence; zero-console-error claims above apply to the
  memory CRUD/history checks, not the unconfigured automatic cloud voice path.

## Remaining limits

Extraction and contradiction keys are deterministic and cover the tested assertions. General
paraphrase recall and multilingual contradiction accuracy require broader model-backed evaluation.
Existing conversation history is separate from saved facts and remains until its conversation
is deleted. Live xKiro evaluation is pending the owner's confirmation of a new key in
apps/api/.env.local. It does not block 1f and no new live call is made without that confirmation.

Rollback checkpoint: 20261218-004743-1be123 (600-file cap, truncated). Git base e5a8a935 is the
complete source rollback. Original checkout and env files are preserved.
