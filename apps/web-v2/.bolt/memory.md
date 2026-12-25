# Project memory

## Product intent & audience

- HINA: unified, adaptive, cinematic AI creative-collaboration environment.
- Combines chat, motion graphics studio, filmmaking workspace, reference analysis, coding workspace, and node-based canvas.
- Audience: creative professionals seeking high-end visual sophistication with mathematical motion control and programmable creativity.
- Core philosophy: conversation → code → motion → cinema → executable artifacts.

## Brand personality & voice

- "Intelligence in motion." — cinematic, premium, purposeful.
- Typography is a product signature; motion expresses intelligence.
- Never a generic dashboard or disconnected tool collection.
- Honest states over simulated functionality (no fake connections or results).

## Visual design & UX direction

- Light and dark themes; adaptive workspace shell with narrow left rail.
- Signature opening: "HINA. / Intelligence in motion." using variable-font morphing, directional masks, timed typography, subtle depth; skippable, plays once.
- Animation timing conventions: 100–140ms hover, 120–180ms buttons, 180–260ms panels, 220–320ms modals, 280–420ms workspace transitions; physically-based springs for spatial interactions.
- Avoid: slow typewriter AI responses, continuous decorative GPU-wasting animation, decorative math equations without functional effect.
- Reveal patterns: restrained typography mask reveals, staggered content reveals, stable word/chunk AI streaming, animated numerical transitions.
- Respect reduced-motion preferences.

## Decisions, constraints & rationale

- Stack: React + TypeScript, Vite, Tailwind, Framer Motion, GSAP, Three.js/R3F, React Flow, Monaco, Zustand, TanStack Query, Lucide icons. FastAPI backend compatibility.
- `@/` path alias maps to `src/`. Reuse existing components (e.g. LivePreviewDock) — no duplicate implementations.
- Lazy-load intensive creative workspaces; isolate streaming updates from video/canvas/avatar rendering.
- Never expose private API credentials in frontend; AI chat requires `OPENAI_API_KEY` secret — shows honest "not connected" state until configured.
- Use clearly labeled demo data where backend unavailable; no fake API integrations or benchmarks.
- Motion studio: 6 animated title styles, draggable-keyframe timeline, Bézier curve editor, audio beat detection, undo/redo, real-time video export.
- Command palette via ⌘K. Session sidebar supports search, pin, rename, delete.
- Phased build: Phase 1 complete (design system, chat, motion studio). Cinema, Build, Canvas greyed out as later phases.

## Open questions & assumptions

- Phase 2+: HINA Cinema (storyboard, shot management, provider adapters for Kling/Veo/Seedance/Higgsfield), Reference Intelligence, HINA Build (Monaco + live preview), HINA Canvas (node editor).
- Backend contract integration deferred to Phase 6 — current AI features need key configuration to function.
- Real-time video export quality/performance untested in browser preview.
- Existing HINA repository components and FastAPI backend assumed available for later integration.