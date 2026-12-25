import type { CSSProperties } from 'react';

interface GradeParams {
  brightness?: number;
  contrast?: number;
  saturate?: number;
  sepia?: number;
  hue?: number;
  grayscale?: number;
  tint?: string;
  blend?: CSSProperties['mixBlendMode'];
  tintOpacity?: number;
}

export interface LookDef {
  id: string;
  name: string;
  category: 'Film stock' | 'Blockbuster' | 'Monochrome' | 'Vintage' | 'Stylized' | 'Natural';
  g: GradeParams;
}

export const LOOKS: LookDef[] = [
  { id: 'kodak-2383', name: 'Print 2383', category: 'Film stock', g: { contrast: 1.12, saturate: 1.05, sepia: 0.12, tint: '#1d3a4a', blend: 'soft-light', tintOpacity: 0.35 } },
  { id: 'portra', name: 'Portrait 400', category: 'Film stock', g: { brightness: 1.05, contrast: 0.95, saturate: 0.92, sepia: 0.15, tint: '#ffd6b0', blend: 'soft-light', tintOpacity: 0.35 } },
  { id: 'ektar', name: 'Vivid 100', category: 'Film stock', g: { contrast: 1.1, saturate: 1.35, tint: '#ff6a3d', blend: 'soft-light', tintOpacity: 0.15 } },
  { id: 'cinestill', name: 'Tungsten 800', category: 'Film stock', g: { contrast: 1.08, saturate: 1.1, hue: -8, tint: '#2b4cff', blend: 'soft-light', tintOpacity: 0.25 } },
  { id: 'fuji-eterna', name: 'Eterna', category: 'Film stock', g: { contrast: 0.9, saturate: 0.78, tint: '#5f8a7a', blend: 'soft-light', tintOpacity: 0.3 } },
  { id: 'teal-orange', name: 'Teal & orange', category: 'Blockbuster', g: { contrast: 1.18, saturate: 1.2, tint: '#007a8a', blend: 'overlay', tintOpacity: 0.28 } },
  { id: 'desert-epic', name: 'Desert epic', category: 'Blockbuster', g: { contrast: 1.15, saturate: 1.1, sepia: 0.35, tint: '#ff9a3c', blend: 'soft-light', tintOpacity: 0.35 } },
  { id: 'matrix', name: 'Code green', category: 'Blockbuster', g: { contrast: 1.15, saturate: 0.7, hue: 40, tint: '#1aff6a', blend: 'soft-light', tintOpacity: 0.28 } },
  { id: 'arctic', name: 'Arctic steel', category: 'Blockbuster', g: { contrast: 1.12, saturate: 0.6, tint: '#5fa8ff', blend: 'soft-light', tintOpacity: 0.4 } },
  { id: 'bleach', name: 'Bleach bypass', category: 'Blockbuster', g: { contrast: 1.35, saturate: 0.45, brightness: 1.04 } },
  { id: 'noir', name: 'Noir', category: 'Monochrome', g: { grayscale: 1, contrast: 1.45, brightness: 0.95 } },
  { id: 'silver', name: 'Silver gelatin', category: 'Monochrome', g: { grayscale: 1, contrast: 1.1, brightness: 1.05, sepia: 0.08 } },
  { id: 'selenium', name: 'Selenium tone', category: 'Monochrome', g: { grayscale: 1, contrast: 1.2, tint: '#6a4a6a', blend: 'color', tintOpacity: 0.35 } },
  { id: 'cyanotype', name: 'Cyanotype', category: 'Monochrome', g: { grayscale: 1, contrast: 1.1, tint: '#1b4f9c', blend: 'color', tintOpacity: 0.7 } },
  { id: 'sepia', name: 'Sepia', category: 'Vintage', g: { sepia: 0.85, contrast: 1.05, brightness: 1.02 } },
  { id: 'super8', name: 'Super 8', category: 'Vintage', g: { contrast: 1.15, saturate: 1.2, sepia: 0.3, brightness: 1.05, tint: '#ffb347', blend: 'soft-light', tintOpacity: 0.3 } },
  { id: 'faded70', name: 'Faded 70s', category: 'Vintage', g: { contrast: 0.82, saturate: 0.85, sepia: 0.25, brightness: 1.08, tint: '#c76b3d', blend: 'screen', tintOpacity: 0.12 } },
  { id: 'polaroid', name: 'Instant', category: 'Vintage', g: { contrast: 0.9, saturate: 0.9, brightness: 1.1, tint: '#7fd3c4', blend: 'soft-light', tintOpacity: 0.3 } },
  { id: 'vhs', name: 'Home video', category: 'Vintage', g: { contrast: 1.1, saturate: 1.4, hue: -6, brightness: 1.05, tint: '#ff00aa', blend: 'soft-light', tintOpacity: 0.1 } },
  { id: 'neon-noir', name: 'Neon noir', category: 'Stylized', g: { contrast: 1.25, saturate: 1.5, tint: '#ff2d95', blend: 'soft-light', tintOpacity: 0.35 } },
  { id: 'day-night', name: 'Day for night', category: 'Stylized', g: { brightness: 0.62, contrast: 1.2, saturate: 0.55, tint: '#1c3b8a', blend: 'multiply', tintOpacity: 0.55 } },
  { id: 'infrared', name: 'Infrared', category: 'Stylized', g: { hue: 180, saturate: 1.4, contrast: 1.1 } },
  { id: 'pastel', name: 'Dream pastel', category: 'Stylized', g: { brightness: 1.12, contrast: 0.85, saturate: 0.8, tint: '#ffc2e0', blend: 'screen', tintOpacity: 0.2 } },
  { id: 'crimson', name: 'Crimson tide', category: 'Stylized', g: { contrast: 1.2, saturate: 1.1, tint: '#c1121f', blend: 'soft-light', tintOpacity: 0.45 } },
  { id: 'cross', name: 'Cross process', category: 'Stylized', g: { contrast: 1.25, saturate: 1.3, hue: 12, tint: '#d4ff3a', blend: 'soft-light', tintOpacity: 0.25 } },
  { id: 'golden', name: 'Golden hour', category: 'Natural', g: { brightness: 1.05, saturate: 1.15, sepia: 0.2, tint: '#ffb057', blend: 'soft-light', tintOpacity: 0.35 } },
  { id: 'overcast', name: 'Overcast', category: 'Natural', g: { contrast: 0.92, saturate: 0.75, brightness: 1.02, tint: '#9fb3c8', blend: 'soft-light', tintOpacity: 0.25 } },
  { id: 'forest', name: 'Forest', category: 'Natural', g: { contrast: 1.05, saturate: 1.1, hue: 8, tint: '#2f6b3a', blend: 'soft-light', tintOpacity: 0.3 } },
];

