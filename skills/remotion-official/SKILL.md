---
name: remotion-official
description: Official Remotion v4 React video engineering rules for deterministic frame-accurate rendering.
---

# Remotion v4 Engineering Skill

## Deterministic Frame Purity
1. **Everything derives from `useCurrentFrame()` and `useVideoConfig()`**:
   - Every visual coordinate, opacity, rotation, blur, scale, SVG `strokeDashoffset`, and particle position MUST be a pure function of `frame`, `fps`, `width`, `height`, and `durationInFrames`.
   - Use `random(seed)` from `"remotion"` for deterministic pseudo-randomness (`Math.random()` causes flicker between frames!).
   - **Never** use CSS `transition`, CSS `@keyframes`, `setTimeout`, `setInterval`, or `requestAnimationFrame`.
2. **Time Conversions (`fps = 60` final, `30` preview)**:
   - Convert seconds `t` from `beats.json` / `lyrics.json` via `Math.round(t * fps)`.
   - Never hard-code `30` frames = 1 second; always multiply by `fps` (or pass seconds `t = frame / fps`) so 0.5x/30fps previews and 60fps finals match to the exact timestamp!
3. **Remotion Building Blocks**:
   - `<AbsoluteFill>`: stacked compositor layers.
   - `<Sequence from={startFrame} durationInFrames={durFrames}>`: time-shifted shot blocks; inside a `<Sequence>`, `useCurrentFrame()` starts cleanly at `0`!
   - `<Series>` / `<Series.Sequence>`: sequential cuts without manual `from` arithmetic.
   - `spring({ frame, fps, config: { damping, stiffness, mass }, durationInFrames })`: spring physics.
   - `interpolate(frame, [inA, inB], [outA, outB], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.exp) })`.
   - `<Audio src={staticFile(name)} />` for project audio files in `public/`.
   - No external HTTP URLs during offline/sandboxed render; use `staticFile(...)` for local assets in `public/` and JSON imports from `./data/*.json`.
4. **HINA Motion Core (`@hina/motion-core/remotion`)**:
   - Available ready-made components you may import, compose, or extend:
     - `KatanaSlice`, `KineticWords`, `AuraTitle`, `SpeedLinesHit`, `PostFX`, `FlashTransition`, `LightLeak`, `ZoomThrough`, `ShakeWrapper`, `ProceduralPreset`, `KineticText`, `LetterStagger`, `LyricSyncOverlay`, `SafeZoneOverlay`.
   - You can also write completely bespoke React + SVG + Canvas Remotion components in `src/scenes/` whenever a creative brief requires effects not in `@hina/motion-core`.
