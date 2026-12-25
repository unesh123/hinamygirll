import { applyPreset, applySpec, compSize, defaultComp, PRESETS, type Comp, type Layer, type PresetId } from './model';

export interface RemotionShotSpec {
  id: string;
  start: number;
  end: number;
  component: 'MotionProcedural' | 'KatanaSlice' | 'KineticWords' | 'AuraTitle' | 'SpeedLinesHit';
  props: Record<string, unknown>;
  shake?: number;
  transitionOut: 'none' | 'flash' | 'lightLeak' | 'zoomThrough';
}

export interface RemotionVideoSpecV3 {
  fps: number;
  width: number;
  height: number;
  duration: number;
  music?: string;
  energy?: number[];
  sfx?: { t: number; file: string; gain: number }[];
  grade: 'none' | 'tealOrange' | 'noir' | 'neon' | 'warmFilm';
  letterbox: boolean;
  shots: RemotionShotSpec[];
}

const cloneLayers = (layers: Layer[]): Layer[] =>
  layers.map((l) => ({
    ...l,
    props: Object.fromEntries(
      Object.entries(l.props).map(([k, tr]) => [
        k,
        { value: tr.value, keys: tr.keys.map((kf) => ({ ...kf, ease: [...kf.ease] as [number, number, number, number] })) },
      ]),
    ),
  }));

/**
 * Serialize a web-v2 `Comp` (all 16 procedural presets, bezier keyframes,
 * palette, effects, layer transforms) cleanly to Remotion schema v3 without loss.
 */
export function compToRemotionSpec(
  comp: Comp,
  opts?: { width?: number; height?: number; fps?: number; duration?: number; energy?: number[] },
): RemotionVideoSpecV3 {
  const { W, H } = compSize(comp.aspect);
  const width = Math.max(128, Math.round(opts?.width ?? W));
  const height = Math.max(128, Math.round(opts?.height ?? H));
  const fps = Math.max(24, Math.min(60, Math.round(opts?.fps ?? comp.fps ?? 60)));
  const duration = Math.max(1.5, Math.min(120, Number(opts?.duration ?? comp.duration ?? 15)));

  const cleanComp: Comp = {
    ...comp,
    duration,
    fps,
    layers: cloneLayers(comp.layers),
  };

  return {
    fps,
    width: width - (width % 2),
    height: height - (height % 2),
    duration,
    energy: opts?.energy ?? [],
    sfx: [],
    // Outer Remotion PostFX stays ungraded because `MotionProcedural` renders `comp.palette` + `comp.effects` directly.
    grade: 'none',
    letterbox: false,
    shots: [
      {
        id: `motion-${comp.preset}`,
        start: 0,
        end: duration,
        component: 'MotionProcedural',
        props: { comp: cleanComp },
        transitionOut: 'none',
      },
    ],
  };
}

const GRADE_PALETTES: Record<string, { bg: string; ink: string; accent: string }> = {
  noir: { bg: '#050506', ink: '#f4f4f5', accent: '#e4e4e7' },
  neon: { bg: '#070612', ink: '#f8fafc', accent: '#38bdf8' },
  warmFilm: { bg: '#120d09', ink: '#fef3c7', accent: '#f59e0b' },
  tealOrange: { bg: '#061117', ink: '#f0fdfa', accent: '#38d6ec' },
  none: { bg: '#08080a', ink: '#f2f0eb', accent: '#4c8dff' },
};

const COMPONENT_TO_PRESET: Record<string, PresetId> = {
  KatanaSlice: 'katana',
  KineticWords: 'kinetic',
  SpeedLinesHit: 'speedlines',
  AuraTitle: 'aura',
};

/**
 * Translate a `POST /api/v1/remotion/plan` response (`{ spec, meta, events }` or direct `Comp` patch)
 * back into an updated `Comp` while validating every parameter against engine ranges.
 */
export function remotionPlanToComp(
  current: Comp,
  raw: unknown,
): { comp: Comp; notes: string; remotionSpec?: RemotionVideoSpecV3 } {
  const obj = (raw ?? {}) as Record<string, unknown>;

  // Direct Comp-like spec (from custom LLM helper or tests)
  if (typeof obj.preset === 'string' && PRESETS.some((p) => p.id === obj.preset)) {
    return applySpec(current, obj);
  }

  const specObj = (obj.spec && typeof obj.spec === 'object' ? obj.spec : obj) as Record<string, unknown>;
  const shots = Array.isArray(specObj.shots) ? (specObj.shots as Record<string, unknown>[]) : [];
  if (!shots.length) {
    return applySpec(current, specObj);
  }

  const primaryShot = shots[0] ?? {};
  const compName = String(primaryShot.component ?? '');
  const shotProps = (primaryShot.props && typeof primaryShot.props === 'object' ? primaryShot.props : {}) as Record<string, unknown>;

  // If the shot already wraps a MotionProcedural `Comp`, restore it cleanly.
  if (compName === 'MotionProcedural' && shotProps.comp && typeof shotProps.comp === 'object') {
    return applySpec(current, shotProps.comp);
  }

  const mappedPreset: PresetId = COMPONENT_TO_PRESET[compName] ?? current.preset;
  let next = mappedPreset !== current.preset ? applyPreset(current, mappedPreset) : { ...current };

  const words = Array.isArray(shotProps.words) ? (shotProps.words as { text?: string }[]) : [];
  const nextTitle =
    typeof shotProps.text === 'string' && shotProps.text.trim()
      ? shotProps.text.trim()
      : words.length
        ? words.map((w) => String(w.text ?? '')).filter(Boolean).slice(0, 4).join(' ')
        : next.title;
  const nextSub = typeof shotProps.subtext === 'string' ? shotProps.subtext : next.subtitle;

  const gradeKey = String(specObj.grade ?? 'none');
  const basePal = GRADE_PALETTES[gradeKey] ?? GRADE_PALETTES.none;
  const accentProp = typeof shotProps.accent === 'string' ? shotProps.accent : typeof shotProps.color === 'string' ? shotProps.color : undefined;
  const pal = /^#[0-9a-f]{6}$/i.test(accentProp ?? '') ? { ...basePal, accent: accentProp! } : basePal;

  const w = Number(specObj.width ?? 0);
  const h = Number(specObj.height ?? 0);
  const aspect = w > h && w && h ? '16:9' : w === h && w ? '1:1' : '9:16';

  const meta = (obj.meta && typeof obj.meta === 'object' ? obj.meta : {}) as Record<string, unknown>;
  const applied = applySpec(next, {
    preset: mappedPreset,
    title: nextTitle,
    subtitle: nextSub,
    duration: typeof specObj.duration === 'number' ? specObj.duration : next.duration,
    fps: typeof specObj.fps === 'number' ? specObj.fps : next.fps,
    aspect,
    palette: pal,
    effects: {
      ...next.effects,
      letterbox: specObj.letterbox ? 0.5 : 0,
    },
    notes:
      typeof meta.direction_label === 'string'
        ? `${meta.direction_label} (${shots.length} shots · grade=${gradeKey})`
        : `Directed ${shots.length} Remotion shots (${gradeKey})`,
  });

  return {
    ...applied,
    remotionSpec: specObj as unknown as RemotionVideoSpecV3,
  };
}

export { defaultComp };
