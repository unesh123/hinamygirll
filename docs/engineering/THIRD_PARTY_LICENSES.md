# Third-Party Licenses & Notices

This branch integrates or interfaces cleanly with upstream open-source projects checked out in `../hina-upstream-sources/` without merging their `.git` histories or copying unreviewed upstream trees into HINA.

## 1. OpenAI Codex CLI (`openai/codex`)
- **Pinned Commit:** `dfd76bb740dbe54d1e8015245d9758ba5debfad5`
- **License:** Apache License, Version 2.0 (`Apache-2.0`)
- **Verified Checkout License Path:** `../hina-upstream-sources/codex/LICENSE`
- **Integration Boundary:** Accessed as a subprocess read-only specialist (`--sandbox read-only`) via `apps/api/hinaa_api/integrations/codex_specialist.py` and `apps/api/hinaa_api/tools/codex_review_tool.py`.

## 2. LibreChat (`LibreChat-AI/LibreChat`)
- **Pinned Commit:** `4700c44eb77c142b4f9f8b87476924f22890eb39`
- **License:** MIT License (`MIT`)
- **Verified Checkout License Path:** `../hina-upstream-sources/librechat/LICENSE`
- **Integration Boundary:** Designed to run strictly in its own Docker Compose stack (`librechat/docker-compose.yml`, separate MongoDB/Meilisearch/RAG store, loopback port binding). Surfaced in HINA via a sanitized external tab link in `apps/web/src/features/integrations/LibreChatWorkspaceCard.tsx` and `apps/web/src/design-system/layout/TopBarV6.tsx`.

## 3. EditKit (`editkit-1.0`) — Internal Reference Archive
- **Source Archive:** `media_1795936284167_a8e05306.zip` (`sha256: e76457c502db30292ca41d4345dd504165885d5c7674ab3f4fd3c421ce244b2a`, `40,761` bytes, unpacked unmodified to `../hina-upstream-sources/editkit`).
- **License Status:** **No explicit LICENSE file** was included inside `editkit-1.0_(1).zip`. Commercial redistribution requires obtaining explicit license confirmation from the original author.
- **Integration Boundary:** Adapted and security-hardened as server-safe workspace-confined tools under `apps/api/hinaa_api/motion_studio/editkit_engine.py` and `apps/api/hinaa_api/tools/editkit_tools.py` (`editkit_probe`, `editkit_analyze`, `editkit_validate_timeline`, `editkit_render`, `editkit_qc`).
