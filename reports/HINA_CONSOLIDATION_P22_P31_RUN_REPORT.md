# HINA Consolidation P22–P31 End-to-End Run Report

**Run ID**: `exp_hina_p31_e2e_ad536d61`  
**Branch**: `feature/hina-motion-upgrade`  
**Artifacts**:
- Print HTML Report: `reports/hina_p22_p31_e2e_run.html`
- Paired A4 PDF Report: `reports/hina_p22_p31_e2e_run.pdf`
- Export ZIP & Manifest: `apps/data/exports/manifest.jsonl`
- Desktop / Mobile Screenshots:
  - `docs/evidence/e2e_main_1280.png`
  - `docs/evidence/e2e_main_390.png`
  - `docs/evidence/e2e_share_1280.png`
  - `docs/evidence/e2e_share_390.png`

## End-to-End Pipeline Execution

1. **Asset Download (`asset_download`)**: Streamed beat audio (`https://cdn.example.com/audio/e2e_beat_120.wav`) through mocked transport with magic-byte WAV verification and SHA-256 ledger append (`apps/data/downloads/manifest.jsonl`).
2. **3-Track Beat-Synced 15s Render (`motion_studio.audio_track`)**:
   - Mixed 3 tracks (`mix_audio_tracks`) and extracted `BeatGrid` (`cut_mode = "beat_locked"` at `120 BPM`).
   - Rendered 4 beat-aligned MP4 scenes (`640x360 @ 30fps`, `15.0s`) muxed with 2-pass EBU R128 normalization.
   - Post-encode FFmpeg `ebur128` verification measured **`-14.0 LUFS`** integrated (target `-14.0 LUFS ± 1.5`).
3. **Render -> Look -> Fix Critique (`harness.render_critique`)**:
   - Evaluated flawed HTML (`width: 2100px` overflow + `#777777` on `#555555` contrast).
   - Caught `["overflow", "contrast"]` on attempt 1, auto-fixed in 1 pass, and passed attempt 2 (`attempts = 2, passed = true, fixed = true`).
4. **Print HTML + A4 PDF Report (`export_print_html_and_pdf`)**:
   - Produced print-ready A4 HTML with inline SVG metrics chart, fallback table, and source citations paired with verified `.pdf`.
5. **Self-Contained Export ZIP + Live Browser Verification (`build_share_export_bundle`)**:
   - Bundled HTML site, `15s` MP4, and HTML/PDF reports into downloadable `.zip` and Share Preview (`/api/exports/exp_hina_p31_e2e_ad536d61/preview`).
   - Playwright verified `1280x800` and `390x844` on both main workspace and Share Preview: `0` console errors, `0` page errors, `0` horizontal overflow (`scrollWidth == innerWidth`), and `TopBarV6` renders both `HINA` brand label and connection pill cleanly at `390px` (`width = 74px`).
