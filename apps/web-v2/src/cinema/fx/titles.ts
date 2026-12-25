import type { CSSProperties } from 'react';

export interface FontDef {
  family: string;
  category: 'Sans' | 'Serif' | 'Display' | 'Mono' | 'Script';
  weights: number[];
}

export const FONTS: FontDef[] = [
  { family: 'Inter', category: 'Sans', weights: [400, 700] },
  { family: 'Space Grotesk', category: 'Sans', weights: [400, 700] },
  { family: 'Montserrat', category: 'Sans', weights: [400, 800] },
  { family: 'Sora', category: 'Sans', weights: [400, 700] },
  { family: 'Manrope', category: 'Sans', weights: [400, 800] },
  { family: 'Outfit', category: 'Sans', weights: [300, 700] },
  { family: 'Syne', category: 'Sans', weights: [400, 800] },
  { family: 'Unbounded', category: 'Display', weights: [400, 800] },
  { family: 'Bebas Neue', category: 'Display', weights: [400] },
  { family: 'Anton', category: 'Display', weights: [400] },
  { family: 'Oswald', category: 'Display', weights: [300, 700] },
  { family: 'Archivo Black', category: 'Display', weights: [400] },
  { family: 'Big Shoulders Display', category: 'Display', weights: [400, 900] },
  { family: 'Abril Fatface', category: 'Display', weights: [400] },
  { family: 'Righteous', category: 'Display', weights: [400] },
  { family: 'Monoton', category: 'Display', weights: [400] },
  { family: 'Orbitron', category: 'Display', weights: [400, 900] },
  { family: 'Rubik Mono One', category: 'Display', weights: [400] },
  { family: 'Playfair Display', category: 'Serif', weights: [400, 800] },
  { family: 'Cormorant Garamond', category: 'Serif', weights: [300, 700] },
  { family: 'DM Serif Display', category: 'Serif', weights: [400] },
  { family: 'Instrument Serif', category: 'Serif', weights: [400] },
  { family: 'Fraunces', category: 'Serif', weights: [300, 800] },
  { family: 'Libre Baskerville', category: 'Serif', weights: [400, 700] },
  { family: 'Cinzel', category: 'Serif', weights: [400, 800] },
  { family: 'Bodoni Moda', category: 'Serif', weights: [400, 800] },
  { family: 'IBM Plex Mono', category: 'Mono', weights: [400, 700] },
  { family: 'Space Mono', category: 'Mono', weights: [400, 700] },
  { family: 'Major Mono Display', category: 'Mono', weights: [400] },
  { family: 'JetBrains Mono', category: 'Mono', weights: [400, 700] },
  { family: 'Permanent Marker', category: 'Script', weights: [400] },
  { family: 'Caveat', category: 'Script', weights: [400, 700] },
];

const loaded = new Set<string>();
/** Loads a Google Font on first use; returns immediately if it is already requested. */
export function loadFont(family: string) {
  if (loaded.has(family) || typeof document === 'undefined') return;
  const f = FONTS.find((x) => x.family === family);
  if (!f) return;
  loaded.add(family);
  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = `https://fonts.googleapis.com/css2?family=${encodeURIComponent(f.family).replace(/%20/g, '+')}:wght@${f.weights.join(';')}&display=swap`;
  document.head.appendChild(link);
}

export const fontStack = (family: string) => {
  const f = FONTS.find((x) => x.family === family);
  const fallback = f?.category === 'Serif' ? 'Georgia, serif' : f?.category === 'Mono' ? 'ui-monospace, monospace' : 'Inter, system-ui, sans-serif';
  return `"${family}", ${fallback}`;
};
const heavy = (family: string) => Math.max(...(FONTS.find((x) => x.family === family)?.weights ?? [700]));

export interface Treatment {
  id: string;
  name: string;
  style: (family: string, color: string) => CSSProperties;
  upper?: boolean;
}

