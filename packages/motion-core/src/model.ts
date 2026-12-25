import { cubicBezier, type Bezier } from './math';

export type PresetId =
  | 'katana'
  | 'kinetic'
  | 'speedlines'
  | 'aura'
  | 'spring'
  | 'disintegrate'
  | 'glitch'
  | 'typewriter'
  | 'scramble'
  | 'wave'
  | 'slam'
  | 'mask'
  | 'orbit'
  | 'neon'
  | 'echo'
  | 'stroke';
export type PresetGroup = 'Cut & impact' | 'Reveal' | 'Rhythm' | 'Atmosphere' | 'Particles';
export const PRESET_GROUPS: PresetGroup[] = ['Cut & impact', 'Reveal', 'Rhythm', 'Atmosphere', 'Particles'];
export const ASPECTS: Aspect[] = ['9:16', '16:9', '1:1'];
export const FPS_OPTIONS = [24, 30, 60] as const;
export type LayerId = 'title' | 'subtitle' | 'camera';
export type Aspect = '16:9' | '9:16' | '1:1';

export interface Keyframe {
  id: string;
  t: number;
  v: number;
  ease: Bezier;
}
export interface Track {
  value: number;
  keys: Keyframe[];
}
export interface Layer {
  id: LayerId;
  name: string;
  visible: boolean;
  blend: GlobalCompositeOperation;
  props: Record<string, Track>;
}
export interface Comp {
  title: string;
  subtitle: string;
  preset: PresetId;
  params: Record<string, number>;
  duration: number;
  fps: number;
  aspect: Aspect;
  palette: { bg: string; ink: string; accent: string };
  effects: { chromatic: number; grain: number; vignette: number; letterbox: number };
  layers: Layer[];
}

export interface PropDef {
  key: string;
  label: string;
  min: number;
  max: number;
  step: number;
  unit?: string;
}

export const PROP_DEFS: Record<LayerId, PropDef[]> = {
  title: [
    { key: 'x', label: 'Position X', min: -1600, max: 1600, step: 1, unit: 'px' },
    { key: 'y', label: 'Position Y', min: -900, max: 900, step: 1, unit: 'px' },
    { key: 'scale', label: 'Scale', min: 0.1, max: 4, step: 0.01 },
    { key: 'rotation', label: 'Rotation', min: -180, max: 180, step: 0.1, unit: '°' },
    { key: 'opacity', label: 'Opacity', min: 0, max: 1, step: 0.01 },
    { key: 'weight', label: 'Font weight', min: 300, max: 700, step: 1 },
    { key: 'tracking', label: 'Tracking', min: -0.15, max: 0.6, step: 0.005, unit: 'em' },
    { key: 'fx', label: 'Effect amount', min: 0, max: 1, step: 0.01 },
  ],
  subtitle: [
    { key: 'y', label: 'Offset Y', min: -600, max: 600, step: 1, unit: 'px' },
    { key: 'opacity', label: 'Opacity', min: 0, max: 1, step: 0.01 },
    { key: 'tracking', label: 'Tracking', min: 0, max: 1, step: 0.01, unit: 'em' },
  ],
  camera: [
    { key: 'zoom', label: 'Zoom', min: 0.3, max: 3, step: 0.01 },
    { key: 'rotation', label: 'Roll', min: -45, max: 45, step: 0.1, unit: '°' },
    { key: 'tilt', label: 'Tilt X', min: -70, max: 70, step: 0.1, unit: '°' },
    { key: 'shake', label: 'Handheld', min: 0, max: 40, step: 0.5, unit: 'px' },
  ],
};

export interface ParamDef extends PropDef {
  hint: string;
}

export interface PresetDef {
  id: PresetId;
  name: string;
  group: PresetGroup;
  tagline: string;
  params: ParamDef[];
  keys: Partial<Record<LayerId, Record<string, [number, number, Bezier?][]>>>;
}

const OUT: Bezier = [0.16, 1, 0.3, 1];
const IN: Bezier = [0.7, 0, 0.84, 0];

