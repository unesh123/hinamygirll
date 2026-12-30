import { planEdit, reviewEdit, type EditPlanInput, type ModelUse } from '@/lib/agent';
import { assetFile, getStoredOrRemoteAsset } from '@/lib/assetStore';
import type { Artifact, Attachment, ToolCall, ToolLog } from '@/lib/types';
import { isVideoData, type VideoData } from '@/lib/videoTool';
import { testRender } from '@/motion/code/headless';
import { analyzeReference, referenceBrief } from '@/motion/code/reference';
import { analyzeSoundtrack, clipStills, editGrid, pickOffset, type Soundtrack } from '@/motion/edit/media';
import { timelineCode } from '@/motion/edit/script';
import {
  autoPlan,
  buildTimeline,
  checkTimeline,
  fmtRange,
  readPlan,
  shiftReveal,
  timelineToPlan,
  type EditCheck,
  type EditContext,
  type EditPlan,
  type EditSource,
  type EditTimeline,
} from '@/motion/edit/timeline';
import { ASPECTS, compSize, type Aspect } from '@/motion/model';

export interface EditProject {
  timeline: EditTimeline;
  checks: EditCheck[];
  notes: string[];
  model: ModelUse | null;
  referenceBrief: string;
  review: { status: 'done' | 'skipped' | 'failed'; score?: number; issues: string[] };
}

type Raw = Record<string, unknown>;
type Patch = (p: Partial<ToolCall>) => void;

/** A live checklist on the tool call: each step shows running, done, warning or failure as it happens. */
export function stepLog(patch: Patch) {
  let log: ToolLog[] = [];
  const set = (i: number, p: Partial<ToolLog>) => {
    log = log.map((x, j) => (j === i ? { ...x, ...p } : x));
    patch({ log });
  };
  return (label: string, status: ToolLog['status'] = 'running', detail?: string) => {
    const i = log.length;
    log = [...log, { label, status, detail }];
    patch({ log });
    return {
      progress: (p: number) => set(i, { progress: p }),
      done: (detail?: string, label?: string) => set(i, { status: 'done', progress: undefined, ...(detail != null ? { detail } : {}), ...(label ? { label } : {}) }),
      warn: (detail: string) => set(i, { status: 'warn', progress: undefined, detail }),
      fail: (detail: string) => set(i, { status: 'error', progress: undefined, detail }),
    };
  };
}

interface Options {
  args: Raw;
  goal: string;
  prev?: Artifact;
  model: string;
  canSee: boolean;
  files: Attachment[];
  signal: AbortSignal;
  patch: Patch;
}

const str = (v: unknown, n = 4000) => (typeof v === 'string' ? v.slice(0, n) : '');
const INSTRUCTION_LEAK_RE =
  /\b(create a|build a|replace the|open immediately|at the final|major musical|narrative arc|emotional progression|malformed|placeholder|strongest emotio|instruction|reveal the reunion|emotional resolution|specify|make it)\b/i;

function cleanOnScreenCopy(raw: unknown, maxLen = 28): string {
  const s = str(raw, 120).trim();
  if (!s) return '';
  if (INSTRUCTION_LEAK_RE.test(s)) return '';
  if (s.includes(':')) return '';
  if (s.length > maxLen) return '';
  return s;
}
const WORDS: Record<string, number> = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, a: 1 };
const sec = (t: number) => `${t.toFixed(2)}s`;

/** "move the reveal two beats earlier" and similar exact beat moves, which need no model. */
export function revealMove(text: string): number | null {
  const m =
    text.match(/reveal\b[^.?!]{0,40}?\b(\d+|one|two|three|four|five|six|seven|eight|a)\s+beats?\s+(earlier|sooner|before|later|after|forward|back(?:ward)?)/i) ??
    text.match(/\b(\d+|one|two|three|four|five|six|seven|eight|a)\s+beats?\s+(earlier|sooner|later)\b[^.?!]{0,30}\breveal/i);
  if (!m) return null;
  const n = Number(m[1]) || WORDS[m[1].toLowerCase()] || 0;
  return /earlier|sooner|before|back/i.test(m[2]) ? -n : n;
}

