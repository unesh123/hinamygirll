import type { StageImage } from '@/components/motion/code/CodeStage';
import { webBrand, writeMotionCode, type BrandKit, type MotionCode, type MotionCodeInput, type ModelUse, type TaskProgress } from '@/lib/agent';
import { assetFile, getStoredOrRemoteAsset } from '@/lib/assetStore';
import { getDepthProfile } from '@/lib/depth';
import type { EditProject } from '@/lib/editTool';
import type { Artifact, Attachment, Depth } from '@/lib/types';
import { analyzeAudio, beatGrid, type ProceduralAudioPreset } from '@/motion/audio';
import { brandFonts, brandImages, guessKind, imageSize, imagesToData, sized, stageBrand, type ImageData } from '@/motion/code/assets';
import { testRender } from '@/motion/code/headless';
import { scoreCapturedFrames } from '@/motion/code/hinaQa';
import { analyzeReference, referenceBrief, type Reference } from '@/motion/code/reference';
import { ASPECTS, compSize, type Aspect } from '@/motion/model';

export interface VideoBeatGrid {
  bpm: number;
  beats: number[];
  percHits?: number[];
  energy30fps?: number[];
  energy: number[];
  duration: number;
  downbeats?: number[];
  drops?: number[];
}

export interface VideoData {
  code: string;
  title: string;
  subtitle: string;
  summary: string;
  duration: number;
  aspect: Aspect;
  fps: number;
  palette: { bg: string; ink: string; accent: string };
  images: ImageData[];
  kit: BrandKit | null;
  issues: string[];
  frames: { t: number; url: string; label?: string }[];
  edit?: EditProject;
  audioAssetId?: string;
  audioName?: string;
  referenceAssetId?: string;
  referenceName?: string;
  audioPreset?: ProceduralAudioPreset;
  grid?: VideoBeatGrid | null;
  model?: ModelUse | null;
}

export interface VideoMedia {
  images: StageImage[];
  reference: Reference | null;
  referenceAssetId?: string;
  referenceName?: string;
  audioAssetId?: string;
  audioName?: string;
  grid?: VideoBeatGrid | null;
  ingest?: {
    bpm: number;
    beatsEngine?: string;
    cuts?: number[];
    shotPalettes?: { start: number; end: number; palette: string[]; meanLuma: number }[];
    audioWav?: string | null;
  } | null;
  notes: string[];
}

type Raw = Record<string, unknown>;
const FRAMES = 8;
const FALLBACK = { bg: '#0b0b0d', ink: '#f4f3ef', accent: '#ff5a36' };

export const isVideoData = (v: unknown): v is VideoData => typeof (v as VideoData)?.code === 'string' && typeof (v as VideoData)?.duration === 'number';

async function attachmentBlob(a: Attachment): Promise<Blob | null> {
  if (a.assetId) {
    const s = await getStoredOrRemoteAsset(a.assetId, a.name, a.type);
    if (s) return assetFile(s);
  }
  return a.dataUrl ? (await fetch(a.dataUrl)).blob() : null;
}