export const PRESETS: PresetDef[] = [
  {
    id: 'katana',
    name: 'KatanaSlice',
    group: 'Cut & impact',
    tagline: 'Directional cut that splits the type and seals it',
    params: [
      { key: 'angle', label: 'Cut angle', min: -70, max: 70, step: 1, unit: '°', hint: 'Direction of the slicing plane' },
      { key: 'gap', label: 'Separation', min: 0, max: 600, step: 1, unit: 'px', hint: 'Distance × effect amount along the cut' },
      { key: 'flash', label: 'Blade flash', min: 0, max: 1, step: 0.01, hint: 'Peak alpha of the blade, 4·fx·(1−fx)' },
    ],
    keys: {
      title: { fx: [[0, 1, OUT], [0.9, 0]], opacity: [[0, 0, OUT], [0.2, 1]], weight: [[0, 700, OUT], [1.6, 560]] },
      subtitle: { opacity: [[0.7, 0, OUT], [1.3, 1]] },
      camera: { zoom: [[0, 1.08, OUT], [3, 1]] },
    },
  },
  {
    id: 'kinetic',
    name: 'KineticWords',
    group: 'Rhythm',
    tagline: 'Rhythm-driven editorial word stack',
    params: [
      { key: 'bpm', label: 'Tempo', min: 60, max: 180, step: 1, unit: 'bpm', hint: 'Words enter on every beat' },
      { key: 'punch', label: 'Punch', min: 0, max: 1.5, step: 0.01, hint: 'Overshoot of each word’s spring pop' },
      { key: 'swing', label: 'Weight swing', min: 0, max: 400, step: 1, hint: 'Weight added at each beat, decays e^(−6φ)' },
    ],
    keys: { title: { fx: [[0, 1]] }, subtitle: { opacity: [[2, 0, OUT], [2.6, 1]] } },
  },
  {
    id: 'speedlines',
    name: 'SpeedLinesHit',
    group: 'Cut & impact',
    tagline: 'Accelerating entrance with impact shake',
    params: [
      { key: 'lines', label: 'Line count', min: 0, max: 220, step: 1, hint: 'Number of seeded streaks' },
      { key: 'speed', label: 'Line velocity', min: 200, max: 8000, step: 10, unit: 'px/s', hint: 'Horizontal streak velocity' },
      { key: 'impact', label: 'Impact time', min: 0, max: 6, step: 0.01, unit: 's', hint: 'When shake and flash fire' },
      { key: 'shake', label: 'Shake', min: 0, max: 80, step: 1, unit: 'px', hint: 'A·e^(−8t)·sin(2π·18t)' },
    ],
    keys: {
      title: { x: [[0, -2200, IN], [0.6, 0]], fx: [[0, 1], [0.6, 1, OUT], [1.6, 0.15]], scale: [[0.6, 1.12, OUT], [1.2, 1]] },
      subtitle: { opacity: [[0.8, 0, OUT], [1.3, 1]] },
    },
  },
  {
    id: 'aura',
    name: 'AuraTitle',
    group: 'Atmosphere',
    tagline: 'Atmospheric glow with per-letter focus pull',
    params: [
      { key: 'glow', label: 'Glow radius', min: 0, max: 120, step: 1, unit: 'px', hint: 'Bloom radius × effect amount' },
      { key: 'drift', label: 'Atmosphere drift', min: 0, max: 1.5, step: 0.01, hint: 'Perlin noise z-velocity' },
      { key: 'stagger', label: 'Letter stagger', min: 0, max: 0.4, step: 0.005, unit: 's', hint: 'Delay between letters' },
    ],
    keys: {
      title: { fx: [[0, 0, OUT], [2.4, 1]], tracking: [[0, 0.35, OUT], [3.5, 0.08]], weight: [[0, 300, OUT], [3, 520]] },
      subtitle: { opacity: [[1.6, 0, OUT], [2.4, 1]] },
      camera: { zoom: [[0, 0.94], [5, 1.04]] },
    },
  },
  {
    id: 'spring',
    name: 'Per-letter Spring',
    group: 'Rhythm',
    tagline: 'Damped harmonic oscillator on every glyph',
    params: [
      { key: 'stiffness', label: 'Stiffness k', min: 10, max: 600, step: 1, hint: 'ω₀ = √(k/m)' },
      { key: 'damping', label: 'Damping c', min: 0.5, max: 60, step: 0.1, hint: 'ζ = c / 2√(km)' },
      { key: 'mass', label: 'Mass m', min: 0.1, max: 5, step: 0.01, hint: 'Inertia of each glyph' },
      { key: 'stagger', label: 'Stagger', min: 0, max: 0.25, step: 0.005, unit: 's', hint: 'Delay between letters' },
      { key: 'drop', label: 'Drop distance', min: 0, max: 900, step: 1, unit: 'px', hint: 'Initial displacement × effect amount' },
    ],
    keys: { title: { fx: [[0, 1]] }, subtitle: { opacity: [[1, 0, OUT], [1.6, 1]] }, camera: { tilt: [[0, 28, OUT], [2.2, 0]] } },
  },
  {
    id: 'disintegrate',
    name: 'Particle Disintegration',
    group: 'Particles',
    tagline: 'Type sampled into particles and carried by noise',
    params: [
      { key: 'density', label: 'Sample step', min: 2, max: 10, step: 1, unit: 'px', hint: 'Lower = more particles' },
      { key: 'start', label: 'Start time', min: 0, max: 6, step: 0.01, unit: 's', hint: 'When the sweep begins' },
      { key: 'wind', label: 'Wind', min: 0, max: 2000, step: 10, unit: 'px/s²', hint: '½·a·t² drift to the right' },
      { key: 'turbulence', label: 'Turbulence', min: 0, max: 600, step: 1, unit: 'px', hint: 'Perlin displacement amplitude' },
      { key: 'sweep', label: 'Sweep', min: 0, max: 3, step: 0.01, unit: 's', hint: 'Left-to-right delay across the word' },
    ],
    keys: { title: { opacity: [[0, 0, OUT], [0.6, 1]], fx: [[0, 1]] }, subtitle: { opacity: [[0.3, 0, OUT], [0.9, 1], [1.6, 1, OUT], [2.4, 0]] } },
  },
  {
    id: 'glitch',
    name: 'GlitchCut',
    group: 'Cut & impact',
    tagline: 'Sliced RGB displacement that settles, with idle bursts',
    params: [
      { key: 'intensity', label: 'Intensity', min: 0, max: 1, step: 0.01, hint: 'Max slice offset × effect amount' },
      { key: 'slices', label: 'Slices', min: 2, max: 40, step: 1, hint: 'Horizontal bands cut through the type' },
      { key: 'rate', label: 'Rate', min: 1, max: 30, step: 1, unit: 'Hz', hint: 'How often the slice pattern changes' },
      { key: 'settle', label: 'Settle', min: 0, max: 8, step: 0.05, unit: 's', hint: 'Time until the glitch calms down' },
    ],
    keys: { title: { opacity: [[0, 0], [0.08, 1]] }, subtitle: { opacity: [[1.2, 0, OUT], [1.8, 1]] }, camera: { zoom: [[0, 1.06, OUT], [2.4, 1]] } },
  },
  {
    id: 'typewriter',
    name: 'Typewriter',
    group: 'Reveal',
    tagline: 'Character-by-character with a blinking caret',
    params: [
      { key: 'cps', label: 'Speed', min: 2, max: 40, step: 1, unit: 'chr/s', hint: 'Characters typed per second' },
      { key: 'blink', label: 'Caret blink', min: 0, max: 4, step: 0.1, unit: 'Hz', hint: '0 keeps the caret solid' },
      { key: 'jitter', label: 'Jitter', min: 0, max: 12, step: 0.1, unit: 'px', hint: 'Seeded offset per letter for a mechanical feel' },
    ],
    keys: { subtitle: { opacity: [[1.4, 0, OUT], [2, 1]] } },
  },
  {
    id: 'scramble',
    name: 'DecodeScramble',
    group: 'Reveal',
    tagline: 'Random glyphs resolve into the word, left to right',
    params: [
      { key: 'resolve', label: 'Resolve time', min: 0.2, max: 6, step: 0.05, unit: 's', hint: 'When the last letter locks' },
      { key: 'stagger', label: 'Stagger', min: 0, max: 0.3, step: 0.005, unit: 's', hint: 'Extra delay per letter' },
      { key: 'rate', label: 'Shuffle rate', min: 4, max: 40, step: 1, unit: 'Hz', hint: 'Random glyph changes per second' },
    ],
    keys: { subtitle: { opacity: [[1.6, 0, OUT], [2.2, 1]] }, camera: { zoom: [[0, 0.97], [4, 1.02]] } },
  },
  {
    id: 'wave',
    name: 'SineWave',
    group: 'Rhythm',
    tagline: 'Letters ride a travelling sine with tilt',
    params: [
      { key: 'amp', label: 'Amplitude', min: 0, max: 300, step: 1, unit: 'px', hint: 'y = A·sin(2π(f·t − i·φ))' },
      { key: 'freq', label: 'Frequency', min: 0, max: 4, step: 0.01, unit: 'Hz', hint: 'Wave cycles per second' },
      { key: 'phase', label: 'Phase step', min: 0, max: 1.5, step: 0.01, hint: 'Offset between neighbouring letters' },
      { key: 'tilt', label: 'Tilt', min: 0, max: 40, step: 0.5, unit: '°', hint: 'Rotation following the slope' },
    ],
    keys: { title: { fx: [[0, 0, OUT], [1.2, 1]] }, subtitle: { opacity: [[1, 0, OUT], [1.6, 1]] } },
  },
  {
    id: 'slam',
    name: 'ImpactSlam',
    group: 'Cut & impact',
    tagline: 'Drops in from huge scale with shockwave and shake',
    params: [
      { key: 'from', label: 'Start scale', min: 1, max: 10, step: 0.1, hint: 'Scale before impact' },
      { key: 'impact', label: 'Impact time', min: 0.1, max: 4, step: 0.01, unit: 's', hint: 'Moment of contact' },
      { key: 'ring', label: 'Shockwave', min: 0, max: 1, step: 0.01, hint: 'Ring opacity' },
      { key: 'shake', label: 'Shake', min: 0, max: 80, step: 1, unit: 'px', hint: 'A·e^(−7t)·sin(2π·16t)' },
    ],
    keys: { subtitle: { opacity: [[0.9, 0, OUT], [1.4, 1]] }, camera: { zoom: [[0.4, 1], [0.45, 1.05, OUT], [1.6, 1]] } },
  },
  {
    id: 'mask',
    name: 'MaskReveal',
    group: 'Reveal',
    tagline: 'Letters rise through a hard mask with an underline wipe',
    params: [
      { key: 'stagger', label: 'Stagger', min: 0, max: 0.3, step: 0.005, unit: 's', hint: 'Delay between letters' },
      { key: 'rise', label: 'Rise time', min: 0.1, max: 2, step: 0.01, unit: 's', hint: 'Duration of each letter rise' },
      { key: 'overshoot', label: 'Overshoot', min: 0, max: 2, step: 0.01, hint: 'Back-ease overshoot amount' },
    ],
    keys: { subtitle: { opacity: [[1, 0, OUT], [1.6, 1]] } },
  },
  {
    id: 'orbit',
    name: 'OrbitCollapse',
    group: 'Atmosphere',
    tagline: 'Letters orbit in 3D, then collapse into the word',
    params: [
      { key: 'radius', label: 'Radius', min: 0, max: 1200, step: 1, unit: 'px', hint: 'Orbit radius × effect amount' },
      { key: 'spin', label: 'Spin', min: 0, max: 4, step: 0.05, unit: 'turns', hint: 'Extra turns before landing' },
      { key: 'collapse', label: 'Collapse time', min: 0.3, max: 6, step: 0.05, unit: 's', hint: 'When letters land' },
    ],
    keys: { subtitle: { opacity: [[2.2, 0, OUT], [2.8, 1]] }, camera: { tilt: [[0, 18, OUT], [2.6, 0]] } },
  },
  {
    id: 'neon',
    name: 'NeonFlicker',
    group: 'Atmosphere',
    tagline: 'Tubes ignite one by one with real flicker',
    params: [
      { key: 'glow', label: 'Glow', min: 0, max: 100, step: 1, unit: 'px', hint: 'Bloom radius' },
      { key: 'flicker', label: 'Flicker', min: 0, max: 1, step: 0.01, hint: 'Chance of brief outages after ignition' },
      { key: 'on', label: 'Ignition spread', min: 0, max: 4, step: 0.05, unit: 's', hint: 'Window in which letters ignite' },
    ],
    keys: { subtitle: { opacity: [[1.8, 0, OUT], [2.4, 1]] } },
  },
  {
    id: 'echo',
    name: 'EchoTunnel',
    group: 'Atmosphere',
    tagline: 'Outlined copies stream outward in a looping tunnel',
    params: [
      { key: 'copies', label: 'Copies', min: 1, max: 14, step: 1, hint: 'Number of outline echoes' },
      { key: 'spread', label: 'Spread', min: 0, max: 600, step: 1, hint: 'How far echoes expand' },
      { key: 'decay', label: 'Strength', min: 0.1, max: 1, step: 0.01, hint: 'Echo opacity' },
    ],
    keys: { subtitle: { opacity: [[0.8, 0, OUT], [1.4, 1]] } },
  },
  {
    id: 'stroke',
    name: 'StrokeDraw',
    group: 'Reveal',
    tagline: 'Outlines draw on like a pen, then fill',
    params: [
      { key: 'draw', label: 'Draw time', min: 0.3, max: 6, step: 0.05, unit: 's', hint: 'Time to trace each outline' },
      { key: 'width', label: 'Stroke width', min: 1, max: 14, step: 0.5, unit: 'px', hint: 'Pen thickness' },
      { key: 'fill', label: 'Fill delay', min: 0, max: 4, step: 0.05, unit: 's', hint: 'Pause after drawing before fill' },
    ],
    keys: { subtitle: { opacity: [[2, 0, OUT], [2.6, 1]] } },
  },
];

