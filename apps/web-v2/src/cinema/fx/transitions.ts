import type { CSSProperties } from 'react';

export type EaseId = 'linear' | 'smooth' | 'cubic' | 'quart' | 'expo' | 'circ' | 'back' | 'elastic' | 'snap' | 'anticipate';

const c1 = 1.70158;
const c3 = c1 + 1;
export const EASES: Record<EaseId, { label: string; fn: (t: number) => number }> = {
  linear: { label: 'Linear', fn: (t) => t },
  smooth: { label: 'Smooth', fn: (t) => -(Math.cos(Math.PI * t) - 1) / 2 },
  cubic: { label: 'Cubic', fn: (t) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2) },
  quart: { label: 'Quart', fn: (t) => (t < 0.5 ? 8 * t ** 4 : 1 - (-2 * t + 2) ** 4 / 2) },
  expo: { label: 'Expo', fn: (t) => (t <= 0 ? 0 : t >= 1 ? 1 : t < 0.5 ? 2 ** (20 * t - 10) / 2 : (2 - 2 ** (-20 * t + 10)) / 2) },
  circ: { label: 'Circ', fn: (t) => (t < 0.5 ? (1 - Math.sqrt(1 - (2 * t) ** 2)) / 2 : (Math.sqrt(1 - (-2 * t + 2) ** 2) + 1) / 2) },
  back: { label: 'Overshoot', fn: (t) => 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2 },
  elastic: { label: 'Elastic', fn: (t) => (t <= 0 ? 0 : t >= 1 ? 1 : 2 ** (-10 * t) * Math.sin((t * 10 - 0.75) * ((2 * Math.PI) / 3)) + 1) },
  snap: { label: 'Snap', fn: (t) => 1 - (1 - t) ** 5 },
  anticipate: { label: 'Anticipate', fn: (t) => c3 * t ** 3 - c1 * t ** 2 },
};
export const EASE_IDS = Object.keys(EASES) as EaseId[];

type Dir = 'left' | 'right' | 'up' | 'down' | 'up-left' | 'up-right' | 'down-left' | 'down-right';
const DIR4: Dir[] = ['left', 'right', 'up', 'down'];
const DIR8: Dir[] = [...DIR4, 'up-left', 'up-right', 'down-left', 'down-right'];
const VEC: Record<Dir, [number, number]> = {
  left: [-1, 0],
  right: [1, 0],
  up: [0, -1],
  down: [0, 1],
  'up-left': [-1, -1],
  'up-right': [1, -1],
  'down-left': [-1, 1],
  'down-right': [1, 1],
};
const ANGLE: Record<Dir, number> = { up: 0, 'up-right': 45, right: 90, 'down-right': 135, down: 180, 'down-left': 225, left: 270, 'up-left': 315 };
const DIR_LABEL: Record<Dir, string> = { left: 'Left', right: 'Right', up: 'Up', down: 'Down', 'up-left': 'Up left', 'up-right': 'Up right', 'down-left': 'Down left', 'down-right': 'Down right' };

export interface Frame {
  a: CSSProperties;
  b: CSSProperties;
  over?: CSSProperties;
  /** When true the outgoing shot draws above the incoming one. */
  aOnTop?: boolean;
}

interface Variant {
  key: string;
  label: string;
  v?: string | number;
}

interface Family {
  id: string;
  name: string;
  category: string;
  dirs?: Dir[];
  variants: Variant[];
  render: (p: number, raw: number, dir: Dir, v: Variant) => Frame;
}

export interface TransitionDef {
  id: string;
  name: string;
  family: string;
  familyName: string;
  category: string;
  ease: EaseId;
  search: string;
}

