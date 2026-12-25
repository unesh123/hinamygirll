import { authHeaders, getBackendUrl } from '@/lib/backend';

export interface AudioAnalysis {
  name: string;
  buffer: AudioBuffer;
  peaks: Float32Array;
  onsets: number[];
  assetId?: string;
  bpm?: number;
  beats?: number[];
  downbeats?: number[];
  drops?: number[];
  durationSeconds?: number;
  source?: 'librosa' | 'local';
}

/** Peak envelope for drawing plus energy-flux transient detection (~23ms windows, adaptive threshold). */
export async function analyzeAudio(file: File, ctx: AudioContext): Promise<AudioAnalysis> {
  const buffer = await ctx.decodeAudioData(await file.arrayBuffer());
  const data = buffer.getChannelData(0);
  const buckets = 1200;
  const per = Math.max(1, Math.floor(data.length / buckets));
  const peaks = new Float32Array(buckets);
  for (let b = 0; b < buckets; b++) {
    let m = 0;
    for (let i = b * per, end = Math.min(data.length, i + per); i < end; i++) m = Math.max(m, Math.abs(data[i]));
    peaks[b] = m;
  }

  const win = 1024;
  const energies: number[] = [];
  for (let i = 0; i + win <= data.length; i += win) {
    let e = 0;
    for (let j = i; j < i + win; j++) e += data[j] * data[j];
    energies.push(Math.sqrt(e / win));
  }
  const flux = energies.map((e, i) => Math.max(0, e - (energies[i - 1] ?? e)));
  const span = Math.round((0.5 * buffer.sampleRate) / win);
  const onsets: number[] = [];
  let lastT = -1;
  for (let i = 1; i < flux.length - 1; i++) {
    let sum = 0;
    let n = 0;
    for (let k = Math.max(0, i - span); k < Math.min(flux.length, i + span); k++) {
      sum += flux[k];
      n++;
    }
    const thresh = (sum / n) * 1.8 + 0.01;
    const t = (i * win) / buffer.sampleRate;
    if (flux[i] > thresh && flux[i] >= flux[i - 1] && flux[i] >= flux[i + 1] && t - lastT > 0.12) {
      onsets.push(t);
      lastT = t;
    }
  }
  return { name: file.name, buffer, peaks, onsets, durationSeconds: buffer.duration, source: 'local' };
}

/** Upload audio track to backend `/api/v1/music/analyze` for librosa BPM, beats, downbeats, drops & asset ID. */
export async function syncAudioWithBackend(file: File, local: AudioAnalysis): Promise<AudioAnalysis> {
  const form = new FormData();
  form.append('file', file);
  form.append('target_scenes', '6');

  const res = await fetch(`${getBackendUrl()}/api/v1/music/analyze`, {
    method: 'POST',
    headers: authHeaders(),
    body: form,
  });
  if (!res.ok) {
    throw new Error(`Audio analysis failed (${res.status})`);
  }
  const j = (await res.json()) as {
    uploaded_asset_id?: string;
    asset_id?: string;
    bpm?: number;
    duration_seconds?: number;
    beat_times_sec?: number[];
    downbeats_sec?: number[];
    drop_times_sec?: number[];
  };
  const assetId = j.uploaded_asset_id || j.asset_id;
  const beats = Array.isArray(j.beat_times_sec) ? j.beat_times_sec : undefined;
  const downbeats = Array.isArray(j.downbeats_sec) ? j.downbeats_sec : undefined;
  const drops = Array.isArray(j.drop_times_sec) ? j.drop_times_sec : undefined;

  return {
    ...local,
    assetId,
    bpm: typeof j.bpm === 'number' && Number.isFinite(j.bpm) ? j.bpm : local.bpm,
    beats,
    downbeats,
    drops,
    durationSeconds: typeof j.duration_seconds === 'number' ? j.duration_seconds : local.durationSeconds,
    onsets: drops?.length ? drops : beats?.length ? beats : local.onsets,
    source: 'librosa',
  };
}

/** Tempo from librosa or onset-interval voting (70-180 BPM), plus normalized energy envelope for Code Mode. */
export function beatGrid(a: AudioAnalysis): {
  bpm: number;
  beats: number[];
  energy: number[];
  duration: number;
  downbeats?: number[];
  drops?: number[];
} {
  const duration = a.buffer.duration;
  let bpm = typeof a.bpm === 'number' && Number.isFinite(a.bpm) && a.bpm > 0 ? Math.round(a.bpm) : 0;
  if (!bpm) {
    const votes = new Map<number, number>();
    for (let i = 0; i < a.onsets.length; i++) {
      for (let j = i + 1; j < Math.min(a.onsets.length, i + 8); j++) {
        let cand = 60 / (a.onsets[j] - a.onsets[i]);
        while (cand < 70) cand *= 2;
        while (cand > 180) cand /= 2;
        const key = Math.round(cand);
        for (const k of [key - 1, key, key + 1]) votes.set(k, (votes.get(k) ?? 0) + (k === key ? 1 : 0.5));
      }
    }
    bpm = [...votes.entries()].sort((x, y) => y[1] - x[1])[0]?.[0] ?? 120;
  }

  let beats: number[];
  if (a.beats?.length) {
    beats = a.beats.map((t) => Math.round(t * 1000) / 1000);
  } else {
    const period = 60 / bpm;
    let bestPhase = 0;
    let bestScore = -1;
    for (let p = 0; p < period; p += period / 32) {
      let score = 0;
      for (const o of a.onsets) {
        const d = Math.abs(((o - p + period / 2) % period) - period / 2);
        score += Math.max(0, 1 - d / (period * 0.12));
      }
      if (score > bestScore) {
        bestScore = score;
        bestPhase = p;
      }
    }
    beats = [];
    for (let t = bestPhase; t <= duration; t += period) beats.push(Math.round(t * 1000) / 1000);
  }

  const n = 400;
  const per = a.peaks.length / n;
  const raw = Array.from({ length: n }, (_, i) => {
    let m = 0;
    for (let k = Math.floor(i * per); k < Math.floor((i + 1) * per); k++) m = Math.max(m, a.peaks[k]);
    return m;
  });
  const max = Math.max(1e-6, ...raw);
  return {
    bpm,
    beats,
    energy: raw.map((v) => Math.round((v / max) * 1000) / 1000),
    duration,
    downbeats: a.downbeats,
    drops: a.drops,
  };
}
