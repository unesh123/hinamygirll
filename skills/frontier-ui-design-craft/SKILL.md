---
name: frontier-ui-design-craft
description: Editorial design system, typography, spacing rhythm, contrast, responsiveness, and anti-AI-slop rules for building award-worthy websites and full-stack web apps.
---

# Frontier UI & Website Craft

When designing or rebuilding ANY website, dashboard, or SaaS app:
1. **No AI Slop:** Remove redundant explanations, vague headings, nested card-inside-card borders, gratuitous rainbow gradients, decorative glowing dots, and generic "Submit" buttons (name every action clearly).
2. **Design Tokens First:** Define semantic CSS variables (`--bg-0`, `--bg-1`, `--text-0`, `--text-1`, `--accent`, `--border`, `--radius-lg`) and keep body text contrast `>= 4.5:1`.
3. **Editorial Hierarchy:** One dominant hero focal message, `<= 2` primary hero actions, generous breathing room, crisp display/body font pairing, and `tabular-nums` for metrics and prices.
4. **Real Interactivity & Honest State:** Working search/category filters, multi-view hash routing (`#home`, `#catalog`, `#about`, `#contact`) when multiple pages are requested, inline form validation, persistent `localStorage` state, and explicit `[Placeholder]` labels instead of fake institutional claims or invented metrics.
5. **Mobile-First Verification:** Every layout must pass `1440x900` AND `390x844` with zero horizontal overflow, zero broken images, and keyboard-visible `:focus-visible` outlines.
6. **No Fragile External Assets:** Prefer crisp inline SVG icons and geometric/CSS visuals over external hotlinked URLs that break inside offline or sandboxed previews.