const LOOK_BY_ID = new Map(LOOKS.map((l) => [l.id, l]));
export const getLook = (id: string | undefined) => (id ? LOOK_BY_ID.get(id) : undefined);

const mix = (from: number, to: number | undefined, k: number) => from + ((to ?? from) - from) * k;

export function lookStyles(id: string | undefined, amount = 1): { filter?: string; tint?: CSSProperties } {
  const l = getLook(id);
  if (!l) return {};
  const g = l.g;
  const k = Math.min(1, Math.max(0, amount));
  const filter = [
    `brightness(${mix(1, g.brightness, k).toFixed(3)})`,
    `contrast(${mix(1, g.contrast, k).toFixed(3)})`,
    `saturate(${mix(1, g.saturate, k).toFixed(3)})`,
    g.sepia && `sepia(${(g.sepia * k).toFixed(3)})`,
    g.grayscale && `grayscale(${(g.grayscale * k).toFixed(3)})`,
    g.hue && `hue-rotate(${(g.hue * k).toFixed(1)}deg)`,
  ]
    .filter(Boolean)
    .join(' ');
  return { filter, tint: g.tint ? { background: g.tint, mixBlendMode: g.blend, opacity: (g.tintOpacity ?? 0.3) * k } : undefined };
}

export type EffectId = 'grain' | 'vignette' | 'letterbox' | 'chroma' | 'shake' | 'scanlines' | 'leaks' | 'flare' | 'bloom' | 'flicker' | 'dust' | 'tiltshift' | 'halftone' | 'gatewave';

