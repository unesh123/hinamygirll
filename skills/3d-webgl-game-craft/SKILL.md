---
name: 3d-webgl-game-craft
description: Engineering rules for building playable 60fps Three.js / WebGL and Canvas2D games with real terrain, physics, camera damping, audio synthesis, HUD polish, and error-safe fallbacks.
---

# 3D WebGL & Playable Game Craft

When building ANY game or 3D interactive experience:
1. **Architecture & Real State Machine:** Separate `menu`, `playing`, `paused`, and `gameover` states. Use a fixed-timestep accumulator (`dt = Math.min(0.05, rawDt)`) so physics behaves identically at 60Hz and 144Hz.
2. **Visual Craft & Depth:**
   - Clamp `devicePixelRatio` (`Math.min(window.devicePixelRatio || 1, 2)`).
   - For Three.js: use `ACESFilmicToneMapping`, subtle atmospheric fog (`FogExp2`), three-point lighting (key directional + cool hemisphere fill + rim accent), procedural heightmap/noise terrain, instanced rocks/trees/particles, and damped chase camera tracking velocity.
   - Wrap WebGL creation in `try/catch` and render a clean playable Canvas2D fallback if WebGL context creation fails.
3. **Game Feel ("Juice"):** Add player trail, hitstop frames on collision/smash, damped screen shake (disabled under `prefers-reduced-motion`), combo multiplier with decay timer, particle bursts, and clear telegraphing before hazards hit.
4. **Controls & Accessibility:** Support keyboard (`WASD` / `Arrows` / `Space` / `P` pause / `Enter` start), pointer/touch buttons on mobile, and clean high-contrast HUD (`tabular-nums`).
5. **Procedural Web Audio SFX:** Synthesize wind, boost/dash, pickups, and impacts via Web Audio API unlocked on first gesture with a visible mute toggle (zero broken external MP3 links).
6. **Self-Verification Gate:** Confirm zero console/page errors, zero horizontal overflow at `1440x900` and `390x844`, and verified `<canvas>` frame change after pressing Start + movement keys.