export const TREATMENTS: Treatment[] = [
  { id: 'clean', name: 'Clean', style: (f, c) => ({ fontWeight: heavy(f), color: c, textShadow: '0 2px 18px rgba(0,0,0,.45)' }) },
  { id: 'caps', name: 'Wide caps', upper: true, style: (f, c) => ({ fontWeight: heavy(f), color: c, letterSpacing: '0.32em' }) },
  { id: 'outline', name: 'Outline', upper: true, style: (f, c) => ({ fontWeight: heavy(f), color: 'transparent', WebkitTextStroke: `0.04em ${c}` }) },
  { id: 'neon', name: 'Neon', style: (f, c) => ({ fontWeight: heavy(f), color: '#fff', textShadow: `0 0 0.05em #fff, 0 0 0.2em ${c}, 0 0 0.45em ${c}, 0 0 0.9em ${c}` }) },
  { id: 'chrome', name: 'Chrome', upper: true, style: (f) => ({ fontWeight: heavy(f), backgroundImage: 'linear-gradient(180deg,#fff 0%,#c9ced6 45%,#5b616b 52%,#e8ebf0 70%,#8b929c 100%)', WebkitBackgroundClip: 'text', backgroundClip: 'text', color: 'transparent', filter: 'drop-shadow(0 3px 6px rgba(0,0,0,.5))' }) },
  { id: 'sunset', name: 'Gradient', style: (f, c) => ({ fontWeight: heavy(f), backgroundImage: `linear-gradient(100deg, ${c}, #ff7a59 55%, #ffd166)`, WebkitBackgroundClip: 'text', backgroundClip: 'text', color: 'transparent' }) },
  { id: 'long', name: 'Long shadow', upper: true, style: (f, c) => ({ fontWeight: heavy(f), color: c, textShadow: Array.from({ length: 14 }, (_, i) => `${(i + 1) * 0.012}em ${(i + 1) * 0.012}em 0 rgba(0,0,0,${0.5 - i * 0.03})`).join(',') }) },
  { id: 'rgb', name: 'RGB split', upper: true, style: (f, c) => ({ fontWeight: heavy(f), color: c, textShadow: '0.04em 0 0 rgba(255,0,70,.85), -0.04em 0 0 rgba(0,220,255,.85)' }) },
  { id: 'emboss', name: 'Letterpress', style: (f, c) => ({ fontWeight: heavy(f), color: c, textShadow: '0 -1px 0 rgba(0,0,0,.6), 0 1px 0 rgba(255,255,255,.25)', opacity: 0.92 }) },
  { id: 'editorial', name: 'Editorial italic', style: (_f, c) => ({ fontWeight: 400, fontStyle: 'italic', color: c, letterSpacing: '-0.02em' }) },
  { id: 'box', name: 'Highlight box', style: (f, c) => ({ fontWeight: heavy(f), color: '#0b0b0c', background: c, padding: '0.08em 0.3em', boxDecorationBreak: 'clone', WebkitBoxDecorationBreak: 'clone' }) },
  { id: 'bar', name: 'Lower third bar', style: (f, c) => ({ fontWeight: heavy(f), color: '#fff', borderLeft: `0.12em solid ${c}`, paddingLeft: '0.4em', background: 'linear-gradient(90deg, rgba(0,0,0,.7), rgba(0,0,0,0))' }) },
  { id: 'glow', name: 'Soft glow', style: (f, c) => ({ fontWeight: heavy(f), color: c, textShadow: `0 0 0.6em ${c}88, 0 0 1.4em ${c}44` }) },
  { id: 'cut', name: 'Knockout', upper: true, style: (f) => ({ fontWeight: heavy(f), color: '#000', background: '#fff', mixBlendMode: 'screen', padding: '0 0.2em' }) },
];

export type AnimId = 'fade-up' | 'mask' | 'track' | 'blur' | 'pop' | 'stagger' | 'slide' | 'flicker' | 'flip' | 'type' | 'zoom' | 'wave';
export const ANIMS: { id: AnimId; name: string; perChar?: boolean }[] = [
  { id: 'fade-up', name: 'Fade up' },
  { id: 'mask', name: 'Mask reveal' },
  { id: 'track', name: 'Tracking in' },
  { id: 'blur', name: 'Blur in' },
  { id: 'pop', name: 'Spring pop' },
  { id: 'stagger', name: 'Letter cascade', perChar: true },
  { id: 'slide', name: 'Slide in' },
  { id: 'flicker', name: 'Flicker on', perChar: true },
  { id: 'flip', name: '3D flip', perChar: true },
  { id: 'type', name: 'Typewriter', perChar: true },
  { id: 'zoom', name: 'Zoom settle' },
  { id: 'wave', name: 'Wave', perChar: true },
];

const clamp = (v: number) => Math.min(1, Math.max(0, v));
const out = (t: number) => 1 - (1 - t) ** 3;
const spring = (t: number) => (t >= 1 ? 1 : 1 - Math.exp(-6 * t) * Math.cos(10 * t));