export const EFFECTS: { id: EffectId; name: string; group: 'Film' | 'Lens' | 'Camera' | 'Digital'; desc: string }[] = [
  { id: 'grain', name: 'Film grain', group: 'Film', desc: 'Animated photochemical grain' },
  { id: 'dust', name: 'Dust & scratches', group: 'Film', desc: 'Projector dust, hairs and scratches' },
  { id: 'flicker', name: 'Exposure flicker', group: 'Film', desc: 'Uneven shutter brightness' },
  { id: 'gatewave', name: 'Gate weave', group: 'Film', desc: 'Subtle film transport drift' },
  { id: 'leaks', name: 'Light leaks', group: 'Film', desc: 'Drifting warm leaks, screen blend' },
  { id: 'vignette', name: 'Vignette', group: 'Lens', desc: 'Optical corner falloff' },
  { id: 'chroma', name: 'Chromatic aberration', group: 'Lens', desc: 'Red and cyan fringe split' },
  { id: 'flare', name: 'Anamorphic flare', group: 'Lens', desc: 'Horizontal blue streak' },
  { id: 'bloom', name: 'Bloom', group: 'Lens', desc: 'Highlight glow and halation' },
  { id: 'tiltshift', name: 'Tilt shift', group: 'Lens', desc: 'Miniature focus band' },
  { id: 'letterbox', name: 'Letterbox', group: 'Camera', desc: 'Scope bars over any frame' },
  { id: 'shake', name: 'Camera shake', group: 'Camera', desc: 'Handheld noise, layered sines' },
  { id: 'scanlines', name: 'Scanlines', group: 'Digital', desc: 'CRT raster lines' },
  { id: 'halftone', name: 'Halftone', group: 'Digital', desc: 'Print dot screen' },
];

export const EFFECT_LEVELS = [
  { key: 0.35, label: 'Subtle' },
  { key: 0.65, label: 'Medium' },
  { key: 1, label: 'Strong' },
];

export interface EffectInstance {
  id: EffectId;
  amount: number;
}

const rand = (n: number) => {
  const x = Math.sin(n * 91.345) * 47453.5453;
  return x - Math.floor(x);
};
const GRAIN = `url("data:image/svg+xml;utf8,${encodeURIComponent("<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 0.5 0 0 0 0 0.5 0 0 0 0 0.5 0 0 0 1.2 0'/></filter><rect width='100%' height='100%' filter='url(#n)'/></svg>")}")`;
const DUST = `url("data:image/svg+xml;utf8,${encodeURIComponent(
  `<svg xmlns='http://www.w3.org/2000/svg' width='480' height='480'><g fill='white' fill-opacity='.55'>${Array.from({ length: 7 }, (_, i) => `<circle cx='${(rand(i + 1) * 480).toFixed(0)}' cy='${(rand(i + 31) * 480).toFixed(0)}' r='${(0.3 + rand(i + 61) * 0.7).toFixed(2)}'/>`).join('')}</g><path d='M${(rand(90) * 480).toFixed(0)} ${(rand(91) * 480).toFixed(0)} q6 -4 11 2' stroke='white' stroke-opacity='.4' stroke-width='.5' fill='none'/></svg>`,
)}")`;

export interface EffectRender {
  /** Applied to the picture element (transform/filter). */
  frame: { transform: string[]; filter: string[] };
  overlays: CSSProperties[];
}