const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const bell = (t: number) => Math.sin(Math.PI * clamp(t));
const mask = (img: string): CSSProperties => ({ maskImage: img, WebkitMaskImage: img, maskRepeat: 'no-repeat', WebkitMaskRepeat: 'no-repeat' });
const rand = (n: number) => {
  const x = Math.sin(n * 12.9898) * 43758.5453;
  return x - Math.floor(x);
};
const hidden: CSSProperties = { opacity: 0 };
const ORIGINS: Variant[] = [
  { key: 'center', label: 'Center', v: '50% 50%' },
  { key: 'tl', label: 'Top left', v: '0% 0%' },
  { key: 'tr', label: 'Top right', v: '100% 0%' },
  { key: 'bl', label: 'Bottom left', v: '0% 100%' },
  { key: 'br', label: 'Bottom right', v: '100% 100%' },
];
const COLORS: Record<string, string> = { black: '#000', white: '#fff', crimson: '#c1272d', teal: '#0f766e', amber: '#f59e0b', ocean: '#1d4ed8' };
const LEAKS: Record<string, string> = { warm: '255,140,40', gold: '255,200,90', rose: '255,90,110', teal: '60,220,200', white: '255,255,255', burn: '255,80,0' };

const SHAPES: Record<string, [number, number][]> = {
  diamond: [[0, -1], [1, 0], [0, 1], [-1, 0]],
  triangle: [[0, -1], [0.87, 0.5], [-0.87, 0.5]],
  hexagon: Array.from({ length: 6 }, (_, i) => [Math.cos((i * Math.PI) / 3), Math.sin((i * Math.PI) / 3)] as [number, number]),
  star: Array.from({ length: 10 }, (_, i) => {
    const r = i % 2 ? 0.45 : 1;
    const a = (i * Math.PI) / 5 - Math.PI / 2;
    return [Math.cos(a) * r, Math.sin(a) * r] as [number, number];
  }),
  cross: [[-0.3, -1], [0.3, -1], [0.3, -0.3], [1, -0.3], [1, 0.3], [0.3, 0.3], [0.3, 1], [-0.3, 1], [-0.3, 0.3], [-1, 0.3], [-1, -0.3], [-0.3, -0.3]],
  square: [[-1, -1], [1, -1], [1, 1], [-1, 1]],
};

const polygon = (pts: [number, number][], k: number, rot: number) => {
  const c = Math.cos(rot);
  const s = Math.sin(rot);
  return `polygon(${pts.map(([x, y]) => `${50 + (x * c - y * s) * k * 50}% ${50 + (x * s + y * c) * k * 50}%`).join(',')})`;
};

