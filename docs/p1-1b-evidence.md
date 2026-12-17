# Phase 1b - explicit model selection

Base: main a007e31d. Branch: codex/p1-1b.

## Behavior

- xKiro rejects an unapproved ID with HTTP 422, code PROVIDER_MODEL_NOT_ALLOWED, and the configured allowed list in the message. Validation runs before stream headers or deterministic tool shortcuts.
- ProviderRouter no longer catches allowlist rejection by substituting the active model for xKiro or the seven gateway branches with the same bug.
- An explicit brainModel bypasses casual-chat routing. Image capability mismatch is a typed 422 and leaves the request unchanged.
- Explicit model errors propagate on REST/service and live paths, including when automatic fallback is enabled. An upstream failure after stream headers becomes the existing typed error event.
- Browser selection preserves a saved provider and model even if health is unavailable or the catalog omits that ID. The backend validates it. New installations have no hard-coded disallowed xKiro choice.
- Voice cannot reconnect to mock after a configuration failure on an explicit selection.
- Automatic routing retains fallback behavior and supplies the actual provider/model plus a reason. Chat displays the reason without requiring hover and labels the answered-model badge as fallback.

## Evidence

Backend regressions are in tests/test_explicit_model_selection.py. They cover REST/service, live service, HTTP pre-stream rejection, streaming provider failure, unchanged explicit IDs, automatic provenance, and the repeated gateway allowlist bug. Existing fast-path and vision tests also run.

Browser wire tests verify HTTP and stream errors preserve the choice and do not issue a recovery request. Typed selection errors retain their allowed-model list through the browser error formatter and controller instead of being cut off at 220 characters. Selection tests preserve unknown saved IDs across provider health states. WorkMessage tests check the visible fallback reason and normal explicit-model badge.

Local rendered checks use a clearly simulated automatic-fallback plan, not a live provider response. Desktop 1440x900 and mobile 390x844 show the fallback reason inline. Both report zero horizontal overflow and broken images. A second browser check sends an unknown saved ID to the real local API on both viewports: exactly one request per viewport, unchanged ID, HTTP 422, and the full allowed list visible in chat. The full application shell is rendered; avatar rendering is outside this step.

Exact test totals, the unsuppressed pytest warning inventory, final CI job links and measured timings are maintained in the PR description.

## Limits and next step

No paid model calls, provider speed benchmark, deployment, or account settings changes. A gateway may still reject an approved ID; Hina now exposes that failure rather than swapping models. No Phase 1c architecture decisions or code moves are included. Owner reviews and merges this PR before the next step.
