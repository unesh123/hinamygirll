# Security & Containment Audit Report (`feat/hina-upstream-integration`)

**Updated:** 2026-11-29T14:44:00+05:45

## 1. Remediated Path-Traversal & Boundary Bugs (`Path.is_relative_to`)
Replaced prefix-string checks (`str.startswith`) vulnerable to sibling directory escape (`C:/repo_evil` matching `C:/repo`) with canonical `os.path.realpath` + `Path.is_relative_to()` across:
1. `apps/api/hinaa_api/agent/coding_agent.py`
2. `apps/api/hinaa_api/artifacts/packager.py`
3. `apps/api/hinaa_api/coding/project_engine.py`
4. `apps/api/hinaa_api/creative/assets/manager.py`
5. `apps/api/hinaa_api/motion_studio/editkit_engine.py` (new hardened media resolver enforcing workspace containment and `asset://<asset_id>` tenant isolation inside `creative_asset_manager.storage_root`).

## 2. Subprocess & Media Hardening (`editkit_engine.py` & `editkit_tools.py`)
- Replaced raw upstream EditKit CLI/path arguments (`tools/agent_tools.json`) with server-confined tool wrappers (`editkit_probe`, `editkit_analyze`, `editkit_validate_timeline`, `editkit_render`, `editkit_qc`) registered across `TOOL_RISK_TIERS`, `DEFAULT_AGENTIC_TOOLS`, `TOOL_DISPLAY_SPEC`, and `tools/intent_gate.py`.
- All `ffmpeg`/`ffprobe` and `powershell` (`_synthesize_windows_sapi_wav`) invocations use strict `argv` lists with `shell=False`, explicit timeouts, and environment-variable argument passing (zero shell interpolation of user strings).
- Windows FFmpeg filter paths (`lut3d`, `concat.txt`) are sanitized and escaped cleanly.
- Upstream archive `editkit-1.0_(1).zip` (`sha256: e76457c502db30292ca41d4345dd504165885d5c7674ab3f4fd3c421ce244b2a`) contains no `LICENSE` file; provenance is isolated and tracked in `docs/engineering/THIRD_PARTY_LICENSES.md`.

## 3. Markdown XSS & Diagnostic Containment (`markdown.ts`)
- Collapsed `hina-diagnostics` and `diff` fenced blocks render inside `<details class="hinaa-diagnostics">` while still passing all inner text strictly through `escapeHtml()`. Verified via `src/lib/markdown.test.ts` (`10 passed`).

## 4. Provider Model Identity Honesty & Secret Hygiene
- `OpenAILLMProvider` records actual returned `model` in response payloads so gateway silent swaps (e.g., `seekai` returning `MiniMax-M2.7` for `claude-sonnet`) are never concealed.
- No secrets committed; `.env.local` untouched.
