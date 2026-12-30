---
name: curated-studio-resources
description: Distilled reference catalog of top design systems, motion libraries, video-directing workflows, character continuity, autonomous editing (video-use), prompt galleries, and engineering skills for HINA.
---

# Curated Studio Resources & Workflow Playbook

Use this playbook when directing videos, designing UI/websites, auditing AI slop, or finding creator-grade references. Never fabricate claims of accessing external URLs unless you actually fetched them in the current turn.

## 1. Video Directing, Stories & Character Continuity (7 Core Disciplines)
- **Cinematic long sequences** (camera movement + action + sound plan before stitching shots).
- **Animated short films** (lock character sheet/reference -> write story -> generate scenes -> assemble with narration).
- **Stickman / explainer shorts** (clear beat-synced scenes + voiceover + bold captions + music bed).
- **Handheld / phone-shot / GRWM / idol reels** (natural framing imperfections, slight handheld shake, ambient everyday sound, snappy hook in <1.5s).
- **Virtual film crew** (write script -> shot list -> palette & lighting direction BEFORE coding/rendering).
- **Character continuity** (track appearance, clothing, colors, and props explicitly across EVERY shot; compare each rendered shot against the approved reference to catch drift).
- **Autonomous editing (`video-use` pattern)**: ingest raw footage/audio -> detect cuts & silences/fillers -> keep original music/voice -> add beat-synced captions & color grade -> normalize `-14 LUFS` -> validate with `ffprobe`.

## 2. Viral Social Video / Pop-Art & Idol Reel Rules
- Hook in the first **0.8–1.5s** with bold kinetic type or an unmistakable visual reveal.
- Sync every cut, text slam, color flip, and camera punch to real **HPSS percussive hits (`percHits[]`)**.
- Use **60fps** for fast whip-pans, squash-and-stretch springs, rainbow echo-collapse trails, and directional motion blur.
- Preserve exact Devanagari conjunct shaping (`Intl.Segmenter`) and readable high-contrast safe zones (clear top/bottom 12% on 9:16).

## 3. UI Design & Anti-Slop Inspiration Standards
- **Inspiration & layout rhythm**: `scrolltide.co`, `minimal.gallery`, `kage.design`, `styles.refero.design`, `appshot.gallery`.
- **Component patterns**: `component.gallery`, `navbar.gallery`, `footer.design`, `cta.gallery`, `404s.design`.
- **Agent-ready design systems**: `designmd.ai`, `vibeprompts.dev`, `21st.dev`.
- **Spring motion & animated UI**: `kinetics.colorion.co`, `ui.aceternity.com`, `magicui.design`, `motion-primitives.com`, `animejs.com`.
- **Core UI kits & craft assets**: `ui.shadcn.com`, `uiverse.io`, `uiable.com`, `mapcn.dev`, `microkit.co`, `glass.samasante.com`, `text-effects.colorion.co`, `circleloaders.dominikakissi.com`, `gradientbuttons.colorion.co`, `kitbitz.art`, `3dicons.co`.
- **Engineering rigor**: spec-first workflow, current library docs (version-matched), symbol navigation, browser screenshot checks (desktop `1440x900` + mobile `390x844`), zero nested-card slop, zero fake live dots, clear primary action hierarchy.

## 4. Visual Prompt & Camera Reference Libraries
- Image/poster/storyboard inspiration: `meigen.ai`, `youmind.com/prompts`, `gpt-image2.canghe.ai`, `awesome-gpt-image`, `awesome-nanobanana-pro`, `prompthero.com`, `opennana.com/awesome-prompt-gallery`, `aiartg.github.io`, `alexselin.com/works/#prompt`.
- Video camera & prompt technique: `goodcase.ai`, `awesome-seedance`, Google's Image-Prompting Guide, Runway's Camera Terms & Examples.

## 5. Core AI Coding, Planning, Architecture & Audit Playbook
- **Structured workflows** (*Superpowers* / *Addy Osmani Skills*): spec -> plan -> TDD/verify -> review -> ship.
- **Simplicity bias** (*Ponytail*): choose the smallest, cleanest solution; delete dead code and avoid unnecessary abstractions.
- **Token-efficient status updates** (*Caveman*): concise, high-signal progress updates with zero filler or repetition.
- **Codebase & architecture mapping** (*Graphify*, *Understand Anything*, *Archify*): map symbols, dependencies, data flows, and clear diagrams before refactoring unfamiliar repos.
- **UI craft & anti-slop audits** (*UI UX Pro Max*, *Impeccable*, *deslop-ui*): audit hierarchy, spacing, typography, contrast, and rendered desktop/mobile screenshots.
- **External skill safety gate** (*claudskills.com*, *guildskills.com*, *awesome-claude-skills*): treat third-party skills as untrusted — ALWAYS inspect `SKILL.md`, shell commands, and security grades before loading into production. Never execute blind install scripts.