/** Turns the images and the timing-reference video the user attached in chat into scene images and a measured reference. */
export async function prepareMedia(
  attachments: Attachment[],
  signal: AbortSignal,
  onStatus?: (label: string) => void,
): Promise<VideoMedia> {
  const notes: string[] = [];
  const images: StageImage[] = [];
  for (const a of attachments.filter((x) => x.error)) notes.push(`${a.name} was not used: ${a.error}`);
  const ok = attachments.filter((x) => !x.error);
  for (const a of ok.filter((x) => x.type.startsWith('image/')).slice(0, 8)) {
    const raw = await attachmentBlob(a);
    if (!raw) {
      notes.push(`${a.name} is no longer stored in this browser; attach it again.`);
      continue;
    }
    const kind = a.role === 'logo' ? 'logo' : guessKind(a, images.some((im) => im.kind === 'logo'));
    images.push({ name: a.name.replace(/\.[^.]+$/, ''), kind, blob: await sized(raw), source: 'upload' });
  }
  let reference: Reference | null = null;
  let audioAssetId: string | undefined;
  let audioName: string | undefined;
  let grid: VideoBeatGrid | null = null;
  const videos = ok.filter((x) => x.type.startsWith('video/'));
  const video = videos.find((x) => x.role === 'reference') ?? videos.find((x) => x.role !== 'soundtrack');
  const explicitAudio = ok.find((x) => x.type.startsWith('audio/'));
  const soundSource = explicitAudio ?? video;
  const serverAssetId = video?.backendAssetId || (video?.assetId?.startsWith('asset-') ? video.assetId : undefined);
  // ALWAYS lock reference song ID immediately — never let a decode hiccup fall back to synthetic music!
  if (soundSource) {
    audioAssetId = soundSource.assetId || soundSource.backendAssetId;
    audioName = soundSource.name;
  }

  if (video) onStatus?.(`Loading & measuring ${video.name}…`);

  // Run browser keyframe analysis, audio decode, and server librosa_hpss ingest IN PARALLEL for fast startup.
  const refTask = (async () => {
    if (!video) return;
    const blob = await attachmentBlob(video);
    if (!blob) {
      notes.push(`${video.name} is no longer stored in this browser; attach it again.`);
      return;
    }
    try {
      reference = await analyzeReference(
        new File([blob], video.name, { type: video.type }),
        (p) => onStatus?.(`Scanning ${video.name} frames (${Math.round(p * 100)}%)…`),
        signal,
      );
    } catch (e) {
      notes.push(`${video.name}: ${(e as Error).message}`);
    }
  })();

  const audioTask = (async () => {
    if (!soundSource || typeof AudioContext === 'undefined') return;
    const sBlob = await attachmentBlob(soundSource);
    if (!sBlob) return;
    const actx = new AudioContext();
    try {
      const analyzed = await analyzeAudio(new File([sBlob], soundSource.name, { type: soundSource.type || 'audio/mpeg' }), actx);
      grid = beatGrid(analyzed);
      audioAssetId = soundSource.assetId || soundSource.backendAssetId;
      audioName = soundSource.name;
    } catch {
      // Video had no decodable audio stream; procedural audio fallback will handle sound.
    } finally {
      await actx.close().catch(() => undefined);
    }
  })();

  let ingestSummary: VideoMedia['ingest'] = null;
  const ingestTask = (async () => {
    if (!serverAssetId) return;
    try {
      const { authHeaders, getBackendUrl } = await import('@/lib/backend');
      const baseUrl = getBackendUrl();
      if (!baseUrl) return;
      const res = await fetch(`${baseUrl}/api/v1/media/ingest`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        signal,
        body: JSON.stringify({ assetId: serverAssetId, includeWhisper: false }),
      });
      if (!res.ok) return;
      const data = (await res.json()) as {
        audioWav?: string | null;
        beats?: { bpm?: number; engine?: string; beats?: number[]; percHits?: number[]; energy30fps?: number[]; energy?: number[] };
        cuts?: { cuts?: number[] };
        shots?: { start: number; end: number; palette?: string[]; meanLuma?: number }[];
        meta?: { duration?: number };
      };
      const b = data.beats;
      ingestSummary = {
        bpm: Number(b?.bpm || 0),
        beatsEngine: b?.engine,
        cuts: Array.isArray(data.cuts?.cuts) ? data.cuts?.cuts : undefined,
        shotPalettes: Array.isArray(data.shots)
          ? data.shots.slice(0, 12).map((s) => ({ start: s.start, end: s.end, palette: s.palette ?? [], meanLuma: Number(s.meanLuma || 0) }))
          : undefined,
        audioWav: data.audioWav ?? null,
      };
      return { data };
    } catch {
      return undefined;
    }
  })();

  const [, , ingestRes] = await Promise.all([refTask, audioTask, ingestTask]);
  const b = ingestRes?.data?.beats;
  if (b && typeof b.bpm === 'number' && b.bpm > 0) {
    const prevGrid = grid as VideoBeatGrid | null;
    const prevRef = reference as Reference | null;
    grid = {
      bpm: b.bpm,
      beats: Array.isArray(b.beats) && b.beats.length ? b.beats : (prevGrid?.beats ?? []),
      percHits: Array.isArray(b.percHits) ? b.percHits : undefined,
      energy30fps: Array.isArray(b.energy30fps) ? b.energy30fps : undefined,
      energy: Array.isArray(b.energy) && b.energy.length ? b.energy : (prevGrid?.energy ?? []),
      duration: Number(ingestRes?.data?.meta?.duration || prevGrid?.duration || prevRef?.duration || 0),
      downbeats: prevGrid?.downbeats,
      drops: prevGrid?.drops,
    };
    if (!explicitAudio) {
      audioAssetId = serverAssetId;
      audioName = video?.name;
    }
  }
  return {
    images,
    reference,
    referenceAssetId: serverAssetId || video?.assetId,
    referenceName: video?.name,
    audioAssetId,
    audioName,
    grid,
    ingest: ingestSummary,
    notes,
  };
}