/** Mean brightness and contrast of a rendered frame, to prove footage was actually drawn (not black or blank). */
function frameStats(url: string): Promise<{ luma: number; spread: number }> {
  return new Promise((resolve) => {
    const im = new Image();
    im.onload = () => {
      const c = document.createElement('canvas');
      c.width = 36;
      c.height = 64;
      const g = c.getContext('2d');
      if (!g) return resolve({ luma: 0, spread: 0 });
      g.drawImage(im, 0, 0, c.width, c.height);
      const d = g.getImageData(0, 0, c.width, c.height).data;
      const ls: number[] = [];
      for (let i = 0; i < d.length; i += 4) ls.push(0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2]);
      const mean = ls.reduce((a, b) => a + b, 0) / ls.length;
      const sd = Math.sqrt(ls.reduce((a, b) => a + (b - mean) ** 2, 0) / ls.length);
      resolve({ luma: mean, spread: sd });
    };
    im.onerror = () => resolve({ luma: 0, spread: 0 });
    im.src = url;
  });
}

function describe(tl: EditTimeline) {
  const name = new Map(tl.sources.map((s) => [s.assetId, s.name]));
  const shots = tl.shots.map((s) => `${s.id} ${sec(s.start)}-${sec(s.end)} ${name.get(s.source)} ${fmtRange(s)}${s.reveal ? ' REVEAL' : ''}`).join('\n');
  const texts = tl.texts.map((t) => `${t.kind} "${t.text}" ${sec(t.start)}-${sec(t.end)}`).join('\n');
  return `${tl.W}x${tl.H} ${tl.duration}s, font ${tl.style.font}, grade ${tl.style.grade}\nSHOTS:\n${shots}\nTEXT:\n${texts}`;
}

async function loadSources(list: { assetId: string; name: string; type?: string; media?: Attachment['media'] }[]) {
  const files: File[] = [];
  const sources: EditSource[] = [];
  const missing: string[] = [];
  for (const a of list) {
    const s = await getStoredOrRemoteAsset(a.assetId, a.name, a.type || 'video/mp4');
    if (!s) {
      missing.push(a.name);
      continue;
    }
    files.push(assetFile(s));
    sources.push({ assetId: a.assetId, name: a.name, duration: a.media?.duration ?? 0, width: a.media?.width ?? 0, height: a.media?.height ?? 0 });
  }
  return { files, sources, missing };
}