/** Style for the whole line (k = 0..1 entrance amount, already including the exit). */
export function lineStyle(anim: AnimId, k: number): CSSProperties {
  const e = out(clamp(k));
  switch (anim) {
    case 'fade-up':
      return { opacity: e, transform: `translateY(${(1 - e) * 0.5}em)` };
    case 'mask':
      return { clipPath: `inset(${(1 - e) * 100}% 0 0 0)`, transform: `translateY(${(1 - e) * 0.3}em)` };
    case 'track':
      return { opacity: e, letterSpacing: `${(1 - e) * 0.6}em`, filter: `blur(${(1 - e) * 6}px)` };
    case 'blur':
      return { opacity: e, filter: `blur(${(1 - e) * 18}px)` };
    case 'pop':
      return { opacity: clamp(k * 3), transform: `scale(${0.6 + spring(clamp(k)) * 0.4})` };
    case 'slide':
      return { opacity: e, transform: `translateX(${(e - 1) * 1.2}em)` };
    case 'zoom':
      return { opacity: e, transform: `scale(${1.5 - e * 0.5})` };
    default:
      return {};
  }
}

/** Style for one character when the animation is per-character. */
export function charStyle(anim: AnimId, k: number, i: number, n: number): CSSProperties {
  const span = 0.55;
  const local = clamp((k - (i / Math.max(1, n)) * (1 - span)) / span);
  const e = out(local);
  switch (anim) {
    case 'stagger':
      return { opacity: e, transform: `translateY(${(1 - e) * 0.6}em) rotate(${(1 - e) * 12}deg)` };
    case 'flicker': {
      const on = local >= 1 || (local > 0 && Math.sin(local * 40 + i * 3) > 0);
      return { opacity: on ? 1 : 0.08 };
    }
    case 'flip':
      return { opacity: e, transform: `perspective(400px) rotateX(${(1 - e) * -90}deg)`, transformOrigin: '50% 100%' };
    case 'type':
      return { opacity: k * n >= i + 1 || k >= 1 ? 1 : 0 };
    case 'wave':
      return { opacity: e, transform: `translateY(${Math.sin(k * 8 - i * 0.6) * 0.08 * (k < 1 ? 1 : 0) + (1 - e) * 0.8}em)` };
    default:
      return {};
  }
}

export type TitlePosition = 'center' | 'lower-third' | 'top' | 'bottom-left' | 'top-left';
export const POSITIONS: { id: TitlePosition; name: string }[] = [
  { id: 'center', name: 'Center' },
  { id: 'lower-third', name: 'Lower third' },
  { id: 'bottom-left', name: 'Bottom left' },
  { id: 'top-left', name: 'Top left' },
  { id: 'top', name: 'Top' },
];

export const TITLE_COLORS = ['#f5f1e8', '#ffffff', '#f2b544', '#2dd4bf', '#ef4444', '#60a5fa', '#a3e635', '#fb7185'];

export interface TitleCard {
  text: string;
  sub: string;
  font: string;
  treatment: string;
  anim: AnimId;
  position: TitlePosition;
  color: string;
  size: number;
}

export const newTitle = (patch: Partial<TitleCard> = {}): TitleCard => ({
  text: 'Title',
  sub: '',
  font: 'Space Grotesk',
  treatment: 'clean',
  anim: 'fade-up',
  position: 'center',
  color: TITLE_COLORS[0],
  size: 7,
  ...patch,
});

/** Entrance/exit amount for a title at time t within a shot of length d. */
export const titleProgress = (t: number, d: number) => {
  const inDur = Math.min(1, d * 0.4);
  const outDur = Math.min(0.5, d * 0.2);
  return clamp(Math.min(t / inDur, (d - t) / outDur, 1));
};

export interface TitleStyleDef {
  id: string;
  font: string;
  treatment: string;
  anim: AnimId;
  name: string;
  search: string;
  category: FontDef['category'];
}

/** Every combination of font, treatment and entrance animation. */
export const TITLE_CATALOG: TitleStyleDef[] = FONTS.flatMap((f) =>
  TREATMENTS.flatMap((t) =>
    ANIMS.map((a) => {
      const name = `${f.family} · ${t.name} · ${a.name}`;
      return { id: `${f.family}|${t.id}|${a.id}`, font: f.family, treatment: t.id, anim: a.id, name, search: `${name} ${f.category}`.toLowerCase(), category: f.category };
    }),
  ),
);