export async function loadBrand(url: string, signal: AbortSignal) {
  const kit = await webBrand(url, signal);
  return { kit, images: await brandImages(kit) };
}

interface Options {
  args: Raw;
  goal: string;
  prev?: Artifact;
  model: string;
  visionModel: string | null;
  depth?: Depth;
  media: VideoMedia;
  brand: { kit: BrandKit; images: StageImage[] } | null;
  signal: AbortSignal;
  status: (label: string) => void;
  onChars: (n: number) => void;
  onModel: (use: ModelUse) => void;
}

const str = (v: unknown, n = 4000) => (typeof v === 'string' ? v.slice(0, n) : '');

/** Writes a Code-mode animation, test-renders it, repairs errors, then watches its own frames and polishes it. */
export async function makeVideo(o: Options): Promise<{ summary: string; data: VideoData; score?: number }> {
  const profile = getDepthProfile(o.depth);
  const MAX_REPAIRS = profile.maxRepairs;
  const MAX_REVIEWS = profile.maxReviews;
  const prevData = isVideoData(o.prev?.data) ? o.prev.data : null;
  const kit = o.brand?.kit ?? prevData?.kit ?? null;
  const images = [...(o.brand?.images ?? []), ...o.media.images].slice(0, 12);
  const sizes = await Promise.all(images.map((im) => imageSize(im.blob)));
  const ref = o.media.reference;
  const wanted = str(o.args.aspect, 8) as Aspect;
  const refAspect: Aspect | undefined =
    ref?.width && ref?.height
      ? Math.abs(ref.width / ref.height - 1) < 0.15
        ? '1:1'
        : ref.height > ref.width
          ? '9:16'
          : '16:9'
      : undefined;
  const aspect: Aspect = ASPECTS.includes(wanted) ? wanted : (prevData?.aspect ?? refAspect ?? (ref ? '9:16' : '16:9'));
  const { W, H } = compSize(aspect);
  const dur = Number(o.args.duration) || prevData?.duration || (ref ? Math.round(ref.duration) : 15);
  let comp = {
    W,
    H,
    fps: 30,
    duration: Math.max(5, Math.min(60, dur)),
    title: str(o.args.title, 60) || kit?.name || prevData?.title || 'HINA',
    subtitle: kit?.tagline.slice(0, 120) || prevData?.subtitle || '',
    palette: kit?.palette ?? prevData?.palette ?? FALLBACK,
  };
  const brand = stageBrand(kit);
  const fonts = brandFonts(kit);
  const canSee = o.visionModel === o.model;
  const writer = o.model;
  let use: ModelUse | null = null;
  const fixes = o.prev?.fixes?.length ? `\n\nApply these critic fixes:\n- ${o.prev.fixes.join('\n- ')}` : '';
  const grid = o.media.grid ?? prevData?.grid ?? null;
  const audioAssetId = o.media.audioAssetId ?? prevData?.audioAssetId;
  const audioName = o.media.audioName ?? prevData?.audioName;
  const wantsSilent = /\b(silent|no\s+audio|no\s+sound|without\s+sound|mute|muted)\b/i.test(o.goal);
  // Never replace an attached reference song or soundtrack with a synthetic procedural score!
  const audioPreset: ProceduralAudioPreset = wantsSilent || audioAssetId
    ? 'none'
    : /\b(beat|drop|cyber|kinetic|fast|promo|launch|tech|glitch|energy)\b/i.test(o.goal)
      ? 'pulse'
      : /\b(space|ambient|calm|minimal|meditat|aurora)\b/i.test(o.goal)
        ? 'ambient'
        : (prevData?.audioPreset ?? 'cinematic');
  const ingestBrief = o.media.ingest
    ? `\n\nSERVER HPSS INGEST (${o.media.ingest.beatsEngine || 'librosa'}, ${o.media.ingest.bpm.toFixed(1)} BPM`
      + (o.media.ingest.cuts?.length ? `, cuts=${JSON.stringify(o.media.ingest.cuts)}` : '')
      + (o.media.ingest.shotPalettes?.length ? `, dominantPalettes=${JSON.stringify(o.media.ingest.shotPalettes.slice(0, 8))}` : '')
      + (o.media.ingest.audioWav ? `, extractedAudioReady=true` : '')
      + `).`
    : '';
  const newRefAttached = Boolean(
    o.media.referenceAssetId &&
    (!prevData?.referenceAssetId || o.media.referenceAssetId !== prevData.referenceAssetId),
  );
  const revisionLock = prevData && !newRefAttached
    ? `\n\nIMMUTABLE REVISION LOCK: You are refining "${prevData.title}". Keep the EXACT same subject, title concept, language (Devanagari/English), visual style, palette (${prevData.palette.bg}/${prevData.palette.ink}/${prevData.palette.accent}), and reference song. NEVER swap to an unrelated concept like a 3D crystal core or PRISM PULSE.`
    : newRefAttached
      ? `\n\nNEW REFERENCE LOCK: A new reference video "${o.media.referenceName || o.media.referenceAssetId}" is attached. Generate FRESH code strictly matching THIS new reference — do NOT reuse or substitute an older script.`
      : '';
  const base: MotionCodeInput = {
    prompt: (str(o.args.prompt) || o.goal) + revisionLock + fixes,
    code: newRefAttached ? '' : (prevData?.code ?? ''),
    comp,
    audio: grid
      ? {
          name: audioName ?? 'soundtrack',
          bpm: grid.bpm,
          beats: grid.beats.slice(0, 120).map((b) => Math.round(b * 1000) / 1000),
          percHits: grid.percHits?.slice(0, 90).map((b) => Math.round(b * 1000) / 1000),
          energy: (grid.energy30fps ?? grid.energy).slice(0, 180).map((e) => Math.round(e * 100) / 100),
          duration: grid.duration,
          drops: grid.drops,
          downbeats: grid.downbeats,
        }
      : null,
    clips: 0,
    images: images.map((im, i) => ({ name: im.name, kind: im.kind, width: sizes[i][0], height: sizes[i][1] })),
    brand,
    reference: ref ? { brief: referenceBrief(ref, grid?.percHits ?? grid?.beats ?? null) + ingestBrief, frames: ref.frames } : undefined,
    depth: profile.id,
    model: writer,
  };
  const progress = (p: TaskProgress) => p.chars && o.onChars(p.chars);
  const write = async (extra: Partial<MotionCodeInput>) => {
    const out = await writeMotionCode({ ...base, comp, ...extra }, progress, o.signal);
    use ??= out.use;
    if (out.use.fallback) use = out.use;
    o.onModel(use);
    return out;
  };
  const times = () => Array.from({ length: FRAMES }, (_, i) => Math.round(((i + 0.5) / FRAMES) * comp.duration * 100) / 100);
  const adopt = (out: MotionCode) => {
    comp = { ...comp, title: out.title || comp.title, duration: out.duration ?? comp.duration, palette: out.palette ?? comp.palette };
  };
  const test = (code: string) => testRender({ code, comp, images, brand, fonts, times: times(), audio: grid }, o.signal);

  const bestOfN = !prevData && profile.bestOfN > 1 ? profile.bestOfN : 1;
  let out: MotionCode;
  let run: Awaited<ReturnType<typeof test>>;
  let winnerNote = '';
  if (bestOfN > 1) {
    let completed = 0;
    o.status(`Generating ${bestOfN} candidates (${profile.label} best-of-${bestOfN} · 0/${bestOfN} done)`);
    const seeds = Array.from({ length: bestOfN }, (_, idx) => idx + 1);
    const candidates: { seed: number; out: MotionCode; run: Awaited<ReturnType<typeof test>>; qaScore: number }[] = [];
    for (let i = 0; i < seeds.length; i += 3) {
      const batch = seeds.slice(i, i + 3);
      const settled = await Promise.allSettled(
        batch.map(async (seed) => {
          const candOut = await write({ variantSeed: seed });
          const candRun = await testRender({
            code: candOut.code,
            comp: { ...comp, title: candOut.title || comp.title, duration: candOut.duration ?? comp.duration, palette: candOut.palette ?? comp.palette },
            images,
            brand,
            fonts,
            times: times(),
            audio: grid,
          }, o.signal);
          if (candRun.error) {
            completed++;
            o.status(`Best-of-${bestOfN} · candidate #${seed} failed render (${completed}/${bestOfN} done)`);
            return null;
          }
          const qa = await scoreCapturedFrames(candRun.frames).catch(() => null);
          const qaScore = qa?.overall ?? 7.0;
          completed++;
          o.status(`Best-of-${bestOfN} · candidate #${seed} scored ${qaScore.toFixed(1)}/10 (${completed}/${bestOfN} done)`);
          return { seed, out: candOut, run: candRun, qaScore };
        }),
      );
      for (const s of settled) {
        if (s.status === 'fulfilled' && s.value) candidates.push(s.value);
      }
      if (o.signal.aborted) throw new DOMException('Stopped', 'AbortError');
    }
    if (candidates.length > 0) {
      candidates.sort((a, b) => b.qaScore - a.qaScore);
      const win = candidates[0];
      out = win.out;
      run = win.run;
      adopt(out);
      winnerNote = `best-of-${bestOfN} winner #${win.seed} (QA ${win.qaScore.toFixed(1)}/10)`;
      o.status(`Selected ${winnerNote} · entering polish rounds`);
    } else {
      out = await write({});
      adopt(out);
      o.status('Test-rendering the script');
      run = await test(out.code);
    }
  } else {
    o.status(prevData ? 'Rewriting the animation script' : 'Writing the animation script');
    out = await write({});
    adopt(out);
    o.status('Test-rendering the script');
    run = await test(out.code);
  }
  for (let i = 1; run.error && i <= MAX_REPAIRS; i++) {
    o.status(`Fixing a render error (attempt ${i} of ${MAX_REPAIRS})`);
    out = await write({ code: out.code, error: run.error.message, line: run.error.line });
    adopt(out);
    run = await test(out.code);
  }
  if (run.error) throw new Error(`The animation kept failing to render: ${run.error.message}`);

  let score: number | undefined;
  let issues: string[] = [];
  let frames = run.frames;
  // Never throw away a working rendered video because a late polish round ran slow!
  // Reserve headroom under director.ts's 300s hard cap so we always return the best valid render.
  const reviewDeadline = Date.now() + (profile.id === 'fast' ? 45_000 : 120_000);
  const safeReviews = Math.min(MAX_REVIEWS, profile.id === 'fast' ? 1 : 2);
  for (let round = 1; canSee && round <= safeReviews; round++) {
    if (Date.now() >= reviewDeadline) {
      o.status('Time budget reached — shipping best verified render');
      break;
    }
    o.status(`Measuring & scoring rendered frames · round ${round}/${safeReviews}`);
    const qa = await scoreCapturedFrames(frames).catch(() => null);
    const qaNotes = qa && !qa.pass
      ? `\n\nDETERMINISTIC VISUAL QA (overall ${qa.overall}/10, target=${profile.qaTarget}/10, pass=${qa.pass}, categories=${JSON.stringify(qa.categories)}):\n`
        + qa.findings.slice(0, 6).map((f) => `- t=${f.t.toFixed(2)}s [${f.category} ${f.score}/10] ${f.metric}=${JSON.stringify(f.value)} target=${JSON.stringify(f.target)} fix=${JSON.stringify(f.fix)}`).join('\n')
      : '';
    let rev: MotionCode;
    try {
      const roundTimeoutMs = Math.max(15_000, Math.min(90_000, reviewDeadline - Date.now()));
      rev = await Promise.race([
        write({
          code: out.code,
          prompt: (qaNotes ? base.prompt + qaNotes : base.prompt),
          review: { round, frames },
        }),
        new Promise<MotionCode>((_, reject) =>
          window.setTimeout(() => reject(new Error('polish round budget reached')), roundTimeoutMs),
        ),
      ]);
    } catch {
      o.status('Polish round skipped — keeping verified render from earlier round');
      break;
    }
    const rawScore = rev.score;
    score = qa ? (rawScore != null ? Math.min(rawScore, qa.overall) : qa.overall) : rawScore;
    issues = [
      ...(qa?.findings.slice(0, 3).map((f) => `t=${f.t.toFixed(2)}s [${f.category} ${f.score}/10]: ${f.metric}`) ?? []),
      ...rev.issues,
    ].slice(0, 6);
    if ((qa?.pass !== false && (rev.done || (score ?? 0) >= profile.qaTarget)) || rev.code === out.code || round === safeReviews) break;
    o.status(`Polishing from deterministic QA notes · round ${round}/${safeReviews}`);
    const prevComp = comp;
    adopt(rev);
    const next = await test(rev.code);
    if (next.error) {
      comp = prevComp;
      break;
    }
    out = rev;
    frames = next.frames;
  }

  // Compound quality over time: save verified high-scoring shots (QA >= 8.5) into the Shot Example Library.
  if (typeof score === 'number' && score >= 8.5) {
    void (async () => {
      try {
        const { authHeaders, getBackendUrl } = await import('@/lib/backend');
        const baseUrl = getBackendUrl();
        if (!baseUrl) return;
        await fetch(`${baseUrl}/api/v1/motion/examples`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', ...authHeaders() },
          body: JSON.stringify({
            title: comp.title,
            prompt: str(o.args.prompt) || o.goal,
            code: out.code,
            qaScore: score,
            aspect,
            duration: comp.duration,
          }),
        });
      } catch {
        /* non-fatal */
      }
    })();
  }

  const data: VideoData = {
    code: out.code,
    title: comp.title,
    subtitle: comp.subtitle,
    summary: out.summary,
    duration: comp.duration,
    aspect,
    fps: comp.fps,
    palette: comp.palette,
    images: await imagesToData(images),
    kit,
    issues,
    frames: frames.filter((_, i) => i % 2 === 1),
    audioAssetId,
    audioName,
    referenceAssetId: o.media.referenceAssetId ?? prevData?.referenceAssetId,
    referenceName: o.media.referenceName ?? prevData?.referenceName,
    audioPreset,
    grid,
    model: use,
  };
  const soundBit = audioName ? `synced to ${audioName}` : audioPreset !== 'none' ? `${audioPreset} stereo score` : 'silent';
  const bits = [`${comp.duration}s ${aspect}`, soundBit, winnerNote, images.length ? `${images.length} image${images.length > 1 ? 's' : ''}` : '', ref ? 'matched to your reference' : '', kit ? `${kit.name || 'brand'} palette and fonts` : ''].filter(Boolean);
  return { summary: `${comp.title} · ${bits.join(' · ')}`, data, score };
}
