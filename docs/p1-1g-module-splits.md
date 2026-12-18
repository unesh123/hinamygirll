# Phase 1g: behavior-preserving module splits

Base: 5f781124e2bbb90625d64dddfaba0b697ca9c900. Branch: codex/p1-1g.
This PR stops at file decomposition. No memory quality, model selection, tool policy,
provider configuration, database schema, or frontend behavior is deliberately changed.

## What moved

- main.py retains application composition, middleware, lifecycle and compatibility imports.
  HTTP body models and helpers are separate; routers/application_* registers the original
  route groups in their original order. RouteContext holds each app's original closure
  bindings, including late-defined helpers; it is never shared between app instances.
- services.py retains imports, constants, initialization and the public ConversationService.
  conversation/ holds planning, live planning, streaming, speech, tool policy/intents,
  memory context, brain selection and ProviderRouter.
- memory/durable.py retains the public MemoryService and consent/CRUD/ownership behavior.
  ConversationArchive holds the existing turn/archive/context operations. No rows move.
- Settings property methods, native computer actions/diagnostics, three browser actions,
  dialogue formatting and ElevenLabs STT move into named modules. Config field/model
  validators remain in their original class and order.

Existing imports, class/function metadata, wildcard exports, route order and monkeypatch
targets remain available. ModuleNamespace resolves the original module's current bindings;
this is ordinary import wiring, not dynamic source evaluation. Mixins contain the physically
moved implementations. No exec/eval source loader, feature flags or new provider are added.
Whitespace left behind by extracted definitions is collapsed outside string literals only;
AST equality is checked. Existing browser source line endings are retained where possible. One pre-existing
space-only line inside a moved docstring is retained byte-for-byte; git diff --check
reports that line. Changing literal content to silence it would break the AST move proof.

## Top ten Python modules by logical line count

| Rank | Before | Lines | After | Lines |
| --- | --- | ---: | --- | ---: |
| 1 | services.py | 8105 | providers/elevenlabs.py | 1471 |
| 2 | main.py | 6297 | tools/browser_automation.py | 1449 |
| 3 | config.py | 2291 | tools/intent_gate.py | 1447 |
| 4 | tools/computer_operator.py | 2174 | dialogue_state.py | 1429 |
| 5 | tools/browser_automation.py | 1666 | tools/computer_operator.py | 1371 |
| 6 | dialogue_state.py | 1656 | realtime.py | 1294 |
| 7 | providers/elevenlabs.py | 1581 | conversation/live_planning.py | 1247 |
| 8 | memory/durable.py | 1561 | services.py | 1246 |
| 9 | tools/intent_gate.py | 1447 | config.py | 1232 |
| 10 | realtime.py | 1294 | conversation/planning.py | 1199 |

Eight modules exceeded 1,500 lines before; zero do after. main.py is 1,158 lines and
memory/durable.py is 620. Machine-readable inventories retain every module's count in
evidence/p1g-size-before.json and evidence/p1g-size-after.json.

## Structural and contract evidence

- scripts/audit_module_splits.py checks 459 moved definitions against AST digests captured
  from the merged baseline, ignoring only module/closure import qualification and relative
  import spelling. Conditions, call arguments, defaults, prompts and SQL remain in the digest.
  All 459 match. The baseline digests were independently checked against git show 5f781124.
- scripts/snapshot_module_contracts.py reproduces the before/after snapshots without starting
  background services. API source in baseline 5f781124 and the pre-merge 1f worktree used for
  extended export/validator capture is byte-identical (git diff -- apps/api/hinaa_api empty).
- Original API contract sections match exactly on the same host: 357 physical route entries,
  581 OpenAPI paths, 310 settings fields, model/field validator order, original defined
  callable signatures and wildcard export names. evidence/p1g-contracts.json records hashes.
  CI schema digests normalize only the host home path and WindowsPath/PosixPath spelling;
  unnormalized same-host hashes are retained too.
- The retained-code comparison also finds 76 unchanged functions and 140 unchanged
  methods. Only create_app changes structurally, to call the extracted registration
  functions. See evidence/p1g-retained-code.json.
- Five regression tests enforce the size bound, AST preservation, OpenAPI, settings/validator
  contracts and isolation of route contexts across two application instances.
- All 37 new API modules import in reverse order in a fresh interpreter with no cycle error.

## Verification

Targeted application suite: 257 passed, 1 upstream warning. Additional new split gates:
5 passed, 1 upstream warning. Final local full backend: **3,526 passed, 7 skipped, 0 failed**, 1,163.77 seconds.
All counts and seven existing warning sources are retained in evidence/p1g-verification.json.
Final remote CI results are recorded in the PR.
API F821 lint passes. Three existing source-location guards were updated to inspect
the real public ConversationService methods after extraction (both cancellation planners,
image-intent injection, streaming and the tool-execution registration); their assertions
remain intact. All 47 tests in
those three files pass. The first full run had 3 source-location failures, 3,523 passed
and 7 skipped; the corrected full run passed, and remote CI is the remaining release gate.

Web: 852 passed, 2 existing TODOs across 124 files. TypeScript + production build pass;
web lint exits 0 with existing warnings. First concurrent web test attempt hit Windows
EBUSY while pnpm refreshed dependencies; the serial retry passed. No lockfile edits.
Local Playwright against the isolated mock API: 9 passed, 90 existing skips.

Actual rendered checks use the split backend, native browser fetch and real SQLite:
1440x900 and 390x844 memory/chat screens have zero horizontal overflow and zero broken
images; memory list/edit/reload/delete/JSON export, typed backend-mock turn, receipt reload
and Undo persist correctly. Metrics, request and response diagnostics:
evidence/p1g-browser.json. Screens: evidence/p1g-desktop-chat.png,
evidence/p1g-mobile-memory.png. The initial CRUD capture had no page/console errors. The final source recheck retained
console resource errors from nine existing unconfigured speech stream requests returning
HTTP 503; all failures are explicitly retained. This is not a claim that live voice is configured or working.

Verification URLs were http://127.0.0.1:4179/ and /memory with the isolated API
at http://127.0.0.1:8017. Verification servers were stopped afterward; these are
recorded test URLs, not a published deployment.

## Unverified and next step

No paid/live model, embedding download or external provider was called. Existing English
regex extraction and hash embeddings remain unchanged; improving them belongs to 1h.
Live xKiro evaluation still awaits the owner's confirmation of a replacement key.
Vercel account settings are outside this PR. CI results and exact final commit belong in
the PR description; do not infer them from local tests.

Wait for the owner to merge this PR before starting codex/p1-1h. Its held-out multilingual,
paraphrase, contradiction and deletion eval v2 must be written before its implementation,
then run against v1 before adding real embeddings and asynchronous selected-model extraction.

Rollback: Git base 5f781124 is complete. Pre-change API snapshot:
hina-p1g-base-5f781124.zip, SHA256
80f90c8fcca367228da61edf999dea6198a8e3ebbe81af931d108c0e9effde6b.
The original dirty/conflicted checkout and all env files remain untouched.
