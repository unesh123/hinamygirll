import { uid } from '@/lib/types';
import { getTransition } from '@/cinema/fx/transitions';
import type { TitleCard } from '@/cinema/fx/titles';
import type { EffectInstance } from '@/cinema/fx/looks';

export const FRAMINGS = ['EWS', 'WS', 'MS', 'MCU', 'CU', 'ECU', 'OTS', 'POV', 'INSERT'] as const;
export const MOVES = ['Static', 'Push in', 'Pull out', 'Pan left', 'Pan right', 'Tilt up', 'Tilt down', 'Dolly left', 'Dolly right', 'Crane up', 'Handheld', 'Orbit'] as const;
export const ANGLES = ['Eye level', 'Low', 'High', "Bird's eye", 'Dutch'] as const;
export const ASPECTS = ['2.39:1', '16:9', '1.85:1', '9:16', '1:1'] as const;
export const TRANSITIONS = ['Cut', 'Dissolve', 'Match cut', 'Smash cut', 'Fade'] as const;

export type Framing = (typeof FRAMINGS)[number];
export type Move = (typeof MOVES)[number];
export type Angle = (typeof ANGLES)[number];
export type CinemaAspect = (typeof ASPECTS)[number];
export type Transition = (typeof TRANSITIONS)[number];

export const FRAMING_LABEL: Record<Framing, string> = {
  EWS: 'Extreme wide',
  WS: 'Wide',
  MS: 'Medium',
  MCU: 'Medium close-up',
  CU: 'Close-up',
  ECU: 'Extreme close-up',
  OTS: 'Over the shoulder',
  POV: 'Point of view',
  INSERT: 'Insert',
};

export interface ShotFx {
  transition?: string;
  transitionDur?: number;
  title?: TitleCard;
  look?: string;
  lookAmount?: number;
  effects?: EffectInstance[];
  plate?: string;
}

export interface Shot {
  id: string;
  title: string;
  action: string;
  framing: Framing;
  angle: Angle;
  move: Move;
  lens: number;
  duration: number;
  lighting: string;
  audio: string;
  transition: Transition;
  fx?: ShotFx;
}

export interface CinemaProject {
  id: string;
  title: string;
  logline: string;
  aspect: CinemaAspect;
  look: string;
  shots: Shot[];
  updatedAt: number;
}

export const LENSES = [14, 18, 24, 35, 50, 85, 100, 135, 200];

export const newShot = (patch: Partial<Shot> = {}): Shot => ({
  id: uid(),
  title: 'Untitled shot',
  action: '',
  framing: 'MS',
  angle: 'Eye level',
  move: 'Static',
  lens: 35,
  duration: 3,
  lighting: '',
  audio: '',
  transition: 'Cut',
  ...patch,
});

export const newProject = (): CinemaProject => ({
  id: uid(),
  title: 'Untitled film',
  logline: '',
  aspect: '2.39:1',
  look: '',
  shots: [newShot({ title: 'Opening', framing: 'WS', lens: 24 })],
  updatedAt: Date.now(),
});

export const aspectRatio = (a: CinemaAspect) => {
  const [w, h] = a.split(':').map(Number);
  return w / h;
};

export const runtime = (p: CinemaProject) => p.shots.reduce((s, x) => s + x.duration, 0);

/** Horizontal field of view for a full-frame (36mm) sensor. */
export const fov = (mm: number) => (2 * Math.atan(36 / (2 * mm)) * 180) / Math.PI;

export const timecode = (sec: number) => {
  const m = Math.floor(sec / 60);
  const s = sec - m * 60;
  return `${String(m).padStart(2, '0')}:${s.toFixed(1).padStart(4, '0')}`;
};

const pick = <T extends string>(list: readonly T[], v: unknown, fallback: T): T => {
  if (typeof v !== 'string') return fallback;
  const hit = list.find((x) => x.toLowerCase() === v.trim().toLowerCase());
  return hit ?? fallback;
};
const str = (v: unknown, max: number) => (typeof v === 'string' ? v.trim().slice(0, max) : '');
const num = (v: unknown, min: number, max: number, fallback: number) => (typeof v === 'number' && isFinite(v) ? Math.min(max, Math.max(min, v)) : fallback);

/** Validates an AI-drafted storyboard; anything outside the vocabulary falls back to safe defaults. */
export function applyStoryboard(project: CinemaProject, raw: unknown): CinemaProject {
  const s = (raw ?? {}) as Record<string, unknown>;
  const shots = (Array.isArray(s.shots) ? s.shots : []).slice(0, 24).map((r) => {
    const x = (r ?? {}) as Record<string, unknown>;
    return newShot({
      title: str(x.title, 60) || 'Shot',
      action: str(x.action, 600),
      framing: pick(FRAMINGS, x.framing, 'MS'),
      angle: pick(ANGLES, x.angle, 'Eye level'),
      move: pick(MOVES, x.move, 'Static'),
      lens: LENSES.reduce((best, l) => (Math.abs(l - num(x.lens, 10, 300, 35)) < Math.abs(best - num(x.lens, 10, 300, 35)) ? l : best), 35),
      duration: Math.round(num(x.duration, 0.5, 30, 3) * 10) / 10,
      lighting: str(x.lighting, 200),
      audio: str(x.audio, 200),
      transition: pick(TRANSITIONS, x.transition, 'Cut'),
    });
  });
  if (!shots.length) throw new Error('The draft contained no usable shots. Try a more specific brief.');
  return {
    ...project,
    title: str(s.title, 80) || project.title,
    logline: str(s.logline, 300) || project.logline,
    look: str(s.look, 300) || project.look,
    aspect: pick(ASPECTS, s.aspect, project.aspect),
    shots,
    updatedAt: Date.now(),
  };
}

export function shotPrompt(s: Shot, p: CinemaProject): string {
  return [
    `${FRAMING_LABEL[s.framing]} shot, ${s.angle.toLowerCase()} angle, ${s.lens}mm lens, camera ${s.move.toLowerCase()}.`,
    s.action,
    s.lighting && `Lighting: ${s.lighting}.`,
    p.look && `Look: ${p.look}.`,
    `Aspect ${p.aspect}, ${s.duration} seconds.`,
  ]
    .filter(Boolean)
    .join(' ');
}

export const transitionLabel = (s: Shot) => getTransition(s.fx?.transition)?.name ?? s.transition;

export function toMarkdown(p: CinemaProject): string {
  const esc = (v: string) => v.replace(/\|/g, '/').replace(/\n/g, ' ');
  const rows = p.shots.map(
    (s, i) => `| ${i + 1} | ${esc(s.title)} | ${s.framing} · ${s.angle} | ${s.lens}mm | ${s.move} | ${s.duration}s | ${esc(s.action)} | ${esc(s.lighting)} | ${esc(s.audio)} | ${transitionLabel(s)} |`,
  );
  const head = [`# ${p.title}`, ...(p.logline ? [`_${p.logline}_`] : []), `Aspect ${p.aspect} · ${p.shots.length} shots · ${timecode(runtime(p))}`, ...(p.look ? [`Look: ${p.look}`] : [])];
  return [
    head.join('\n\n'),
    '',
    '| # | Shot | Framing | Lens | Move | Dur | Action | Lighting | Audio | Out |',
    '|---|---|---|---|---|---|---|---|---|---|',
    ...rows,
  ].join('\n');
}
