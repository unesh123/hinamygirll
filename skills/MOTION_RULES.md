---
name: motion-rules
description: HINA Studio Motion Code Mode craft standard loaded for every Remotion motion job (M3).
---

# HINA Motion Craft & Engineering Rules (`MOTION_RULES.md`)

Every frame produced in Motion Code Mode (`jobs/{jobId}/`) is evaluated against studio-grade motion design standards, programmatic geometry checks, and vision critique before delivery.

## 1. Timing & Curves (Springs & Cubic Bezier Only)
- **Zero linear motion**: Never use un-eased linear interpolation for entrances, exits, or camera moves. Use Remotion `spring({ frame, fps, config })` or exponential/cubic `Easing.bezier(...)` curves.
- **Tuned spring profiles**:
  - Snappy punch / kinetic hit: `{ damping: 14, stiffness: 260, mass: 0.6 }`
  - Clean editorial reveal / settle: `{ damping: 20, stiffness: 160, mass: 0.9 }`
  - Heavy bass impact with slight overshoot: `{ damping: 11, stiffness: 210, mass: 0.75 }`
- **3-property entrance cap**: Animate at most **3 properties** simultaneously per element entrance (e.g., `translateY + opacity + scale` OR `blur + opacity + scale`), settling with subtle controlled overshoot and holding cleanly so text stays legible.
- **Micro-stagger (3–6 frames)**: Stagger letters, words, list items, and UI chips **3–6 frames apart** (`i * 4` at 60fps or normalized `Math.round(0.05 * fps)`). Never reveal an entire multi-word headline flat on frame 0 without stagger or kinetic accent.

## 2. Typography Scale, Hierarchy & Safe Zones (9:16 First)
- **Dramatic scale contrast**: Mix at least two distinct type treatments and hierarchy tiers (e.g., massive heavy display keyword `900` weight alongside clean tracked-out uppercase eyebrow/subhead `500`–`600` weight in tabular monospace or geometric sans).
- **Title-safe margins (1080×1920 9:16)**:
  - Horizontal safe zone: keep all foreground typography and logos within `left >= 9%`, `right >= 9%` (`maxWidth: 82%` of width).
  - Vertical safe zone for 9:16 Reels/Shorts/TikTok overlays: keep primary titles and captions clear of the **top 12%** (`>= 230px` at 1920h) and **bottom 14%** (`<= 1650px` at 1920h) unless intentionally framed as a background ghost watermark (`opacity <= 0.15`).
  - Landscape `16:9` / Square `1:1`: keep all readable text inside a strict **10% inset safe frame**.
- **Zero text collisions or spelling errors**: Measure/clamp font sizes smoothly (`Math.min(targetSize, Math.floor((width * 0.80) / Math.max(2.4, charCount * 0.58)))`) and never render truncated words, overlapping layers, or misspelled copy.
- **Legibility**: Always provide `>= 4.5:1` contrast (dark radial scrim, drop shadow, or solid frosted pill behind text over bright/moving footage or imagery).

## 3. Section Pacing & Beat Synchronization
- **0–1.5s Hook**: Strongest visual claim, sharpest beat, or katana/impact cut lands within the first 1.5s. Zero slow, empty fade-in openings.
- **Audio-driven cuts (`beats.json` / `downbeats.json` / `sections.json` / `energy.json`)**:
  - Snap scene cuts and major typographic reveals directly to `beats` / `downbeats` (`frame = Math.round(t * fps)`, target `<= 1 frame` offset).
  - Big bass drops (`sections.drops` or high `energy[frame].bass`) receive scale punch (`1 + bass * 0.08`), directional flash (`2–3` frames at `60fps`), or chromatic split + speed lines.
  - Verse / breakdown sections breathe with deliberate negative space and slow camera push (`scale 1.0 -> 1.05`).
- **Word-by-word lyrics (`lyrics.json`)**: When lyrics are supplied, activate each word within **<= 2 frames** of its `startFrame` / `start` timestamp with clear active-word highlight + spring pop.
- **Continuous progression**: Never let more than **1.5 seconds** elapse without meaningful motion (camera drift, glyph stagger, progress indicator, bass pulse, or scene transition).

## 4. Compositing, Look Stack & Finish (Render Order)
- **Layered depth**: Stack `(1) background gradient/plate + procedural FX` -> `(2) giant ghost typography / vector HUD geometry / SVG paths` -> `(3) foreground typography & brand marks` -> `(4) finish look stack`.
- **Mandatory Post-FX Finish Stack** (applied via `<PostFX />` or equivalent top-most pointer-events-none layer):
  1. **Color grade** (one coherent dominant tone + one ink + one accent color used sparingly, e.g. `#06070d` / `#f8fafc` / `#ff3b3b` or `#38bdf8`).
  2. **Subtle animated film grain** (`opacity 0.05–0.12`, deterministic per-frame seed `random(\`grain-\${frame}\`)` — never static, never noisy confetti).
  3. **Vignette** (soft radial darkening from ~58% edge radius to anchor center focus).
  4. **Optional 2.39:1 letterbox** for widescreen/anime cinema moments.
- **Final delivery spec**: **60 fps**, progressive `yuv420p` H.264 MP4, EBU R128 loudness normalized to **-14 LUFS (±1.0 LU)**, `-1.5 dBTP` ceiling.

## 5. Anti-Cliché List (Forbidden Mistakes)
- **NO** single static centered title card held unchanged across the piece.
- **NO** raw un-eased linear slide-ins (`frame * constant` without easing).
- **NO** rainbow/neon gradient soups or >2 competing accent colors on the same beat *unless* the user/reference explicitly calls for a bright pop-art collage style (follow `pop-art-kinetic-60fps` instead, keeping saturated color-blocks clean with crisp white die-cut borders and strong figure-ground contrast).
- **NO** blurry stretched raster upscales or clipped aspect ratios on logos.
- **NO** external network fetches during render (`Math.random()` is also forbidden — always use `random(seed)` from `remotion`).
- **NO** CSS `@keyframes`, `transition`, or `requestAnimationFrame` (they break deterministic frame-by-frame Remotion rendering).
- **NO** solid/blank frames, frozen segments > 1.5s, or unreadable tiny captions (`< 24px` on `1080×1920`).