/** Composites a stack of effects at time t (seconds). */
export function renderEffects(stack: EffectInstance[] | undefined, t: number): EffectRender {
  const r: EffectRender = { frame: { transform: [], filter: [] }, overlays: [] };
  const f = Math.floor(t * 24);
  for (const e of stack ?? []) {
    const k = e.amount;
    switch (e.id) {
      case 'grain':
        r.overlays.push({ inset: '-160px', backgroundImage: GRAIN, transform: `translate3d(${Math.round(rand(f) * 160)}px, ${Math.round(rand(f + 7) * 160)}px, 0)`, opacity: 0.18 + k * 0.32, mixBlendMode: 'overlay', willChange: 'transform' });
        break;
      case 'vignette':
        r.overlays.push({ background: `radial-gradient(ellipse at center, transparent ${62 - k * 30}%, rgba(0,0,0,${0.45 + k * 0.45}) 100%)` });
        break;
      case 'letterbox':
        r.overlays.push({ background: `linear-gradient(#000 0 ${6 + k * 8}%, transparent ${6 + k * 8}% ${94 - k * 8}%, #000 ${94 - k * 8}%)` });
        break;
      case 'chroma':
        r.frame.filter.push(`drop-shadow(${k * 3}px 0 0 rgba(255,0,60,.55)) drop-shadow(${-k * 3}px 0 0 rgba(0,210,255,.55))`);
        break;
      case 'shake': {
        const s = k * 1.4;
        r.frame.transform.push(`translate(${(Math.sin(t * 13.1) + Math.sin(t * 5.3) * 0.6) * s}%, ${(Math.sin(t * 11.7) + Math.sin(t * 3.9) * 0.5) * s}%) rotate(${Math.sin(t * 4.1) * k * 0.6}deg) scale(${1 + k * 0.05})`);
        break;
      }
      case 'scanlines':
        r.overlays.push({ background: `repeating-linear-gradient(0deg, rgba(0,0,0,${0.2 + k * 0.35}) 0 1px, transparent 1px 3px)`, mixBlendMode: 'multiply' });
        break;
      case 'leaks': {
        const x = Math.sin(t * 0.7) * 15;
        const y = Math.cos(t * 0.5) * 12;
        r.overlays.push({ inset: '-50%', background: `radial-gradient(ellipse 35% 35% at 35% 40%, rgba(255,140,60,${0.55 * k}), transparent), radial-gradient(ellipse 30% 30% at 65% 60%, rgba(255,60,120,${0.35 * k}), transparent)`, transform: `translate3d(${x}%, ${y}%, 0)`, mixBlendMode: 'screen', willChange: 'transform' });
        break;
      }
      case 'flare': {
        r.overlays.push({ background: `radial-gradient(ellipse 70% 2.2% at 50% 45%, rgba(120,190,255,${0.9 * k}), transparent), radial-gradient(ellipse 18% 9% at 50% 45%, rgba(170,215,255,${0.5 * k}), transparent)`, transform: `translate3d(0, ${Math.sin(t * 0.6) * 6}%, 0)`, mixBlendMode: 'screen', willChange: 'transform' });
        break;
      }
      case 'bloom':
        r.frame.filter.push(`brightness(${1 + k * 0.12}) contrast(${1 - k * 0.06})`);
        r.overlays.push({ background: `radial-gradient(ellipse at 40% 35%, rgba(255,240,220,${0.35 * k}), transparent 60%)`, mixBlendMode: 'screen', filter: 'blur(6px)' });
        break;
      case 'flicker': {
        const d = (rand(f) - 0.5) * 0.25 * k;
        r.overlays.push({ background: d > 0 ? '#fff' : '#000', opacity: Math.abs(d), mixBlendMode: d > 0 ? 'soft-light' : 'normal', willChange: 'opacity' });
        break;
      }
      case 'gatewave':
        r.frame.transform.push(`translate(${Math.sin(t * 2.1) * 0.25 * k}%, ${Math.sin(t * 1.3 + 1) * 0.4 * k}%)`);
        break;
      case 'dust': {
        const g = Math.floor(t * 12);
        r.overlays.push({ inset: '-110cqw', backgroundImage: DUST, backgroundSize: '110cqw 110cqw', opacity: 0.5 + k * 0.5, transform: `translate3d(${(rand(g * 5) * 110).toFixed(1)}cqw, ${(rand(g * 3 + 1) * 110).toFixed(1)}cqw, 0)`, willChange: 'transform' });
        r.overlays.push({ left: 0, width: '1.5px', right: 'auto', background: `rgba(255,255,255,${0.35 * k})`, opacity: rand(g) < 0.5 ? 1 : 0, transform: `translate3d(${rand(g + 9) * 100}cqw, 0, 0)`, willChange: 'transform, opacity' });
        break;
      }
      case 'tiltshift':
        r.overlays.push({
          backdropFilter: `blur(${2 + k * 5}px)`,
          WebkitBackdropFilter: `blur(${2 + k * 5}px)`,
          maskImage: 'linear-gradient(#000 0%, transparent 38%, transparent 62%, #000 100%)',
          WebkitMaskImage: 'linear-gradient(#000 0%, transparent 38%, transparent 62%, #000 100%)',
        });
        break;
      case 'halftone':
        r.overlays.push({ backgroundImage: 'radial-gradient(rgba(0,0,0,.55) 30%, transparent 32%)', backgroundSize: `${6 - k * 2}px ${6 - k * 2}px`, mixBlendMode: 'multiply', opacity: 0.4 + k * 0.4 });
        break;
    }
  }
  return r;
}

