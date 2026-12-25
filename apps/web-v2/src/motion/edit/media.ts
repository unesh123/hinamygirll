import { analyzeAudio, beatGrid } from '@/motion/audio';
import { assetFile, getAsset } from '@/lib/assetStore';
import type { EditTimeline } from '@/motion/edit/timeline';

export interface Soundtrack {
  name: string;
  buffer: AudioBuffer;
  bpm: number;
  beats: number[];
  strength: number[];
  duration: number;
}

const WIN = 1024;

/** Decodes a song (or a video's sound), finds its beat grid, and scores how hard each beat hits. */
export async function analyzeSoundtrack(file: File): Promise<Soundtrack> {
  const ctx = new AudioContext();
  try {
    const a = await analyzeAudio(file, ctx).catch(() => {
      throw new Error(`HINA couldn't read any sound in ${file.name}. Use an MP3, WAV or M4A, or a video with an AAC audio track.`);
    });
    const grid = beatGrid(a);
    const data = a.buffer.getChannelData(0);
    const rate = a.buffer.sampleRate;
    const rms: number[] = [];
    for (let i = 0; i + WIN <= data.length; i += WIN) {
      let e = 0;
      for (let j = i; j < i + WIN; j++) e += data[j] * data[j];
      rms.push(Math.sqrt(e / WIN));
    }
    const flux = rms.map((e, i) => Math.max(0, e - (rms[i - 1] ?? e)));
    const at = (t: number) => Math.max(0, Math.min(rms.length - 1, Math.round((t * rate) / WIN)));
    const near = Math.max(1, Math.round((0.06 * rate) / WIN));
    const raw = grid.beats.map((b) => {
      const c = at(b);
      let hit = 0;
      for (let k = Math.max(0, c - near); k <= Math.min(flux.length - 1, c + near); k++) hit = Math.max(hit, flux[k]);
      return hit * 2 + rms[c];
    });
    const max = Math.max(1e-6, ...raw);
    return { name: file.name, buffer: a.buffer, bpm: grid.bpm, beats: grid.beats, strength: raw.map((v) => v / max), duration: a.buffer.duration };
  } finally {
    void ctx.close();
  }
}

/** Picks where the edit starts in the song: on a beat, with strong hits at the open and in the reveal zone. */
export function pickOffset(s: Soundtrack, duration: number, wanted?: number) {
  const fits = s.beats.map((b, i) => ({ b, i })).filter(({ b }) => b + duration <= s.duration + 0.05);
  if (!fits.length) return 0;
  if (wanted != null && Number.isFinite(wanted)) return fits.reduce((x, y) => (Math.abs(y.b - wanted) < Math.abs(x.b - wanted) ? y : x)).b;
  let best = fits[0];
  let bestScore = -1;
  for (const f of fits) {
    let sum = 0, n = 0, late = 0;
    for (let j = f.i; j < s.beats.length && s.beats[j] < f.b + duration; j++) {
      const rel = (s.beats[j] - f.b) / duration;
      sum += s.strength[j];
      n++;
      if (rel > 0.6 && rel < 0.88) late = Math.max(late, s.strength[j]);
    }
    const score = sum / Math.max(1, n) + s.strength[f.i] * 0.6 + late * 0.9;
    if (score > bestScore) {
      bestScore = score;
      best = f;
    }
  }
  return best.b;
}

/** The song's beats inside the edit window, in edit time, plus which of them are accents (the hardest ~third). */
export function editGrid(s: Soundtrack | null, offset: number, duration: number) {
  if (!s) {
    const beats = Array.from({ length: Math.floor(duration / 0.5) }, (_, i) => i * 0.5);
    return { bpm: 120, beats, accents: beats.map((_, i) => i).filter((i) => i % 4 === 0) };
  }
  const idx = s.beats.map((b, i) => ({ t: b - offset, i })).filter((x) => x.t > -0.01 && x.t < duration);
  const beats = idx.map((x) => Math.max(0, Math.round(x.t * 1000) / 1000));
  const str = idx.map((x) => s.strength[x.i]);
  const sorted = [...str].sort((a, b) => b - a);
  const cut = sorted[Math.max(0, Math.floor(sorted.length * 0.35) - 1)] ?? 1;
  return { bpm: s.bpm, beats, accents: str.map((v, i) => (v >= cut ? i : -1)).filter((i) => i >= 0) };
}