export const presetById = (id: PresetId) => PRESETS.find((p) => p.id === id)!;

export const DEFAULT_PARAMS: Record<PresetId, Record<string, number>> = {
  katana: { angle: -18, gap: 260, flash: 0.85 },
  kinetic: { bpm: 120, punch: 0.7, swing: 280 },
  speedlines: { lines: 90, speed: 3200, impact: 0.6, shake: 28 },
  aura: { glow: 48, drift: 0.35, stagger: 0.07 },
  spring: { stiffness: 180, damping: 9, mass: 1, stagger: 0.045, drop: 320 },
  disintegrate: { density: 4, start: 1.6, wind: 700, turbulence: 180, sweep: 1.2 },
  glitch: { intensity: 0.7, slices: 14, rate: 12, settle: 1.6 },
  typewriter: { cps: 12, blink: 1.6, jitter: 2 },
  scramble: { resolve: 1.4, stagger: 0.02, rate: 18 },
  wave: { amp: 70, freq: 0.8, phase: 0.6, tilt: 10 },
  slam: { from: 5, impact: 0.45, ring: 0.8, shake: 34 },
  mask: { stagger: 0.05, rise: 0.7, overshoot: 0.8 },
  orbit: { radius: 520, spin: 1, collapse: 2.2 },
  neon: { glow: 46, flicker: 0.25, on: 1.4 },
  echo: { copies: 6, spread: 240, decay: 0.55 },
  stroke: { draw: 1.6, width: 3, fill: 0.2 },
};

