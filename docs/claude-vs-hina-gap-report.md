# Claude / Sauna AI vs. HINA (`HINAMYGIRL`) — Honest Architecture & Gap Report

*Audited directly against the live workspace on 2026-12-27.*

## 1. What HINA Already Has (Verified on Disk)
| Layer | Status | Real Location / Evidence |
| --- | --- | --- |
| Multi-agent Swarm & Orchestration | ✅ Built & Wired | `harness/swarm_orchestrator.py`, `cognitive/subagent_swarm.py`, `tools/swarm_tool.py`, `tools/subagent_fork.py`, `DEFAULT_AGENTIC_TOOLS` now enables `swarm_orchestrate`, `workspace_spawn_subagent`, `subagent_fork`, `subagent_fork_batch`. |
| MCP Integration Hub | ✅ Built & Wired | `integrations_hub/mcp_client.py`, `mcp_service.py`, `mcp_store.py`, `mcp_agent_tools.py`, `integrations/github_mcp.py`. `github_mcp` is now enabled in `DEFAULT_AGENTIC_TOOLS`. |
| Dynamic Skills Loader | ✅ Built & Wired | `tools/skill_tools.py` (`list_workspace_skills`, `read_workspace_skill`) discovers all `.agents/skills/*/SKILL.md` and `skills/*/SKILL.md` dynamically. |
| Reference Video Analysis | ✅ Built & Tested | `media/reference_analyzer.py` + `reference_analyze` tool + `POST /api/v1/reference/analyze` (cut times, pacing, motion curve, dominant palette, polarity). |
| Untouched Audio Extract / Download / MD5 Verify | ✅ Built & Verified | `anime_studio/audio_pipeline.py` + `audio_extract_verify` tool + `POST /api/v1/audio/extract` (`yt-dlp` download, `-c:a copy`, MD5 verification). Verified identical MD5 on real reference MP4 & rendered MP4. |
| 3-State Anime Lip-Sync Studio | ✅ Built & Verified | `anime_studio/face_rig.py`, `lipsync.py`, `compositor.py`, `pipeline.py` (`_cl`/`_op`/`_bl`, zero ghost mouths, Devanagari+English phonemes, `0.035s` lead, `Mukta-Bold.ttf`, `1080×1920 @ 30fps`, `1080×1350` at `y=285`, petals, flash, shake, neon heart). |
| Remotion Motion Graphics Studio | ✅ Built & Tested | `apps/remotion` + `packages/motion-core` + `remotion/director.py` (30–60s+ beat-synced) + `remotion/self_review.py` critique/repair loop. |
| Browser Automation | ✅ Installed | `playwright` installed in `apps/api/.venv` + `browser_cloud_agent` wired. |
| Docker Sandbox Adapter | ⚠️ Built, Daemon Stopped | `sandbox/docker_adapter.py` + `docker.exe` installed, **Docker Desktop daemon is not currently running**. |
| Media & Provider Keys (`.env.local`) | ⚠️ Present (Names Only) | `OPENAI_API_KEY`, `OPENAI_IMAGE_API_KEY`, `GEMINI_API_KEY`, `STABILITYAI_API_KEY`, `FREEPIK_API_KEY`, `MAGNIFIC_API_KEY`, `HEYGEN_API_KEY`, `VIDEOKR_API_KEY`, `DEEPGRAM_API_KEY`, `ELEVENLABS_API_KEY`, `Fish_Audio_API_KEY`, `GITHUB_TOKEN`, `EXA_API_KEY`, `FIRECRAL_API_KEY`. *Presence != active billing/quota.* |

## 2. What Is Still Missing Compared to Claude / Sauna AI
### A. Free / Local Gaps (No Paid Key Needed)
1. **Word-level transcription (`faster-whisper`)** — `MISSING` in `apps/api/.venv`. Without it, raw uploaded reels cannot automatically generate millisecond Devanagari/English word timestamps (`[{text, start, end, speaker}]`) for lip-sync and captions.
2. **Vocal / music stem separation (`demucs`)** — `MISSING` in `apps/api/.venv`. Needed to cleanly strip background music before lip-syncing dry dialogue vocals.
3. **Audio beat analysis (`librosa`, `soundfile`)** — `MISSING` in `apps/api/.venv`. (`anime_studio` already works around this using `ffmpeg` bandpass RMS; `music/pipeline.py` benefits from full `librosa` installation.)
4. **HarfBuzz / Chromium Devanagari caption shaping** — Python/PIL shapes `Mukta-Bold.ttf` readably, but halant conjuncts (`स्`, `क्र`) are shaped perfectly by **Chromium / HyperFrames / Pango** (Playwright is already installed in `.venv`).
5. **Docker Desktop daemon** — Must be started on Windows so `sandbox/docker_adapter.py` runs isolated container builds/tests instead of host subprocesses.
6. **Remaining unregistered tools** — Out of **176+** registered tools, **67** are enabled in `DEFAULT_AGENTIC_TOOLS` (the rest are intentionally gated/specialized; expand only with explicit risk-tier review).

### B. Paid / GPU API Gaps (What Makes Sauna AI Draw & Animate New Scenes)
1. **Image-editing API with active credits** — Needed to edit canonical `refs/*.png` character sheets into *brand-new* 3-state rigs (`_cl`, `_op`, `_bl`) and wide keyframes (never text-only redraw). You already have key slots for `OPENAI_IMAGE_API_KEY`, `GEMINI_API_KEY`, `STABILITYAI_API_KEY`, `FREEPIK_API_KEY`; billing/quota must be verified live.
2. **Image-to-Video (I2V) API with active credits** — Needed to turn wide keyframe stills into 4s animated anime shots (Higgsfield, fal.ai, Magnific Video, Runway/Kling).
3. **Neural lip-sync GPU backend (optional upgrade)** — For photoreal/arbitrary-angle video lip-sync beyond 3-state 2D rigs (`TMElyralab/MuseTalk` 1.5 needs a CUDA GPU).

## 3. Recommended Open-Source GitHub Repositories to Plug In
| Capability | Repository | How It Upgrades HINA |
| --- | --- | --- |
| HTML/GSAP-to-MP4 with perfect Devanagari shaping | `heygen-com/hyperframes` | Replaces PIL text rendering with Chromium/HarfBuzz so conjuncts shape identically to Chrome. |
| Real-time neural lip-sync | `TMElyralab/MuseTalk` | Upgrades beyond 3-state rigs to full audio-driven latent lip-sync on GPU. |
| Vocal / BGM stem separation | `facebookresearch/demucs` | Isolates dry speech vocals before lip-sync & captions. |
| Fast word-level ASR timestamps | `SYSTRAN/faster-whisper` | Auto-generates Devanagari/English word timings from any uploaded video or URL. |
| Lip-sync over MCP | `flyworks-ai/flyworks-mcp` | Exposes zero-shot lip-sync as a standard MCP tool. |
| Stateful multi-agent orchestration | `langchain-ai/langgraph` | Checkpointed DAG/cyclic graphs with human-in-the-loop gates. |
| Docker-isolated coding swarm | `desplega-ai/agent-swarm` | Hub-and-spoke sub-agents inside ephemeral non-root Docker containers with internal MCP proxy. |