const FAMILIES: Family[] = [
  {
    id: 'dissolve',
    name: 'Dissolve',
    category: 'Dissolves',
    variants: [
      { key: 'classic', label: 'Classic' },
      { key: 'additive', label: 'Additive' },
      { key: 'film', label: 'Film' },
    ],
    render: (p, raw, _d, v) => ({
      a: v.key === 'additive' ? { filter: `brightness(${1 + bell(raw) * 0.7})` } : {},
      b: { opacity: clamp(p), filter: v.key === 'film' ? `brightness(${1 + (rand(Math.floor(raw * 24)) - 0.5) * 0.35}) contrast(1.08)` : v.key === 'additive' ? `brightness(${1 + bell(raw) * 0.7})` : undefined },
    }),
  },
  {
    id: 'dip',
    name: 'Dip to color',
    category: 'Dissolves',
    variants: Object.keys(COLORS).map((k) => ({ key: k, label: k[0].toUpperCase() + k.slice(1), v: COLORS[k] })),
    render: (p, _r, _d, v) => ({ a: p < 0.5 ? {} : hidden, b: p < 0.5 ? hidden : {}, over: { background: String(v.v), opacity: clamp(1 - Math.abs(p * 2 - 1)) } }),
  },
  {
    id: 'blur',
    name: 'Blur dissolve',
    category: 'Dissolves',
    variants: [
      { key: 'soft', label: 'Soft', v: 8 },
      { key: 'heavy', label: 'Heavy', v: 22 },
    ],
    render: (p, _r, _d, v) => ({ a: { filter: `blur(${clamp(p) * Number(v.v)}px)` }, b: { opacity: clamp(p), filter: `blur(${(1 - clamp(p)) * Number(v.v)}px)` } }),
  },
  {
    id: 'push',
    name: 'Push',
    category: 'Motion',
    dirs: DIR8,
    variants: [
      { key: 'plain', label: 'Plain' },
      { key: 'blur', label: 'Motion blur' },
      { key: 'depth', label: 'Depth' },
    ],
    render: (p, raw, dir, v) => {
      const [dx, dy] = VEC[dir];
      const f = v.key === 'blur' ? `blur(${bell(raw) * 10}px)` : undefined;
      const s = v.key === 'depth' ? `scale(${1 - bell(raw) * 0.12})` : '';
      return {
        a: { transform: `translate(${dx * p * 100}%, ${dy * p * 100}%) ${s}`, filter: f },
        b: { transform: `translate(${dx * (p - 1) * 100}%, ${dy * (p - 1) * 100}%) ${s}`, filter: f },
      };
    },
  },
  {
    id: 'slide',
    name: 'Slide over',
    category: 'Motion',
    dirs: DIR8,
    variants: [
      { key: 'plain', label: 'Plain' },
      { key: 'shadow', label: 'Shadow' },
    ],
    render: (p, _r, dir, v) => {
      const [dx, dy] = VEC[dir];
      return {
        a: { filter: `brightness(${1 - clamp(p) * 0.45})` },
        b: { transform: `translate(${dx * (p - 1) * 100}%, ${dy * (p - 1) * 100}%)`, boxShadow: v.key === 'shadow' ? '0 0 60px 10px rgba(0,0,0,.65)' : undefined },
      };
    },
  },
  {
    id: 'reveal',
    name: 'Slide reveal',
    category: 'Motion',
    dirs: DIR8,
    variants: [
      { key: 'plain', label: 'Plain' },
      { key: 'shadow', label: 'Shadow' },
    ],
    render: (p, _r, dir, v) => {
      const [dx, dy] = VEC[dir];
      return {
        aOnTop: true,
        a: { transform: `translate(${dx * p * 100}%, ${dy * p * 100}%)`, boxShadow: v.key === 'shadow' ? '0 0 60px 10px rgba(0,0,0,.65)' : undefined },
        b: { filter: `brightness(${0.55 + clamp(p) * 0.45})` },
      };
    },
  },
  {
    id: 'whip',
    name: 'Whip pan',
    category: 'Motion',
    dirs: DIR4,
    variants: [
      { key: 'light', label: 'Light', v: 14 },
      { key: 'heavy', label: 'Heavy', v: 32 },
    ],
    render: (p, raw, dir, v) => {
      const [dx, dy] = VEC[dir];
      const b = bell(raw) * Number(v.v);
      const st = dx ? `scaleX(${1 + bell(raw) * 0.3})` : `scaleY(${1 + bell(raw) * 0.3})`;
      return {
        a: { transform: `translate(${dx * p * 100}%, ${dy * p * 100}%) ${st}`, filter: `blur(${b}px)` },
        b: { transform: `translate(${dx * (p - 1) * 100}%, ${dy * (p - 1) * 100}%) ${st}`, filter: `blur(${b}px)` },
      };
    },
  },
  {
    id: 'stretch',
    name: 'Stretch',
    category: 'Motion',
    dirs: DIR4,
    variants: [{ key: 'plain', label: 'Elastic' }],
    render: (p, _r, dir) => {
      const horiz = dir === 'left' || dir === 'right';
      const oa = { left: 'left center', right: 'right center', up: 'center top', down: 'center bottom' }[dir as 'left'];
      const ob = { left: 'right center', right: 'left center', up: 'center bottom', down: 'center top' }[dir as 'left'];
      const k = clamp(p);
      return {
        a: { transformOrigin: oa, transform: horiz ? `scaleX(${1 - k})` : `scaleY(${1 - k})`, opacity: 1 - k * 0.3 },
        b: { transformOrigin: ob, transform: horiz ? `scaleX(${k})` : `scaleY(${k})` },
      };
    },
  },
  {
    id: 'wipe',
    name: 'Wipe',
    category: 'Wipes',
    dirs: DIR8,
    variants: [
      { key: 'hard', label: 'Hard', v: 0.4 },
      { key: 'soft', label: 'Soft', v: 14 },
      { key: 'feather', label: 'Feather', v: 40 },
    ],
    render: (p, _r, dir, v) => {
      const s = Number(v.v);
      const pos = p * (100 + s);
      return { a: {}, b: mask(`linear-gradient(${ANGLE[dir]}deg, #000 ${pos - s}%, transparent ${pos}%)`) };
    },
  },
  {
    id: 'linewipe',
    name: 'Line wipe',
    category: 'Wipes',
    dirs: DIR4,
    variants: ['white', 'amber', 'teal', 'crimson'].map((k) => ({ key: k, label: k[0].toUpperCase() + k.slice(1), v: COLORS[k] })),
    render: (p, _r, dir, v) => {
      const pos = clamp(p, 0, 1) * 102;
      const ang = ANGLE[dir];
      return {
        a: {},
        b: mask(`linear-gradient(${ang}deg, #000 ${pos - 1}%, transparent ${pos - 1}%)`),
        over: { background: `linear-gradient(${ang}deg, transparent ${pos - 1.5}%, ${v.v} ${pos - 1.5}%, ${v.v} ${pos}%, transparent ${pos}%)` },
      };
    },
  },
  {
    id: 'blinds',
    name: 'Blinds',
    category: 'Wipes',
    dirs: DIR4,
    variants: [
      { key: '6', label: '6 slats', v: 6 },
      { key: '12', label: '12 slats', v: 12 },
      { key: '24', label: '24 slats', v: 24 },
    ],
    render: (p, _r, dir, v) => {
      const period = 100 / Number(v.v);
      const w = clamp(p) * period;
      return { a: {}, b: mask(`repeating-linear-gradient(${ANGLE[dir]}deg, #000 0 ${w}%, transparent ${w}% ${period}%)`) };
    },
  },
  {
    id: 'barn',
    name: 'Barn door',
    category: 'Wipes',
    variants: [
      { key: 'h-open', label: 'Horizontal open' },
      { key: 'v-open', label: 'Vertical open' },
      { key: 'h-close', label: 'Horizontal close' },
      { key: 'v-close', label: 'Vertical close' },
    ],
    render: (p, _r, _d, v) => {
      const k = clamp(p) * 50;
      if (v.key === 'h-open') return { a: {}, b: { clipPath: `inset(0 ${50 - k}% 0 ${50 - k}%)` } };
      if (v.key === 'v-open') return { a: {}, b: { clipPath: `inset(${50 - k}% 0 ${50 - k}% 0)` } };
      if (v.key === 'h-close') return { aOnTop: true, a: { clipPath: `inset(0 ${k}% 0 ${k}%)` }, b: {} };
      return { aOnTop: true, a: { clipPath: `inset(${k}% 0 ${k}% 0)` }, b: {} };
    },
  },
  {
    id: 'clock',
    name: 'Clock wipe',
    category: 'Wipes',
    variants: ORIGINS.flatMap((o) => [
      { key: `${o.key}-cw`, label: `${o.label} clockwise`, v: `${o.v}|1` },
      { key: `${o.key}-ccw`, label: `${o.label} counter`, v: `${o.v}|-1` },
    ]),
    render: (p, _r, _d, v) => {
      const [at, sgn] = String(v.v).split('|');
      const deg = clamp(p) * 360;
      return { a: {}, b: mask(sgn === '1' ? `conic-gradient(from 0deg at ${at}, #000 ${deg}deg, transparent ${deg + 0.5}deg)` : `conic-gradient(from 0deg at ${at}, transparent ${360 - deg}deg, #000 ${360 - deg + 0.5}deg)`) };
    },
  },
  {
    id: 'iris',
    name: 'Iris',
    category: 'Shapes',
    variants: [...ORIGINS, { key: 'top', label: 'Top', v: '50% 0%' }, { key: 'bottom', label: 'Bottom', v: '50% 100%' }].flatMap((o) => [
      { key: `${o.key}-hard`, label: `${o.label}`, v: `${o.v}|0.5` },
      { key: `${o.key}-soft`, label: `${o.label} soft`, v: `${o.v}|18` },
    ]),
    render: (p, _r, _d, v) => {
      const [at, s] = String(v.v).split('|');
      const r = p * (100 + Number(s));
      return { a: {}, b: mask(`radial-gradient(circle at ${at}, #000 ${r - Number(s)}%, transparent ${r}%)`) };
    },
  },
  {
    id: 'shape',
    name: 'Shape reveal',
    category: 'Shapes',
    variants: Object.keys(SHAPES).flatMap((k) => [
      { key: k, label: k[0].toUpperCase() + k.slice(1) },
      { key: `${k}-spin`, label: `${k[0].toUpperCase() + k.slice(1)} spin` },
    ]),
    render: (p, _r, _d, v) => {
      const [shape, spin] = v.key.split('-');
      return { a: {}, b: { clipPath: polygon(SHAPES[shape], Math.max(0, p) * 2.6, spin ? (1 - p) * Math.PI : 0) } };
    },
  },
  {
    id: 'ink',
    name: 'Ink bloom',
    category: 'Organic',
    variants: Array.from({ length: 6 }, (_, i) => i).flatMap((i) => [
      { key: `s${i}`, label: `Pattern ${i + 1}`, v: `${i}|4` },
      { key: `s${i}-soft`, label: `Pattern ${i + 1} soft`, v: `${i}|22` },
    ]),
    render: (p, _r, _d, v) => {
      const [seed, s] = String(v.v).split('|').map(Number);
      const layers = Array.from({ length: 5 }, (_, i) => {
        const x = rand(seed * 11 + i) * 100;
        const y = rand(seed * 7 + i * 3) * 100;
        const r = clamp(p * 1.2 - i * 0.05) * (90 + rand(i + seed) * 40);
        return `radial-gradient(circle at ${x}% ${y}%, #000 ${Math.max(0, r - s)}%, transparent ${r}%)`;
      });
      return { a: {}, b: { ...mask(layers.join(',')), opacity: p > 0.98 ? 1 : undefined } };
    },
  },
  {
    id: 'leak',
    name: 'Light leak',
    category: 'Light',
    variants: Object.keys(LEAKS).flatMap((c) =>
      [
        { k: 'left', at: '0% 40%' },
        { k: 'right', at: '100% 50%' },
        { k: 'center', at: '50% 50%' },
      ].map((o) => ({ key: `${c}-${o.k}`, label: `${c[0].toUpperCase() + c.slice(1)} ${o.k}`, v: `${LEAKS[c]}|${o.at}` })),
    ),
    render: (p, raw, _d, v) => {
      const [rgb, at] = String(v.v).split('|');
      const b = bell(raw);
      return {
        a: { filter: `brightness(${1 + b * 0.5})` },
        b: { opacity: clamp((p - 0.3) / 0.4), filter: `brightness(${1 + b * 0.5})` },
        over: { background: `radial-gradient(ellipse at ${at}, rgba(${rgb},${b}) 0%, rgba(${rgb},${b * 0.5}) 35%, transparent 75%)`, mixBlendMode: 'screen' },
      };
    },
  },
  {
    id: 'flash',
    name: 'Flash',
    category: 'Light',
    variants: [
      { key: 'white', label: 'White', v: '#fff' },
      { key: 'warm', label: 'Warm', v: '#ffd9a0' },
      { key: 'cool', label: 'Cool', v: '#bfe6ff' },
    ],
    render: (p, raw, _d, v) => ({ a: p < 0.5 ? {} : hidden, b: p < 0.5 ? hidden : {}, over: { background: String(v.v), opacity: bell(raw) ** 2 } }),
  },
  {
    id: 'zoom',
    name: 'Zoom',
    category: 'Camera',
    variants: ORIGINS.flatMap((o) => [
      { key: `${o.key}-in`, label: `In ${o.label.toLowerCase()}`, v: `${o.v}|in` },
      { key: `${o.key}-out`, label: `Out ${o.label.toLowerCase()}`, v: `${o.v}|out` },
      { key: `${o.key}-blur`, label: `Blur ${o.label.toLowerCase()}`, v: `${o.v}|blur` },
      { key: `${o.key}-twist`, label: `Twist ${o.label.toLowerCase()}`, v: `${o.v}|twist` },
    ]),
    render: (p, raw, _d, v) => {
      const [origin, mode] = String(v.v).split('|');
      const k = clamp(p);
      const blur = mode === 'blur' ? `blur(${bell(raw) * 16}px)` : undefined;
      const rot = mode === 'twist' ? 45 : 0;
      if (mode === 'out')
        return { a: { transformOrigin: origin, transform: `scale(${1 - k * 0.6})`, opacity: 1 - k }, b: { transformOrigin: origin, transform: `scale(${1.6 - k * 0.6})`, opacity: k } };
      return {
        a: { transformOrigin: origin, transform: `scale(${1 + k * 2}) rotate(${k * rot}deg)`, opacity: 1 - k, filter: blur },
        b: { transformOrigin: origin, transform: `scale(${0.4 + k * 0.6}) rotate(${(k - 1) * rot}deg)`, opacity: k, filter: blur },
      };
    },
  },
  {
    id: 'spin',
    name: 'Spin',
    category: 'Camera',
    variants: [
      { key: 'cw', label: 'Clockwise', v: '1|1' },
      { key: 'ccw', label: 'Counter', v: '-1|1' },
      { key: 'cw-flat', label: 'Clockwise flat', v: '1|0' },
      { key: 'ccw-flat', label: 'Counter flat', v: '-1|0' },
    ],
    render: (p, _r, _d, v) => {
      const [sgn, zoom] = String(v.v).split('|').map(Number);
      const k = clamp(p);
      return {
        a: { transform: `rotate(${sgn * p * 180}deg) scale(${1 - k * 0.5 * zoom})`, opacity: 1 - k },
        b: { transform: `rotate(${sgn * (p - 1) * 180}deg) scale(${1 - (1 - k) * 0.5 * zoom})`, opacity: k },
      };
    },
  },
  {
    id: 'flip',
    name: '3D flip',
    category: '3D',
    variants: [
      { key: 'h', label: 'Horizontal', v: 'Y' },
      { key: 'v', label: 'Vertical', v: 'X' },
    ],
    render: (p, _r, _d, v) => {
      const ax = String(v.v);
      return p < 0.5
        ? { a: { transform: `perspective(1200px) rotate${ax}(${p * 180}deg)`, filter: `brightness(${1 - p})` }, b: hidden }
        : { a: hidden, b: { transform: `perspective(1200px) rotate${ax}(${(p - 1) * 180}deg)`, filter: `brightness(${p})` } };
    },
  },
  {
    id: 'cube',
    name: '3D cube',
    category: '3D',
    dirs: DIR4,
    variants: [{ key: 'plain', label: 'Cube' }],
    render: (p, _r, dir) => {
      const k = clamp(p);
      const horiz = dir === 'left' || dir === 'right';
      const s = dir === 'left' || dir === 'up' ? 1 : -1;
      const ax = horiz ? 'Y' : 'X';
      const [oa, ob] = horiz ? (s > 0 ? ['right center', 'left center'] : ['left center', 'right center']) : s > 0 ? ['center bottom', 'center top'] : ['center top', 'center bottom'];
      const tr = horiz ? `translateX(${-s * k * 100}%)` : `translateY(${-s * k * 100}%)`;
      const tb = horiz ? `translateX(${s * (1 - k) * 100}%)` : `translateY(${s * (1 - k) * 100}%)`;
      const sign = horiz ? 1 : -1;
      return {
        a: { transformOrigin: oa, transform: `perspective(1400px) ${tr} rotate${ax}(${-s * sign * k * 90}deg)`, filter: `brightness(${1 - k * 0.6})` },
        b: { transformOrigin: ob, transform: `perspective(1400px) ${tb} rotate${ax}(${s * sign * (1 - k) * 90}deg)`, filter: `brightness(${0.4 + k * 0.6})` },
      };
    },
  },
  {
    id: 'glitch',
    name: 'Glitch',
    category: 'Digital',
    variants: [
      { key: 'slices', label: 'Slices' },
      { key: 'rgb', label: 'RGB split' },
      { key: 'blocks', label: 'Blocks' },
      { key: 'strobe', label: 'Strobe' },
    ],
    render: (p, raw, _d, v) => {
      const step = Math.floor(raw * 18);
      const j = (rand(step) - 0.5) * 2;
      const b = bell(raw);
      const rgb = `drop-shadow(${b * 10}px 0 0 rgba(255,0,60,.75)) drop-shadow(${-b * 10}px 0 0 rgba(0,220,255,.75))`;
      if (v.key === 'rgb') return { a: { filter: rgb, transform: `translateX(${j * b * 3}%)` }, b: { opacity: raw > 0.5 ? 1 : 0, filter: rgb, transform: `translateX(${-j * b * 3}%)` } };
      if (v.key === 'strobe') return { a: step % 2 ? hidden : {}, b: step % 2 || raw > 0.85 ? { filter: `contrast(${1 + b})` } : hidden };
      const top = rand(step + 1) * 80;
      const h = 6 + rand(step + 2) * 30;
      const band = v.key === 'blocks' ? `inset(${top}% ${rand(step + 3) * 50}% ${Math.max(0, 100 - top - h)}% ${rand(step + 4) * 40}%)` : `inset(${top}% 0 ${Math.max(0, 100 - top - h)}% 0)`;
      return {
        a: { filter: `hue-rotate(${j * b * 90}deg)` },
        b: raw > 0.7 ? { filter: `hue-rotate(${(1 - raw) * 200}deg)` } : { clipPath: band, transform: `translateX(${j * 8}%)`, filter: rgb },
      };
    },
  },
  {
    id: 'shutter',
    name: 'Shutter',
    category: 'Camera',
    variants: [
      { key: 'h', label: 'Horizontal', v: 180 },
      { key: 'v', label: 'Vertical', v: 90 },
      { key: 'd', label: 'Diagonal', v: 135 },
    ],
    render: (p, _r, _d, v) => {
      const c = 50 * clamp(1 - Math.abs(p * 2 - 1));
      return { a: p < 0.5 ? {} : hidden, b: p < 0.5 ? hidden : {}, over: { background: `linear-gradient(${v.v}deg, #000 0 ${c}%, transparent ${c}% ${100 - c}%, #000 ${100 - c}% 100%)` } };
    },
  },
];