const BASE: Record<LayerId, Record<string, number>> = {
  title: { x: 0, y: 0, scale: 1, rotation: 0, opacity: 1, weight: 600, tracking: -0.04, fx: 1 },
  subtitle: { y: 0, opacity: 1, tracking: 0.32 },
  camera: { zoom: 1, rotation: 0, tilt: 0, shake: 0 },
};

let kid = 0;
export const keyId = () => `k${Date.now().toString(36)}${(kid++).toString(36)}`;

export function buildLayers(preset: PresetId): Layer[] {
  const def = presetById(preset);
  const names: Record<LayerId, string> = { title: 'Title', subtitle: 'Subtitle', camera: 'Camera' };
  return (['title', 'subtitle', 'camera'] as LayerId[]).map((id) => ({
    id,
    name: names[id],
    visible: true,
    blend: 'source-over',
    props: Object.fromEntries(
      Object.entries(BASE[id]).map(([k, v]) => [
        k,
        { value: v, keys: (def.keys[id]?.[k] ?? []).map(([t, val, ease]) => ({ id: keyId(), t, v: val, ease: ease ?? [0.25, 0.1, 0.25, 1] })) },
      ]),
    ),
  }));
}

export function applyPreset(comp: Comp, preset: PresetId): Comp {
  return { ...comp, preset, params: { ...DEFAULT_PARAMS[preset] }, layers: buildLayers(preset) };
}