/** The exact stretch of the song that plays under the edit, with a click-free start and a short fade at the end. */
export function sliceAudio(buffer: AudioBuffer, offset: number, duration: number): AudioBuffer {
  const rate = buffer.sampleRate;
  const start = Math.round(offset * rate);
  const length = Math.round(duration * rate);
  const out = new AudioBuffer({ length, numberOfChannels: buffer.numberOfChannels, sampleRate: rate });
  const fadeIn = Math.round(0.008 * rate);
  const fadeOut = Math.round(0.35 * rate);
  for (let c = 0; c < buffer.numberOfChannels; c++) {
    const src = buffer.getChannelData(c);
    const dst = out.getChannelData(c);
    for (let i = 0; i < length; i++) {
      const v = src[start + i] ?? 0;
      const g = Math.min(1, i / fadeIn, (length - i) / fadeOut);
      dst[i] = v * g;
    }
  }
  return out;
}

/** 16-bit PCM WAV, so the sliced soundtrack can be played back or handed to Motion Studio as a normal file. */
export function wavFile(b: AudioBuffer, name: string): File {
  const ch = b.numberOfChannels, rate = b.sampleRate, n = b.length;
  const view = new DataView(new ArrayBuffer(44 + n * ch * 2));
  const w = (o: number, s: string) => [...s].forEach((c, i) => view.setUint8(o + i, c.charCodeAt(0)));
  w(0, 'RIFF');
  view.setUint32(4, 36 + n * ch * 2, true);
  w(8, 'WAVE');
  w(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, ch, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * ch * 2, true);
  view.setUint16(32, ch * 2, true);
  view.setUint16(34, 16, true);
  w(36, 'data');
  view.setUint32(40, n * ch * 2, true);
  const chans = Array.from({ length: ch }, (_, c) => b.getChannelData(c));
  let o = 44;
  for (let i = 0; i < n; i++)
    for (let c = 0; c < ch; c++) {
      const v = Math.max(-1, Math.min(1, chans[c][i]));
      view.setInt16(o, v < 0 ? v * 0x8000 : v * 0x7fff, true);
      o += 2;
    }
  return new File([view], name.replace(/\.[^.]+$/, '') + '-edit.wav', { type: 'audio/wav' });
}

/** A few small stills from a clip so a seeing model can pick strong moments to cut to. */
export function clipStills(file: File, times: number[]): Promise<{ t: number; url: string }[]> {
  return new Promise((resolve) => {
    const v = document.createElement('video');
    const url = URL.createObjectURL(file);
    const out: { t: number; url: string }[] = [];
    const c = document.createElement('canvas');
    const end = () => {
      clearTimeout(timer);
      v.removeAttribute('src');
      URL.revokeObjectURL(url);
      resolve(out);
    };
    const timer = setTimeout(end, 15000);
    let i = 0;
    const next = () => {
      if (i >= times.length) return end();
      v.currentTime = Math.min(times[i], Math.max(0, v.duration - 0.05));
    };
    v.muted = true;
    v.preload = 'auto';
    v.onloadedmetadata = () => {
      const s = 256 / Math.max(v.videoWidth, v.videoHeight, 1);
      c.width = Math.round(v.videoWidth * s);
      c.height = Math.round(v.videoHeight * s);
      next();
    };
    v.onseeked = () => {
      c.getContext('2d')?.drawImage(v, 0, 0, c.width, c.height);
      out.push({ t: times[i], url: c.toDataURL('image/jpeg', 0.7) });
      i++;
      next();
    };
    v.onerror = end;
    v.src = url;
  });
}

export interface EditMedia {
  clips: File[];
  audio: AudioBuffer | null;
  missing: string[];
}

/** Reloads an edit's footage and soundtrack from project storage, in timeline order, and cuts the song to the edit. */
export async function loadEditMedia(tl: EditTimeline): Promise<EditMedia> {
  const missing: string[] = [];
  const clips: File[] = [];
  for (const s of tl.sources) {
    const a = await getAsset(s.assetId);
    if (a) clips.push(assetFile(a));
    else {
      missing.push(s.name);
      clips.push(new File([], s.name, { type: 'video/mp4' }));
    }
  }
  let audio: AudioBuffer | null = null;
  if (tl.audio) {
    const a = await getAsset(tl.audio.assetId);
    if (!a) missing.push(tl.audio.name);
    else {
      const ctx = new AudioContext();
      try {
        const full = await ctx.decodeAudioData(await a.blob.arrayBuffer());
        audio = sliceAudio(full, tl.audio.offset, tl.duration);
      } catch {
        missing.push(`${tl.audio.name} (sound could not be decoded)`);
      } finally {
        void ctx.close();
      }
    }
  }
  return { clips, audio, missing };
}
