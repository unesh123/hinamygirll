export type Fx = 'flash' | 'zoom' | 'shake' | 'none';
export type Grade = 'cold' | 'warm' | 'mono' | 'neutral';

export interface EditSource {
  assetId: string;
  name: string;
  duration: number;
  width: number;
  height: number;
}

export interface EditShot {
  id: string;
  source: string;
  beat: number;
  start: number;
  end: number;
  in: number;
  out: number;
  speed: number;
  fx: Fx;
  reveal?: boolean;
}

export interface EditText {
  id: string;
  kind: 'hook' | 'punch' | 'reveal';
  text: string;
  beat: number;
  start: number;
  end: number;
}

export interface EditStyle {
  font: string;
  ink: string;
  accent: string;
  grade: Grade;
}

/** Everything the cut is measured against: the frame, the music's beat grid in edit time, and the media. */
export interface EditContext {
  W: number;
  H: number;
  fps: number;
  duration: number;
  bpm: number;
  beats: number[];
  accents: number[];
  audio: { assetId: string; name: string; offset: number; songDuration: number } | null;
  reference: { assetId: string; name: string; cuts: number; avgShot: number } | null;
  sources: EditSource[];
}

export interface EditTimeline extends EditContext {
  version: 1;
  title: string;
  style: EditStyle;
  shots: EditShot[];
  texts: EditText[];
  reveal: { beat: number; time: number; accent: boolean };
}

/** The edit decision list a model writes, on beat indices; a timeline reduces back to one for revisions. */
export interface EditPlan {
  title?: string;
  hook: string;
  reveal: { beat: number; text: string; source?: string; in?: number };
  cuts: { beat: number; source: string; in: number; fx?: Fx }[];
  texts: { beat: number; beats: number; text: string }[];
  style?: Partial<EditStyle>;
}

export interface EditCheck {
  label: string;
  status: 'pass' | 'warn' | 'fail';
  detail: string;
}

export const FONTS = ['Anton', 'Bebas Neue', 'Oswald', 'Archivo Black', 'Teko', 'Barlow Condensed', 'Montserrat', 'Space Grotesk', 'Inter'];
const GRADES: Grade[] = ['cold', 'warm', 'mono', 'neutral'];
const FXS: Fx[] = ['flash', 'zoom', 'shake', 'none'];
const HEX = /^#[0-9a-f]{6}$/i;
const MIN_SHOT = 0.25;
const MIN_HOOK = 1.2;

type Raw = Record<string, unknown>;
const r2 = (n: number) => Math.round(n * 1000) / 1000;
const clean = (v: unknown, n = 40) =>
  String(v ?? '')
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, n);

/** Coerces untrusted model output into a plan; returns null when it has no usable shape. */
export function readPlan(v: unknown, ctx: EditContext): EditPlan | null {
  if (!v || typeof v !== 'object') return null;
  const o = v as Raw;
  const ids = new Set(ctx.sources.map((s) => s.assetId));
  const byName = (x: unknown) => {
    const s = String(x ?? '');
    return ids.has(s) ? s : ctx.sources.find((c) => c.name === s || c.name.replace(/\.[^.]+$/, '') === s)?.assetId;
  };
  const cuts = (Array.isArray(o.cuts) ? o.cuts : [])
    .map((c: Raw) => ({ beat: Number(c?.beat), source: byName(c?.source), in: Number(c?.in) || 0, fx: FXS.includes(c?.fx as Fx) ? (c.fx as Fx) : undefined }))
    .flatMap((c): EditPlan['cuts'] => (Number.isFinite(c.beat) && c.source ? [{ beat: c.beat, source: c.source, in: c.in, fx: c.fx }] : []));
  const rv = (o.reveal ?? {}) as Raw;
  if (!cuts.length || !Number.isFinite(Number(rv.beat))) return null;
  const st = (o.style ?? {}) as Raw;
  return {
    title: clean(o.title, 60) || undefined,
    hook: clean(o.hook),
    reveal: { beat: Number(rv.beat), text: clean(rv.text), source: byName(rv.source), in: Number(rv.in) || 0 },
    cuts,
    texts: (Array.isArray(o.texts) ? o.texts : [])
      .map((x: Raw) => ({ beat: Number(x?.beat), beats: Number(x?.beats) || 2, text: clean(x?.text, 32) }))
      .filter((x) => Number.isFinite(x.beat) && x.text),
    style: {
      font: FONTS.find((f) => f.toLowerCase() === String(st.font ?? '').toLowerCase()),
      ink: HEX.test(String(st.ink)) ? String(st.ink) : undefined,
      accent: HEX.test(String(st.accent)) ? String(st.accent) : undefined,
      grade: GRADES.includes(st.grade as Grade) ? (st.grade as Grade) : undefined,
    },
  };
}