export function defaultComp(): Comp {
  return {
    title: 'HINA',
    subtitle: 'INTELLIGENCE IN MOTION',
    preset: 'katana',
    params: { ...DEFAULT_PARAMS.katana },
    duration: 15,
    fps: 60,
    aspect: '9:16',
    palette: { bg: '#08080a', ink: '#f2f0eb', accent: '#4c8dff' },
    effects: { chromatic: 3, grain: 0.35, vignette: 0.5, letterbox: 0 },
    layers: buildLayers('katana'),
  };
}

export function evaluate(track: Track, t: number): number {
  const ks = track.keys;
  if (!ks.length) return track.value;
  if (t <= ks[0].t) return ks[0].v;
  const last = ks[ks.length - 1];
  if (t >= last.t) return last.v;
  for (let i = 0; i < ks.length - 1; i++) {
    const a = ks[i], b = ks[i + 1];
    if (t >= a.t && t <= b.t) {
      const span = b.t - a.t || 1e-6;
      return a.v + (b.v - a.v) * cubicBezier(a.ease)((t - a.t) / span);
    }
  }
  return last.v;
}

export function layerValues(comp: Comp, id: LayerId, t: number): Record<string, number> {
  const layer = comp.layers?.find((l) => l.id === id);
  const base = BASE[id] ?? {};
  if (!layer?.props) return { ...base };
  return {
    ...base,
    ...Object.fromEntries(Object.entries(layer.props).map(([k, tr]) => [k, evaluate(tr, t)])),
  };
}