/** Cuts the user's footage to their song, timed from their reference, then renders and checks real frames. */
export async function makeEdit(o: Options): Promise<{ summary: string; data: VideoData; score?: number }> {
  const step = stepLog(o.patch);
  const prevData = isVideoData(o.prev?.data) && o.prev.data.edit ? o.prev.data : null;
  const prev = prevData?.edit ?? null;
  const notes: string[] = [];

  for (const f of o.files.filter((x) => x.error)) step(`${f.name} can't be used`, 'error', f.error);
  const ready = o.files.filter((x) => x.assetId && !x.error);
  const byRole = (r: string) => ready.filter((x) => x.role === r);
  const newFootage = byRole('footage').slice(0, 6);
  let refA: Attachment | undefined = byRole('reference')[0];
  const songA = byRole('soundtrack')[0];
  if (!newFootage.length && !prev && refA) {
    newFootage.push(refA);
    notes.push(`No clip was marked as source footage, so ${refA.name} is used as both the timing reference and the picture.`);
  }
  if (!newFootage.length && !prev) {
    const anyVideos = ready.filter((x) => x.type.startsWith('video/')).slice(0, 6);
    if (anyVideos.length) {
      newFootage.push(...anyVideos);
      if (!refA) refA = anyVideos[0];
      notes.push(`Using attached video ${anyVideos.map((v) => v.name).join(', ')} as source footage.`);
    }
  }
  if (!newFootage.length && !prev) throw new Error('No source footage to edit. Attach your clips and set "Use as" to Source footage.');

  const load = step(prev && !newFootage.length ? 'Reusing the files from your last edit' : 'Loading your files from project storage');
  const footage = newFootage.length
    ? await loadSources(newFootage.map((a) => ({ assetId: a.assetId!, name: a.name, type: a.type, media: a.media })))
    : await loadSources(prev!.timeline.sources.map((s) => ({ assetId: s.assetId, name: s.name, media: { duration: s.duration, width: s.width, height: s.height } })));
  if (footage.missing.length) {
    load.fail(`${footage.missing.join(', ')} ${footage.missing.length > 1 ? 'are' : 'is'} no longer stored in this browser (site data was cleared or this is another browser). Attach ${footage.missing.length > 1 ? 'them' : 'it'} again.`);
    if (!footage.sources.length) throw new Error(`None of the source clips are stored any more: ${footage.missing.join(', ')}. Attach them again.`);
  } else load.done(footage.sources.map((s) => `${s.name} (${s.duration.toFixed(1)}s, ${s.width}×${s.height})`).join(' · '), `${footage.sources.length} source clip${footage.sources.length > 1 ? 's' : ''} ready`);
  if (o.signal.aborted) throw new DOMException('Stopped', 'AbortError');

  const wanted = str(o.args.aspect, 8) as Aspect;
  const aspect: Aspect = ASPECTS.includes(wanted) ? wanted : (prevData?.aspect ?? '9:16');
  const { W, H } = compSize(aspect);
  let duration = Math.max(5, Math.min(60, Number(o.args.duration) || prev?.timeline.duration || 15));
  const reuseGrid = !!prev && !songA && !newFootage.length && duration === prev.timeline.duration && prev.timeline.W === W;

  let refBrief = prev?.referenceBrief ?? '';
  let refFrames: { t: number; url: string }[] = [];
  let refInfo: EditContext['reference'] = prev?.timeline.reference ?? null;
  if (refA && (!prev || refA.assetId !== prev.timeline.reference?.assetId)) {
    const s = step(`Analyzing the timing reference ${refA.name}`);
    const asset = await getStoredOrRemoteAsset(refA.assetId!, refA.name, refA.type);
    if (!asset) {
      s.fail(`${refA.name} is no longer stored in this browser. Attach it again to use its pacing.`);
      refA = undefined;
    } else {
      try {
        const ref = await analyzeReference(assetFile(asset), s.progress, o.signal);
        const avg = ref.shots.length ? ref.shots.reduce((a, x) => a + (x.end - x.start), 0) / ref.shots.length : 2;
        refInfo = { assetId: refA.assetId!, name: refA.name, cuts: ref.cuts.length, avgShot: Math.round(avg * 100) / 100 };
        refBrief = referenceBrief(ref, null);
        refFrames = ref.frames;
        s.done(`${ref.cuts.length} cuts in ${ref.duration.toFixed(1)}s · average shot ${avg.toFixed(2)}s · ${ref.frames.length} keyframes`);
      } catch (e) {
        if (o.signal.aborted) throw e;
        s.fail(`${refA.name}: ${(e as Error).message}`);
      }
    }
  }

  let ctx: EditContext;
  if (reuseGrid) ctx = { ...prev!.timeline, sources: footage.sources, reference: refInfo };
  else {
    let song: Soundtrack | null = null;
    let songName = '';
    let songId = '';
    const source = songA ?? (prev?.timeline.audio ? { assetId: prev.timeline.audio.assetId, name: prev.timeline.audio.name } : (refA ?? newFootage[0]));
    if (source?.assetId) {
      const s = step(`Analyzing the soundtrack ${source.name}`);
      const asset = await getStoredOrRemoteAsset(source.assetId, source.name);
      if (!asset) s.fail(`${source.name} is no longer stored in this browser. Attach it again.`);
      else
        try {
          song = await analyzeSoundtrack(assetFile(asset));
          songName = source.name;
          songId = source.assetId;
          const fallbackNote = !songA && source === refA
            ? " · using the reference video's embedded audio"
            : !songA && source === newFootage[0]
              ? " · using the source clip's embedded audio"
              : '';
          s.done(`${song.bpm} BPM · ${song.beats.length} beats · ${song.duration.toFixed(1)}s${fallbackNote}`);
        } catch (e) {
          s.warn(`No readable audio track in ${source.name}; cutting to a steady 120 BPM grid. (${(e as Error).message})`);
        }
    } else step('No soundtrack attached', 'warn', 'The edit is silent and cut to a steady 120 BPM grid. Attach a song and mark it Soundtrack to cut to music.');
    if (song && song.duration < duration) {
      notes.push(`${songName} is only ${song.duration.toFixed(1)}s long, so the edit is ${Math.floor(song.duration)}s.`);
      duration = Math.max(5, Math.floor(song.duration));
    }
    const offset = song ? pickOffset(song, duration, o.args.music_start != null ? Number(o.args.music_start) : undefined) : 0;
    const grid = editGrid(song, offset, duration);
    ctx = {
      W,
      H,
      fps: 60,
      duration,
      ...grid,
      audio: song ? { assetId: songId, name: songName, offset: Math.round(offset * 1000) / 1000, songDuration: song.duration } : null,
      reference: refInfo,
      sources: footage.sources,
    };
  }
  if (ctx.beats.length < 4) throw new Error('The soundtrack has too few beats in this stretch to cut to. Try a longer section or another song.');

  const hook = cleanOnScreenCopy(o.args.hook, 28);
  const revealText = cleanOnScreenCopy(o.args.reveal, 28);
  const title = str(o.args.title, 60) || prevData?.title || revealText || 'HINA EDIT';
  const move = prev && !newFootage.length && !songA ? revealMove(`${str(o.args.prompt)} ${o.goal}`) : null;
  let use: ModelUse | null = null;
  let tl: EditTimeline;
  let plan: EditPlan;

  if (move && prev) {
    const s = step(`Moving the reveal ${Math.abs(move)} beat${Math.abs(move) > 1 ? 's' : ''} ${move < 0 ? 'earlier' : 'later'}`);
    const r = shiftReveal(prev.timeline, move);
    tl = r.timeline;
    plan = timelineToPlan(tl);
    notes.push(...r.notes);
    s.done(`Beat ${prev.timeline.reveal.beat + 1} at ${sec(prev.timeline.reveal.time)} → beat ${tl.reveal.beat + 1} at ${sec(tl.reveal.time)}. Same clips, same song, everything before it re-timed around the new reveal. No model needed for an exact beat move.`);
  } else {
    const s = step(`Planning the cut with ${o.model}`);
    let thumbs: EditPlanInput['thumbs'] = [];
    if (o.canSee) {
      const per = Math.max(1, Math.floor(8 / footage.files.length));
      const sets = await Promise.all(footage.files.map((f, i) => clipStills(f, Array.from({ length: per }, (_, k) => footage.sources[i].duration * ((k + 0.5) / per)))));
      thumbs = sets.flatMap((list, i) => list.map((x) => ({ source: footage.sources[i].assetId, t: x.t, url: x.url })));
    }
    const words = [hook && `Opening words: "${hook}".`, revealText && `Reveal title: "${revealText}".`].filter(Boolean).join(' ');
    const input: EditPlanInput = {
      prompt: `${str(o.args.prompt) || o.goal}${words ? `\n${words}` : ''}`,
      model: o.model,
      comp: { W, H, fps: 60, duration: ctx.duration },
      bpm: ctx.bpm,
      beats: ctx.beats,
      accents: ctx.accents,
      audio: ctx.audio && { name: ctx.audio.name, offset: ctx.audio.offset },
      sources: ctx.sources.map((x) => ({ id: x.assetId, name: x.name, duration: x.duration, width: x.width, height: x.height })),
      reference: refBrief ? { brief: refBrief, frames: o.canSee ? refFrames.slice(0, 6) : [] } : undefined,
      thumbs,
      current: prev ? timelineToPlan(prev.timeline) : undefined,
    };
    let got: EditPlan | null = null;
    for (let attempt = 1; attempt <= 2 && !got; attempt++) {
      try {
        const r = await planEdit(input, (p) => p.chars && o.patch({ chars: p.chars }), o.signal);
        use = r.use;
        o.patch({ model: r.use.used });
        got = readPlan(r.result, ctx);
        if (!got && attempt === 1) s.progress(0.5);
      } catch (e) {
        if (o.signal.aborted) throw e;
        if (attempt === 2) notes.push(`Planning failed: ${(e as Error).message}`);
      }
    }
    if (got) {
      plan = got;
      s.done(`${plan.cuts.length} cuts, ${plan.texts.length} punch title${plan.texts.length === 1 ? '' : 's'}, reveal at beat ${Math.round(plan.reveal.beat) + 1}`, `Planned the cut with ${use?.used ?? o.model}`);
    } else {
      plan = prev ? timelineToPlan(prev.timeline) : autoPlan(ctx, hook || title, revealText || title);
      s.warn(`The model's plan was unusable twice, so HINA ${prev ? 'kept your previous cut' : 'cut on the beat grid at the reference\'s pace'} instead.`);
    }
    if (hook) plan.hook = hook;
    if (revealText) plan.reveal = { ...plan.reveal, text: revealText };
    const r = buildTimeline(plan, ctx, { snap: !prev, title });
    tl = r.timeline;
    notes.push(...r.notes);
  }

  if (use?.fallback) step('Model substitution', 'warn', `You picked ${use.requested}, but the provider answered with ${use.used}.`);
  if (!o.canSee) step('Frame review skipped', 'warn', `${use?.used ?? o.model} can't see images, so it planned from measured cuts and beats only and could not look at the frames. Pick a model with vision in the model menu for a visual check.`);

  const built = step('Building the timeline');
  built.done(`${tl.shots.length} shots from ${tl.sources.length} clip${tl.sources.length > 1 ? 's' : ''} · ${tl.texts.length} text layers · reveal on beat ${tl.reveal.beat + 1} at ${sec(tl.reveal.time)}${tl.reveal.accent ? ' (accent)' : ''}`, 'Timeline created');

  const hookEnd = tl.texts.find((t) => t.kind === 'hook')?.end ?? 1;
  const major = tl.shots.slice(1, -1).filter((x) => tl.accents.includes(x.beat)).sort((a, b) => b.end - b.start - (a.end - a.start))[0] ?? tl.shots[1] ?? tl.shots[0];
  const marks = [
    { t: Math.min(0.5, hookEnd / 2), label: 'Opening hook' },
    { t: major.start + 0.1, label: `Major cut at ${sec(major.start)}` },
    { t: (major.end + tl.reveal.time) / 2, label: 'Build-up' },
    { t: tl.reveal.time + 0.1, label: `Reveal hit at ${sec(tl.reveal.time)}` },
    { t: Math.min(tl.duration - 0.1, tl.reveal.time + 0.8), label: 'Reveal title' },
  ];
  const render = async (timeline: EditTimeline) => {
    const s = step('Test-rendering real frames of your footage');
    const run = await testRender(
      {
        code: timelineCode(timeline),
        comp: { W, H, fps: 60, duration: timeline.duration, title: timeline.title, subtitle: '', palette: { bg: '#000000', ink: timeline.style.ink, accent: timeline.style.accent } },
        images: [],
        brand: null,
        fonts: [timeline.style.font],
        times: marks.map((m) => Math.round(m.t * 100) / 100),
        clips: footage.files,
        audio: { beats: timeline.beats, energy: [], duration: timeline.duration, bpm: timeline.bpm },
      },
      o.signal,
    );
    if (run.error) {
      s.fail(run.error.message);
      throw new Error(`The edit failed to render: ${run.error.message}`);
    }
    const frames = run.frames.map((f, i) => ({ ...f, label: marks[i]?.label ?? '' }));
    const stats = await Promise.all(frames.map((f) => frameStats(f.url)));
    const blank = frames.filter((_, i) => stats[i].spread < 6);
    if (blank.length) s.warn(`${blank.map((f) => f.label).join(', ')} look${blank.length === 1 ? 's' : ''} blank; that footage may not decode in this browser.`);
    else s.done(`${frames.length} frames rendered with footage visible in each`);
    return { frames, blank: blank.length };
  };
  let shot = await render(tl);

  let review: EditProject['review'] = { status: 'skipped', issues: [] };
  if (o.canSee) {
    const s = step(`Reviewing the frames with ${o.model}`);
    let parsed: { score: number; issues: string[]; fix: Raw | null } | null = null;
    let lastError = '';
    for (let attempt = 1; attempt <= 2 && !parsed; attempt++) {
      try {
        const r = await reviewEdit({ prompt: str(o.args.prompt) || o.goal, model: o.model, timeline: describe(tl), frames: shot.frames.map((f) => ({ label: f.label, url: f.url })) }, o.signal);
        use ??= r.use;
        const v = (r.result ?? {}) as Raw;
        const score = Number(v.score);
        if (Number.isFinite(score) && score >= 1 && score <= 10)
          parsed = {
            score: Math.round(score * 10) / 10,
            issues: Array.isArray(v.issues) ? v.issues.filter((x): x is string => typeof x === 'string').slice(0, 5).map((x) => x.slice(0, 200)) : [],
            fix: v.fix && typeof v.fix === 'object' ? (v.fix as Raw) : null,
          };
        else lastError = 'the reply had no score';
      } catch (e) {
        if (o.signal.aborted) throw e;
        lastError = (e as Error).message;
      }
    }
    if (!parsed) {
      review = { status: 'failed', issues: [] };
      s.warn(`The review reply was unusable twice (${lastError}). The edit is kept as it is.`);
    } else {
      review = { status: 'done', score: parsed.score, issues: parsed.issues };
      s.done(`${parsed.score}/10${parsed.issues.length ? ` · ${parsed.issues.join(' · ')}` : ''}`);
      const fix = parsed.fix;
      if (fix && parsed.score < 8) {
        const merged = readPlan(
          {
            ...timelineToPlan(tl),
            hook: hook || str(fix.hook, 40) || timelineToPlan(tl).hook,
            reveal: { ...timelineToPlan(tl).reveal, text: revealText || str(fix.reveal_text, 40) || timelineToPlan(tl).reveal.text },
            texts: Array.isArray(fix.texts) ? fix.texts : timelineToPlan(tl).texts,
            style: { ...tl.style, ...(fix.style && typeof fix.style === 'object' ? (fix.style as Raw) : {}) },
          },
          ctx,
        );
        if (merged) {
          const polish = step('Applying the reviewer\'s fixes');
          const next = buildTimeline({ ...merged, reveal: { ...merged.reveal, beat: tl.reveal.beat } }, tl, { snap: false, title });
          try {
            const again = await render(next.timeline);
            if (again.blank <= shot.blank) {
              tl = next.timeline;
              shot = again;
              polish.done('Updated titles and style; the cut and reveal beat are unchanged');
            } else polish.warn('The revised version rendered worse, so the original is kept');
          } catch (e) {
            if (o.signal.aborted) throw e;
            polish.warn('The revised version failed to render, so the original is kept');
          }
        }
      }
    }
  }

  const checks = checkTimeline(tl);
  if (shot.blank) checks.push({ label: 'Footage visible', status: 'fail', detail: `${shot.blank} of ${shot.frames.length} test frames look blank` });
  else checks.push({ label: 'Footage visible', status: 'pass', detail: `Real footage detected in all ${shot.frames.length} test frames` });
  if (notes.length) step('Notes', 'warn', notes.join(' '));

  const edit: EditProject = { timeline: tl, checks, notes, model: use, referenceBrief: refBrief, review };
  const data: VideoData = {
    code: timelineCode(tl),
    title: tl.title,
    subtitle: '',
    summary: `${tl.shots.length} shots cut from ${tl.sources.map((x) => x.name).join(' and ')}${tl.audio ? ` to ${tl.audio.name}` : ''}${tl.reference ? `, paced like ${tl.reference.name}` : ''}. Reveal "${tl.texts.find((t) => t.kind === 'reveal')?.text}" lands on beat ${tl.reveal.beat + 1}.`,
    duration: tl.duration,
    aspect,
    fps: 60,
    palette: { bg: '#000000', ink: tl.style.ink, accent: tl.style.accent },
    images: [],
    kit: null,
    issues: review.issues,
    frames: [shot.frames[0], shot.frames[1], shot.frames[3]].filter(Boolean),
    edit,
  };
  const passed = checks.filter((c) => c.status === 'pass').length;
  return {
    summary: `${tl.title} · ${tl.duration}s ${aspect} · ${tl.shots.length} shots · reveal on beat ${tl.reveal.beat + 1} · ${passed}/${checks.length} checks passed`,
    data,
    score: review.score,
  };
}