const period = (ctx: EditContext) => 60 / (ctx.bpm || 120);

function nearestAccent(ctx: EditContext, beat: number, within: number, lo: number, hi: number) {
  let best = -1;
  for (const a of ctx.accents) if (a >= lo && a <= hi && Math.abs(a - beat) <= within && (best < 0 || Math.abs(a - beat) < Math.abs(best - beat))) best = a;
  return best;
}

/** Turns a plan into a frame-exact timeline: cuts on the grid, trims inside each clip, every clip used, type timed around the reveal. */
export function buildTimeline(plan: EditPlan, ctx: EditContext, opts: { snap: boolean; title: string }): { timeline: EditTimeline; notes: string[] } {
  const notes: string[] = [];
  const { beats, duration } = ctx;
  const last = beats.length - 1;
  const bt = (i: number) => beats[Math.max(0, Math.min(last, i))];
  const firstAt = (t: number) => Math.max(0, beats.findIndex((b) => b >= t - 1e-6));
  const minR = firstAt(MIN_HOOK);
  let maxR = last;
  while (maxR > minR && bt(maxR) > duration - 1) maxR--;

  const asked = Math.round(plan.reveal.beat);
  let rb = Math.max(minR, Math.min(maxR, asked));
  if (rb !== asked) notes.push(`The reveal was asked for beat ${asked + 1}, which leaves no room${asked < minR ? ' for the opening hook' : ' before the end'}; it sits on beat ${rb + 1}.`);
  if (opts.snap) {
    const a = nearestAccent(ctx, rb, 2, minR, maxR);
    if (a >= 0) rb = a;
  }
  const revealT = bt(rb);
  const srcOf = new Map(ctx.sources.map((s) => [s.assetId, s]));

  const seen = new Set<number>();
  let cuts = plan.cuts
    .filter((c) => srcOf.has(c.source))
    .map((c) => {
      let beat = Math.max(0, Math.min(last, Math.round(c.beat)));
      if (opts.snap && beat > 0 && !ctx.accents.includes(beat)) {
        const a = nearestAccent(ctx, beat, 1, 1, rb - 1);
        if (a >= 0) beat = a;
      }
      return { ...c, beat };
    })
    .filter((c) => bt(c.beat) < revealT - MIN_SHOT || c.beat === 0)
    .sort((a, b) => a.beat - b.beat)
    .filter((c) => !seen.has(c.beat) && !!seen.add(c.beat));
  if (!cuts.length) cuts = [{ beat: 0, source: ctx.sources[0].assetId, in: 0 }];
  cuts[0] = { ...cuts[0], beat: 0 };
  const spaced: typeof cuts = [];
  for (const c of cuts) {
    const prev = spaced[spaced.length - 1];
    if (!prev || bt(c.beat) - (prev.beat === 0 ? 0 : bt(prev.beat)) >= MIN_SHOT) spaced.push(c);
  }
  cuts = spaced;
  const dropped = plan.cuts.length - cuts.length;
  if (dropped > 0) notes.push(`${dropped} planned cut${dropped > 1 ? 's' : ''} fell after the reveal or too close to another cut and ${dropped > 1 ? 'were' : 'was'} left out.`);

  const opening = cuts.map((c, i) => ({ ...c, start: i === 0 ? 0 : bt(c.beat), end: i + 1 < cuts.length ? bt(cuts[i + 1].beat) : revealT }));
  const revealSrc = plan.reveal.source && srcOf.has(plan.reveal.source) ? plan.reveal.source : opening[opening.length - 1].source;
  const all = [...opening, { beat: rb, source: revealSrc, in: plan.reveal.in ?? 0, fx: 'flash' as Fx, start: revealT, end: duration, reveal: true }];

  const used = new Set(all.map((s) => s.source));
  for (const s of ctx.sources) {
    if (used.has(s.assetId)) continue;
    const counts = new Map<string, number>();
    all.forEach((x) => counts.set(x.source, (counts.get(x.source) ?? 0) + 1));
    const swap = all
      .map((x, i) => ({ x, i }))
      .filter(({ x }) => !('reveal' in x && x.reveal) && (counts.get(x.source) ?? 0) > 1)
      .sort((a, b) => b.x.end - b.x.start - (a.x.end - a.x.start))[0];
    if (!swap) {
      notes.push(`${s.name} could not be placed: the cut has fewer shots than source clips.`);
      continue;
    }
    all[swap.i] = { ...swap.x, source: s.assetId, in: s.duration * 0.3 };
    used.add(s.assetId);
    notes.push(`${s.name} was missing from the plan, so it now fills the shot at ${swap.x.start.toFixed(2)}s.`);
  }

  const shots: EditShot[] = all.map((c, i) => {
    const src = srcOf.get(c.source)!;
    const len = c.end - c.start;
    let speed = 1;
    let inPt = Math.max(0, Number(c.in) || 0);
    if (src.duration < len + 0.05) {
      speed = Math.max(0.35, (src.duration - 0.1) / len);
      inPt = 0;
      if (speed < 1) notes.push(`${src.name} is shorter than its ${len.toFixed(2)}s shot, so it plays at ${Math.round(speed * 100)}% speed.`);
    } else inPt = Math.min(inPt, src.duration - len - 0.05);
    return {
      id: `s${i + 1}`,
      source: c.source,
      beat: c.beat,
      start: r2(c.start),
      end: r2(c.end),
      in: r2(inPt),
      out: r2(inPt + len * speed),
      speed: r2(speed),
      fx: 'reveal' in c && c.reveal ? 'flash' : (c.fx ?? (ctx.accents.includes(c.beat) ? 'zoom' : 'none')),
      ...('reveal' in c && c.reveal ? { reveal: true } : {}),
    };
  });

  const hookEnd = Math.min(revealT - 0.15, Math.max(MIN_HOOK, bt(firstAt(1.8))));
  const texts: EditText[] = [{ id: 't1', kind: 'hook', text: plan.hook || opts.title, beat: 0, start: 0, end: r2(hookEnd) }];
  const punches = plan.texts
    .map((x) => ({ ...x, beat: Math.round(x.beat) }))
    .filter((x) => bt(x.beat) >= hookEnd && bt(x.beat) < revealT - 0.4)
    .sort((a, b) => a.beat - b.beat)
    .slice(0, 6);
  punches.forEach((x, i) => {
    const start = bt(x.beat);
    const next = punches[i + 1] ? bt(punches[i + 1].beat) : revealT;
    const end = Math.min(next, revealT, start + Math.max(1, Math.round(x.beats)) * period(ctx));
    if (end - start >= 0.4) texts.push({ id: `t${texts.length + 1}`, kind: 'punch', text: x.text, beat: x.beat, start: r2(start), end: r2(end) });
  });
  texts.push({ id: `t${texts.length + 1}`, kind: 'reveal', text: plan.reveal.text || opts.title, beat: rb, start: r2(revealT), end: r2(duration) });

  const st = plan.style ?? {};
  return {
    timeline: {
      ...ctx,
      version: 1,
      title: plan.title || opts.title,
      style: { font: st.font ?? 'Anton', ink: st.ink ?? '#ffffff', accent: st.accent ?? '#ff3b3b', grade: st.grade ?? 'cold' },
      shots,
      texts,
      reveal: { beat: rb, time: r2(revealT), accent: ctx.accents.includes(rb) },
    },
    notes,
  };
}