export function compSize(aspect: Aspect) {
  return aspect === '9:16' ? { W: 1080, H: 1920 } : aspect === '1:1' ? { W: 1440, H: 1440 } : { W: 1920, H: 1080 };
}

export function beatTimes(comp: Comp): number[] {
  if (comp.preset !== 'kinetic') return [];
  const beat = 60 / (comp.params.bpm || 120);
  const out: number[] = [];
  for (let t = 0; t <= comp.duration + 1e-6; t += beat) out.push(t);
  return out;
}

const HEX = /^#[0-9a-f]{6}$/i;
const num = (v: unknown, min: number, max: number, fallback: number) => (typeof v === 'number' && isFinite(v) ? Math.min(max, Math.max(min, v)) : fallback);

/** Validates and clamps an AI-proposed direction against the engine's real parameter ranges. */
export function applySpec(comp: Comp, raw: unknown): { comp: Comp; notes: string } {
  const s = (raw ?? {}) as Record<string, unknown>;
  const presetId = PRESETS.some((p) => p.id === s.preset) ? (s.preset as PresetId) : comp.preset;
  const next = presetId !== comp.preset ? applyPreset(comp, presetId) : { ...comp };
  const def = presetById(presetId);
  const params = (s.params ?? {}) as Record<string, unknown>;
  next.params = Object.fromEntries(def.params.map((d) => [d.key, num(params[d.key], d.min, d.max, next.params[d.key])]));
  if (typeof s.title === 'string' && s.title.trim()) next.title = s.title.slice(0, 60);
  if (typeof s.subtitle === 'string') next.subtitle = s.subtitle.slice(0, 80);
  next.duration = num(s.duration, 1, 60, next.duration);
  if (FPS_OPTIONS.includes(s.fps as 24)) next.fps = s.fps as number;
  if (ASPECTS.includes(s.aspect as Aspect)) next.aspect = s.aspect as Aspect;
  const pal = (s.palette ?? {}) as Record<string, unknown>;
  next.palette = {
    bg: typeof pal.bg === 'string' && HEX.test(pal.bg) ? pal.bg : next.palette.bg,
    ink: typeof pal.ink === 'string' && HEX.test(pal.ink) ? pal.ink : next.palette.ink,
    accent: typeof pal.accent === 'string' && HEX.test(pal.accent) ? pal.accent : next.palette.accent,
  };
  const fx = (s.effects ?? {}) as Record<string, unknown>;
  next.effects = {
    chromatic: num(fx.chromatic, 0, 24, next.effects.chromatic),
    grain: num(fx.grain, 0, 1, next.effects.grain),
    vignette: num(fx.vignette, 0, 1, next.effects.vignette),
    letterbox: num(fx.letterbox, 0, 1, next.effects.letterbox),
  };
  return { comp: next, notes: typeof s.notes === 'string' ? s.notes.slice(0, 300) : '' };
}

export const PRESET_BRIEF = PRESETS.map((p) => ({
  id: p.id,
  name: p.name,
  tagline: p.tagline,
  params: p.params.map(({ key, min, max, hint }) => ({ key, min, max, hint })),
}));