export interface FxStack {
  id: string;
  name: string;
  desc: string;
  look: string;
  lookAmount: number;
  effects: EffectInstance[];
}

/** Curated finishing bundles: a grade plus an effect stack, like an After Effects animation preset. */
export const STACKS: FxStack[] = [
  { id: 'super8-home', name: 'Super 8 home movie', desc: 'Warm stock, heavy grain, gate weave, dust', look: 'super8', lookAmount: 1, effects: [{ id: 'grain', amount: 1 }, { id: 'gatewave', amount: 1 }, { id: 'dust', amount: 0.65 }, { id: 'vignette', amount: 0.65 }, { id: 'flicker', amount: 0.65 }] },
  { id: 'scope-epic', name: 'Scope blockbuster', desc: 'Teal and orange, letterbox, flare', look: 'teal-orange', lookAmount: 0.8, effects: [{ id: 'letterbox', amount: 0.65 }, { id: 'flare', amount: 0.65 }, { id: 'vignette', amount: 0.35 }, { id: 'grain', amount: 0.35 }] },
  { id: 'noir-1947', name: 'Noir 1947', desc: 'High contrast mono, grain, flicker', look: 'noir', lookAmount: 1, effects: [{ id: 'grain', amount: 0.65 }, { id: 'vignette', amount: 1 }, { id: 'flicker', amount: 0.35 }, { id: 'dust', amount: 0.35 }] },
  { id: 'vhs-tape', name: 'VHS tape', desc: 'Home video color, scanlines, chroma', look: 'vhs', lookAmount: 1, effects: [{ id: 'scanlines', amount: 0.65 }, { id: 'chroma', amount: 1 }, { id: 'shake', amount: 0.35 }, { id: 'grain', amount: 0.35 }] },
  { id: 'neon-city', name: 'Neon city', desc: 'Magenta grade, bloom, anamorphic streak', look: 'neon-noir', lookAmount: 0.85, effects: [{ id: 'bloom', amount: 0.65 }, { id: 'flare', amount: 1 }, { id: 'chroma', amount: 0.35 }] },
  { id: 'documentary', name: 'Documentary handheld', desc: 'Natural grade with operator shake', look: 'overcast', lookAmount: 0.6, effects: [{ id: 'shake', amount: 0.65 }, { id: 'grain', amount: 0.35 }] },
  { id: 'dream', name: 'Dream sequence', desc: 'Pastel lift, bloom, drifting leaks', look: 'pastel', lookAmount: 1, effects: [{ id: 'bloom', amount: 1 }, { id: 'leaks', amount: 0.65 }, { id: 'vignette', amount: 0.35 }] },
  { id: 'horror', name: 'Horror bleach', desc: 'Bleach bypass, flicker, heavy vignette', look: 'bleach', lookAmount: 1, effects: [{ id: 'flicker', amount: 1 }, { id: 'vignette', amount: 1 }, { id: 'grain', amount: 0.65 }, { id: 'shake', amount: 0.35 }] },
  { id: 'miniature', name: 'Miniature world', desc: 'Vivid stock with tilt shift', look: 'ektar', lookAmount: 0.8, effects: [{ id: 'tiltshift', amount: 1 }, { id: 'vignette', amount: 0.35 }] },
  { id: 'desert-road', name: 'Desert road movie', desc: 'Sun-baked grade, letterbox, leaks', look: 'desert-epic', lookAmount: 0.9, effects: [{ id: 'letterbox', amount: 0.65 }, { id: 'leaks', amount: 0.35 }, { id: 'grain', amount: 0.35 }] },
  { id: 'night-ops', name: 'Night ops', desc: 'Day for night with scanlines', look: 'day-night', lookAmount: 1, effects: [{ id: 'scanlines', amount: 0.35 }, { id: 'vignette', amount: 0.65 }, { id: 'grain', amount: 0.65 }] },
  { id: 'zine', name: 'Print zine', desc: 'Faded stock with halftone screen', look: 'faded70', lookAmount: 1, effects: [{ id: 'halftone', amount: 0.65 }, { id: 'grain', amount: 0.35 }] },
];