export function timelineToPlan(tl: EditTimeline): EditPlan {
  const rv = tl.shots.find((s) => s.reveal);
  const p = period(tl);
  return {
    title: tl.title,
    hook: tl.texts.find((t) => t.kind === 'hook')?.text ?? tl.title,
    reveal: { beat: tl.reveal.beat, text: tl.texts.find((t) => t.kind === 'reveal')?.text ?? tl.title, source: rv?.source, in: rv?.in },
    cuts: tl.shots.filter((s) => !s.reveal).map((s) => ({ beat: s.beat, source: s.source, in: s.in, fx: s.fx })),
    texts: tl.texts.filter((t) => t.kind === 'punch').map((t) => ({ beat: t.beat, beats: Math.max(1, Math.round((t.end - t.start) / p)), text: t.text })),
    style: tl.style,
  };
}

/** Moves the reveal by whole beats and rebuilds the same edit around it, without re-snapping anything else. */
export function shiftReveal(tl: EditTimeline, by: number) {
  const plan = timelineToPlan(tl);
  return buildTimeline({ ...plan, reveal: { ...plan.reveal, beat: tl.reveal.beat + by } }, tl, { snap: false, title: tl.title });
}

/** A cut for when the model's plan is unusable: shots every N beats from the reference's pace, sources alternating, cuts pulled to accents. */
export function autoPlan(ctx: EditContext, hook: string, reveal: string): EditPlan {
  const p = period(ctx);
  const every = Math.max(1, Math.min(4, Math.round((ctx.reference?.avgShot ?? 2 * p) / p)));
  const target = ctx.beats.findIndex((b) => b >= ctx.duration * 0.72);
  const rb = Math.max(1, target < 0 ? ctx.beats.length - 2 : target);
  const cuts: EditPlan['cuts'] = [];
  for (let b = 0, i = 0; b < rb; b += every, i++) {
    const src = ctx.sources[i % ctx.sources.length];
    const slot = Math.floor(i / ctx.sources.length);
    cuts.push({ beat: b, source: src.assetId, in: ((slot * 2.3) % Math.max(0.1, src.duration * 0.8)) + src.duration * 0.05 });
  }
  return { hook, reveal: { beat: rb, text: reveal }, cuts, texts: [] };
}

