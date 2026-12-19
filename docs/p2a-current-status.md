# Hina: verified starting status for Phase 2a
Base: main 6720bfe870d0d46da447549883b2758abeefd74c.
Preview: http://127.0.0.1:4199 (private loopback; API 8199).
Original dirty checkout and its env file are untouched.

Merged since Phase 1:
- PR45: multilingual embeddings, strict after-reply memory extraction and privacy.
- PR46: scheduled jobs connected to the actual agent loop.
- PR47: chat schedule creation/management.
- PR48: actual HTML/canvas/CSS motion rendering to MP4.
- PR49: ElevenLabs music composition integration; paid, requires approval.
PR50 voiceover/captions/music-ducking/SFX integration remains unmerged and belongs to the other AI.

Observed:
- qwen/qwen3.8-max:free: HTTP200; HINA_READY; 3.84 seconds for the direct probe.
- /models: HTTP200, 148 declared models. Catalog presence is not proof all work.
- Env allowlist excludes the verified free ID; isolated preview explicitly selects/permits it.
- Actual UI reply: Hina local test ready, babe! Provider shown as qwen/qwen3.8-max:free, 3.9s.
- Desktop1440x900/mobile390x844: no horizontal overflow/broken images/JS page errors.
- 121 registered tool definitions, before default risk filtering. Count is not a success rate.
- First capped live agent gate: 0/5, real calls all on the approved free model.
  A regression test reproduces lost tool observations on the native-message serialization path.
- After the generic feedback fix: same five tasks passed5/5, with15 free-model requests and verified artifacts. No expected answers or task prompts changed.
- Live memory v2: 24/30 versus 8/30 offline; recall14/20, contradiction5/5, deletion5/5. Retrieval19/20. The score grades memory integration, not general intelligence.

The live evaluations used only the approved free brain. The owner later requested
their authenticated catalog in the private preview: 138 confirmed available chat
IDs, no paid inference tests. Paid tool generation remains disabled there;
there is no silent mock brain. See docs/xkiro-model-catalog.md. Its scratch workspace and chat database persist under
.runtime/local-hina, independently of eval temporary directories.
No provider credits were spent on paid models or media.

Comparison to Gemini:
Hina is an application/harness using a selected foundation model. A fair rating requires
the same held-out tasks, tool access, latency and cost controls on both systems.
No numerical intelligence score or Gemini-equivalence claim is justified yet.
Tools, retrieval and verification help a small model, but do not guarantee frontier
reasoning from a one-million-parameter model.

Creative resources:
- Existing local stack: Playwright/Chromium + HTML/CSS/canvas/GSAP and FFmpeg.
- Voice/music: ELEVENLABS_API_KEY with a plan that permits the requested API.
  https://elevenlabs.io/docs/api-reference/music/compose
  https://elevenlabs.io/docs/eleven-api/guides/cookbooks/music
- Word timing/alignment is a separate documented service/usage:
  https://elevenlabs.io/docs/overview/capabilities/forced-alignment
Local motion rendering needs no paid generation model. Generated vocals/music and
photorealistic video depend on their configured providers and approved usage.
No internal proprietary ChatGPT toolset or undocumented music API is claimed.

Phase 2a implementation:
- Open /capabilities: searchable per-tool audit receipts, stale-code detection, provider health, active memory provider and extraction status.
- The 121 registered tools classify as 25 real local contracts, 0 observed stub receipts, 31 broken/unavailable and 65 risky/guarded.
- Zero observed stubs does NOT mean zero stubs in the repository: sensitive/simulated dispatchers are deliberately not executed.
- Twenty-one guarded probes reached an audit interceptor rather than a production refusal. Their original handlers were never invoked. This exposes inconsistent approval requirements across direct and agent execution paths; review before enabling these tools.
- Twelve sensitive tool names are default-off. Enabling them requires both an instance flag and a pinned authenticated owner, plus the existing policy.
- Production rejects the mock brain. Optional HTTP401 fallback uses only configured Gemini/Groq accounts explicitly declared free by the owner, with visible provider/model/fallback reason.
- No free declaration means a visible auth error; a key alone does not prove a free billing tier.
- Docker installs checksum-verified multilingual E5, a shared Chromium runtime and FFmpeg, and compiles the API with its required Python 3.14.
- /health and Settings expose local/hosted/hash embedding state. Hash memory is labelled degraded.
- 861 web unit tests pass (2 todo). Production build/typecheck pass. Existing large-bundle and lint warnings remain.
- Browser verification covers desktop 1440x900 and mobile 390x844, tool search, actual local semantic provider and extraction status.

Remaining before claiming production completeness:
1. Resolve the 31 unavailable/failed tool contracts, distinguishing configuration, bad published arguments and implementation defects using each receipt.
2. Unify direct-route and agent approval policy for paid/delegating/control tools. The audit intercepts these; it does not certify their handlers.
3. Live-test configured voice in Nepali/Hindi/English, interruption/reconnection and lip sync. No paid voice was invoked in this phase.
4. Review/merge the other AI's PR50 independently; verify its actual final sound/caption artifacts on Hina's own machine.
5. Approve/configure paid music or cinematic generation only when wanted. Their mocked contract tests do not prove artistic quality.
6. Larger held-out reasoning, creative and reliability benchmarks. 5 file tasks and 30 memory cases cannot establish parity with Gemini or ChatGPT.
7. Private authenticated deployment/domain/account provisioning and backups; no external hosting/account changes were made.
8. Phase 2b connectors/schedules and 2c creative evals remain separate future work.

Actual Hina-authored motion check:
- FREE brain discovered the existing renderer and authored a6-second1280x720/24fps MP4 through the chat loop.
- First draft had overlapping type and an opening-frame warning. Frame review was fed back to Hina.
- Hina revised its own HTML, rendered again, and returned a real downloadable artifact (HTTP200,900,669bytes,144frames,0 renderer warnings).
- Six sampled frames show separate title/end card. The soundtrack is silent; this proves motion authoring/revision, not music or cinematic quality.
- Authorship, hashes and limits: docs/evidence/p2a-motion-demo.json; actual model composition: p2a-hina-authored-motion.html.

Final browser/configuration verification:
- Capabilities desktop/mobile and workspace desktop/companion mobile show zero browser console errors, zero uncaught page errors, zero horizontal overflow and zero broken images.
- A real VRM avatar is visible in both workspace and portrait companion views. This is not proof of live voice/lip-sync quality.
- Non-default preview origin4199 is explicitly allowed only in the private preview settings.
- The backend now accepts the capability client's existing tunnel-reminder header and PUT preflights needed by memory edits. Untrusted origins remain rejected.
- Agent model outcomes also feed the existing brain health ledger; actual agent replies no longer remain “untested” just because they did not use the ordinary chat route.

Audit correction: approval-required receipts are guarded, not broken. Synthetic file probes complete a real approval handshake; published enums and minimal local media/watch/reminder inputs are honored. Final counts are25 real local contracts,0 observed stubs,31 failed/unavailable,65 guarded out of121.

Owner catalog follow-up: removed the Qwen/MiniMax-to-Codestral reload substitution;
867 web tests pass (2 todo), production build passes, and seven catalog tests pass.
Desktop/mobile selection proof is in docs/evidence/p2a-xkiro-pro-selection.json.
The reusable opt-in launcher refreshes metadata at startup without rewriting env files.