const FAMILY_BY_ID = new Map(FAMILIES.map((f) => [f.id, f]));

function buildCatalog(): TransitionDef[] {
  const out: TransitionDef[] = [];
  for (const f of FAMILIES) {
    for (const dir of f.dirs ?? [null]) {
      for (const v of f.variants) {
        for (const e of EASE_IDS) {
          const parts = [f.name, dir && DIR_LABEL[dir], f.variants.length > 1 && v.label].filter(Boolean).join(' · ');
          const name = `${parts} · ${EASES[e].label}`;
          out.push({ id: [f.id, dir ?? '_', v.key, e].join('.'), name, family: f.id, familyName: f.name, category: f.category, ease: e, search: `${name} ${f.category}`.toLowerCase() });
        }
      }
    }
  }
  return out;
}

export const TRANSITIONS_CATALOG = buildCatalog();
const BY_ID = new Map(TRANSITIONS_CATALOG.map((t) => [t.id, t]));
export const getTransition = (id: string | undefined) => (id ? BY_ID.get(id) : undefined);

export const TRANSITION_FAMILIES = FAMILIES.map((f) => ({ id: f.id, name: f.name, category: f.category, count: TRANSITIONS_CATALOG.filter((t) => t.family === f.id).length }));
export const TRANSITION_CATEGORIES = [...new Set(FAMILIES.map((f) => f.category))];

/** Styles for both shots at progress t (0..1) through the transition. */
export function transitionFrame(id: string, t: number): Frame {
  const [fid, dir, vkey, ease] = id.split('.');
  const f = FAMILY_BY_ID.get(fid);
  const v = f?.variants.find((x) => x.key === vkey);
  if (!f || !v) return { a: t < 0.5 ? {} : hidden, b: t < 0.5 ? hidden : {} };
  const raw = clamp(t);
  const p = (EASES[ease as EaseId] ?? EASES.smooth).fn(raw);
  return f.render(p, raw, (dir === '_' ? 'right' : dir) as Dir, v);
}

const LEGACY: Record<string, string> = { Dissolve: 'dissolve._.classic.smooth', Fade: 'dip._.black.smooth' };
/** Resolves a shot's outgoing transition, falling back to the basic transition picked in the shot list. */
export const resolveTransition = (fxId: string | undefined, legacy: string) => (fxId && BY_ID.has(fxId) ? fxId : LEGACY[legacy]);