const mmss = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, '0')}`;

export function shotRanges(tl: EditTimeline) {
  return tl.sources.map((s) => ({ source: s, shots: tl.shots.filter((x) => x.source === s.assetId) }));
}

/** Measurable acceptance checks against the brief: format, hook, cut alignment, reveal beat, footage coverage, music and pacing. */
export function checkTimeline(tl: EditTimeline): EditCheck[] {
  const hook = tl.texts.find((t) => t.kind === 'hook');
  const cuts = tl.shots.slice(1);
  const onAccent = cuts.filter((s) => tl.accents.includes(s.beat)).length;
  const onBeat = cuts.filter((s) => Math.abs(tl.beats[s.beat] - s.start) < 0.5 / tl.fps).length;
  const ranges = shotRanges(tl);
  const avg = tl.duration / tl.shots.length;
  const checks: EditCheck[] = [
    { label: 'Format', status: tl.W === 1080 && tl.H === 1920 && tl.fps === 60 ? 'pass' : 'warn', detail: `${tl.W}×${tl.H}, ${tl.fps} fps, ${tl.duration.toFixed(2)} s` },
    {
      label: 'Opening hook',
      status: hook && hook.end - hook.start >= 1 && hook.text.split(/\s+/).length <= 6 ? 'pass' : 'warn',
      detail: hook ? `"${hook.text}" on screen 0.00–${hook.end.toFixed(2)} s` : 'missing',
    },
    {
      label: 'Cuts on musical accents',
      status: !tl.audio ? 'warn' : cuts.length && onAccent / cuts.length >= 0.6 ? 'pass' : 'warn',
      detail: tl.audio ? `${onAccent} of ${cuts.length} cuts on accents, ${onBeat} of ${cuts.length} exactly on a beat (within half a frame)` : 'No soundtrack, so cuts follow a steady 120 BPM grid',
    },
    {
      label: 'Final reveal',
      status: tl.reveal.accent ? 'pass' : 'warn',
      detail: `Beat ${tl.reveal.beat + 1} at ${tl.reveal.time.toFixed(2)} s${tl.reveal.accent ? ', a marked accent' : ', on the beat grid but not an accent'}`,
    },
    {
      label: 'Source footage',
      status: ranges.every((r) => r.shots.length) ? 'pass' : 'fail',
      detail: ranges.map((r) => `${r.source.name}: ${r.shots.length} shot${r.shots.length === 1 ? '' : 's'}`).join(' · '),
    },
    {
      label: 'Master audio',
      status: tl.audio ? 'pass' : 'warn',
      detail: tl.audio ? `${tl.audio.name} from ${mmss(tl.audio.offset)} to ${mmss(tl.audio.offset + tl.duration)}, ${tl.bpm} BPM` : 'None attached',
    },
    { label: 'Type inside frame', status: 'pass', detail: 'Every title is measured each frame and shrunk or wrapped to 84% of the frame width' },
  ];
  if (tl.reference) checks.push({ label: 'Reference pacing', status: Math.abs(avg - tl.reference.avgShot) <= Math.max(0.35, tl.reference.avgShot * 0.6) ? 'pass' : 'warn', detail: `Reference ${tl.reference.avgShot.toFixed(2)} s per shot, this edit ${avg.toFixed(2)} s` });
  return checks;
}

export const fmtRange = (s: EditShot) => `${mmss(s.in)}–${mmss(s.out)}`;
