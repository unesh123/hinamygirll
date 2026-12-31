---
name: pop-art-kinetic-60fps
description: 60fps After Effects-grade kinetic typography, pop-art collage posters, Devanagari/Nepali music videos, rainbow echo-slam trails, continuous camera whip-pans, and beat-locked 2D characters in pure Canvas 2D code.
---

# Pop-Art Kinetic Typography & 60fps Motion Craft

Use this skill whenever recreating or designing a colorful music video, reel, lyric edit, or Nepali/South-Asian pop-art poster **in pure code** (no image generation required).

## 1. Frame Rate & Timing Law
- **ALWAYS render kinetic reels at `60fps`** (`fps: 60`), NEVER 30fps — fast whip-pans, spring overshoots, and echo collapses visibly stutter at 30fps.
- **Lock EVERY event to real HPSS percussive hits (`percHits[]`)**, NEVER coarse uniform beat guesses.
- **Continuous motion rule**: ZERO completely frozen frames. Every held word, badge, flower, sunburst, and character continues breathing (`scale ±1.5%`, `rot ±0.03rad`, slow background ray spin, drifting petals).

## 2. Typography & Scale Law
- **Edge-to-edge poster scale**: hero Devanagari / Latin words fill **78–92% of frame width** (`230–310px` on `1080×1920`). Never timid 120px floating labels!
- **Triple-layer die-cut sticker stack**:
  1. Offset dark drop shadow (`#1C1427`, `+10px, +14px`)
  2. Thick crisp white die-cut outline (`28–36px`, `lineJoin: 'round'`)
  3. High-contrast saturated fill (`#CE0E3B`, `#1B4DFF`, `#FDC42A`, `#FFFFFF`, `#FF4D8D`)
- **Devanagari safety**: Use `"Noto Sans Devanagari", "Nirmala UI", sans-serif`. Reveal progressively ONLY by **grapheme cluster** (`HFX.pop.syllables` / `Intl.Segmenter`) so conjuncts (`न्छी`, `प्या`, `र्`, `मा`) never break. Zero letter-tracking on Devanagari.

## 3. Signature Animation Effects (`HFX.pop.*`)
- **Rainbow Echo-Slam** (`HFX.pop.echoSlamText`): 4 stacked echo copies (`#00C2FF`, `#FF4D8D`, `#FF922B`, `#1B4DFF`) slam down into the crisp primary word over `0.34s` (`outExpo`) with radial comic burst ticks (`HFX.pop.burstTicks`).
- **Squash & Stretch Pop** (`HFX.pop.squashPop`): area-preserving spring elasticity (`scaleX = 1 + s, scaleY = 1 / (1 + s)`) on every beat hit and badge entrance.
- **RGB Chromatic Hit Flash** (`HFX.pop.rgbSplitText`): brief `0.14s` cyan/magenta horizontal split on major drops and beat flips.
- **Infinite Whip-Camera Pan**: Instead of swapping static centered cards, place sticker words across virtual `(x, y)` coordinates and pan a continuous 60fps camera with velocity-driven `HFX.pop.directionalBlur`.
- **Hard 3-Color Beat Flips**: On high-energy repeating chorus words (e.g. `मेरी`), flip sunburst palette across 3 bold complementary hues (**Crimson → Emerald → Orange**) synced to consecutive `percHits[]`.
- **Authentic Cultural Framing**: Pair rotating sunbursts, comic halftone dots, and geometric woven **Dhaka borders** (`HFX.pop.dhakaBorder`).

## 4. Character & Depth Law (Pure 2D Code)
- Every 2D character uses **smooth radial/linear shading gradients**, glossy hair highlights, expressive eyebrows, periodic blinking, swinging earring spring lag, beat-bouncing shoulders, and a **tight die-cut white sticker outline** hugging the silhouette.
- Use multi-plane parallax (sunburst/sky `0.2`, mountains/halftone `0.5`, hero/type `1.0`, drifting petals `1.35`).
- **Portrait photo honesty**: If the user uploads a real portrait cutout or photo (`k.images[0]` / `k.clips[0]`), frame it cleanly inside the heart/scallop sticker medallion; otherwise draw the stylized 2D character cutout cleanly and state honestly that photographic likeness requires an uploaded photo or image-gen key.

## 5. Reference-Match Polish Rules (Learned From Live QA)
- **Vibrant saturation, never muddy**: Match bright pop-art crimson (`#e50945`), royal blue (`#1546ff`), marigold (`#f9b91e`), hot pink (`#ff2f7d`), and emerald (`#00a86b`). Avoid darkening bright references with heavy dark vignettes (`alpha <= 0.10` max on pop-art!).
- **High-contrast medallion core**: Inside a marigold scalloped badge, use a **deep navy/indigo base (`#0d1b8a`) with bright royal-blue halftone dots (`#1f56ff`)** — never pale pastel blue that washes out the hero portrait.
- **Authentic Dhaka tapestry border**: Use nested interlocking diamond weave geometry (`HFX.pop.dhakaBorder`) with crimson, orange, emerald, gold, and white selvedge lines — never plain stacked horizontal blocks.
- **Chunky bubbly sticker type + real echo/extrusion**: For Latin pop stickers (`"my"`), use rounded ultra-bold weight filling ~80% of the heart with a bold offset **red outline echo** (`echoColor: '#e50945'`); for Devanagari top-titles (`"मेरी"`), use **solid stacked 3D extrusion** (`extrude: 12`, `outer: '#1a0820'`, crisp white fill).
- **Smooth beat-locked transitions**: Use `HFX.sequence` (`whipPan` / `zoomThrough`, `0.20–0.28s`) with velocity directional blur across scene cuts rather than bare hard cuts, and drive all stickers/ticks with `HFX.pop.squashPop` / `HFX.pop.echoSlamText`.
- **Real original soundtrack muxing**: When recreating a reference video, always pass the reference MP4/audio as `audioPath` (`-vn -map 0:v:0 -map 1:a:0?` guarantees FFmpeg keeps HINA's rendered video and muxes only the real song audio).
