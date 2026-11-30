# HINA Consolidation Directive Status (P22–P32)

Branch: `feature/hina-motion-upgrade`
Date: 2026-11-28 / 2026-11-29

## Phase Completion Matrix

| Phase | Scope | Status | Primary Artifacts |
| --- | --- | --- | --- |
| **P22** | Unify Runtime A + Runtime B tool surface | **DONE** (`414ad03`) | `apps/api/hinaa_api/harness/tool_surface.py`, `apps/api/hinaa_api/harness/loop_tools.py`, `apps/api/hinaa_api/harness/agent_step.py`, `apps/api/tests/test_loop_tools.py` |
| **P23** | Scope MCP tools inside Console loop with server provenance & confirmation gate | **DONE** (`414ad03`) | `apps/api/hinaa_api/harness/tool_surface.py`, `apps/api/hinaa_api/harness/agent_step.py`, `apps/api/tests/integrations_hub/test_hub_mcp.py` |
| **P24** | Safe streaming asset downloader (SSRF hop checks, 2 GiB cap, magic-byte MIME, optional `yt-dlp`) | **DONE** | `apps/api/hinaa_api/tools/asset_download.py`, `apps/api/tests/test_asset_download.py` |
| **P25** | Beat-locked cuts (`motion_studio.audio_track`), honest lyric line alignment, 3-track mix & `-14 LUFS` | **DONE** | `apps/api/hinaa_api/motion_studio/audio_track.py`, `motion_studio/{spec,planner,__init__}.py`, `creative/lyric_video/renderer.py`, `tools/code_animation_tool.py`, `tests/test_motion_audio_sync.py`, `tests/test_motion_typography.py` |
| **P26** | Render -> Look -> Fix visual critique loop (WCAG `<4.5`, overflow, clipping, blank frames, hard 2-attempt cap) | **DONE** | `apps/api/hinaa_api/harness/render_critique.py`, `apps/api/hinaa_api/harness/agent_step.py`, `apps/api/tests/test_render_critique.py` |
| **P27** | Gated git write path (`git_diff_stat`, `git_branch`, `git_commit`, `git_push`) + unconditional destructive command refusal | **DONE** | `apps/api/hinaa_api/tools/git_write.py`, `apps/api/hinaa_api/tools/policy.py`, `apps/api/hinaa_api/security/action_approvals.py`, `apps/api/tests/test_git_write.py` |
| **P28** | Parallel subagent isolation (`files_owned` conflict pre-flight, `min(4, cpu_count)`, untrusted wrapping) | **DONE** | `apps/api/hinaa_api/tools/subagent_fork.py`, `apps/api/tests/test_subagent_fork.py` |
| **P29** | Durable wake-ups (`5m`..`30d`, 1 pending/run, JSON payload, worker kill + restart recovery) | **DONE** | `apps/api/hinaa_api/autopilot/{store,service,worker}.py`, `apps/api/hinaa_api/tools/wakeup_tools.py`, `apps/api/tests/autopilot/test_wakeup_scheduler.py` |
| **P30** | Print-ready A4 HTML + paired `.pdf` with inline SVG charts, fallback tables, `"n/a"` nulls & citations | **DONE** | `apps/api/hinaa_api/artifacts/exporters/markdown_html.py`, `apps/api/hinaa_api/tools/{document_generate,pdf_generate}.py`, `apps/api/tests/test_document_generate.py` |
| **P31** | Live SSE `artifact_updated` Run Preview, self-contained Share Preview ZIP + manifest, TopBar `390px` fix | **DONE** | `apps/api/hinaa_api/harness/share_export.py`, `tools/export_bundle_tool.py`, `routers/loop_router.py`, `main.py`, `apps/web/src/features/chat/components/LoopAgentRunPanel.tsx`, `TopBarV6.tsx`, `App.css`, `aurora.css`, `apps/api/tests/test_share_export.py` |
| **P32** | Reconcile Claude `mini-code/hina-upgrade-phase1 @ e7c32c5` | **DEFERRED** | Commit `e7c32c5` is not present in local git objects or `origin/mini-code/hina-upgrade-phase1` (which stops at `8f7d6ac`); `c7ee680` and `8f7d6ac` are already ancestors of `HEAD`. Security guards preserved intact. |

## Claude Branch Audit Summary
- Checked local git DAG and `origin`: `c7ee680` (`claude/perfect-fix-question-9374f1`) and `8f7d6ac` (`origin/mini-code/hina-upgrade-phase1`) are already merged/ancestors of `HEAD` (`feature/hina-motion-upgrade`).
- Commit `e7c32c5` (`foundry/access.py`, `apps/api/hinaa_api/motion/`, Phase 7 edge fail-closed guard) is not pushed to `origin` yet; P22–P31 were consolidated cleanly onto the existing `motion_studio/`, `creative/lyric_video/`, `harness/`, `tools/`, and `autopilot/` modules on `feature/hina-motion-upgrade`.
