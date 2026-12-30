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

export type ProceduralAudioPreset = 'cinematic' | 'ambient' | 'pulse' | 'none';

/**
 * Deterministic stereo soundtrack synthesizer (44.1 kHz AudioBuffer) for prompt-to-video
 * animations when no external song/reference audio was attached, so previews & MP4 exports
 * have clean beat-locked stereo sound instead of unexpected silence.
 */
export function synthesizeProceduralAudio(
  durationSec: number,
  bpm = 116,
  preset: ProceduralAudioPreset = 'cinematic',
): AudioBuffer | null {
  if (preset === 'none' || durationSec <= 0.2 || typeof AudioContext === 'undefined') return null;
  const sr = 44100;
  const total = Math.max(1, Math.floor(Math.min(65, durationSec) * sr));
  const actx = new OfflineAudioContext(2, total, sr);
  const buf = actx.createBuffer(2, total, sr);
  const L = buf.getChannelData(0);
  const R = buf.getChannelData(1);
  const period = 60 / Math.max(60, Math.min(180, bpm || 116));

  // D minor / F major cinematic chord progression (Hz): Dm9 -> Bbmaj7 -> Fmaj7 -> Csus4
  const chords = [
    [146.83, 220.0, 261.63, 329.63],
    [116.54, 174.61, 220.0, 293.66],
    [174.61, 220.0, 261.63, 329.63],
    [130.81, 196.0, 261.63, 293.66],
  ];
  let noiseSeed = 2463534242;
  const nextNoise = () => {
    noiseSeed ^= noiseSeed << 13;
    noiseSeed ^= noiseSeed >>> 17;
    noiseSeed ^= noiseSeed << 5;
    return ((noiseSeed >>> 0) / 2147483648) - 1;
  };

  for (let i = 0; i < total; i++) {
    const t = i / sr;
    const fadeOut = Math.min(1, Math.max(0, (durationSec - t) / 0.65));
    const fadeIn = Math.min(1, t / 0.28);
    const envMaster = fadeIn * fadeOut;
    const barIdx = Math.floor(t / (period * 4)) % chords.length;
    const chord = chords[barIdx];
    const beatPos = (t % period) / period;
    const beatAge = t % period;

    let l = 0;
    let r = 0;

    if (preset === 'pulse') {
      // Soft sub kick + bass + crisp brushed hat + warm fifth pad
      const kickEnv = Math.exp(-beatAge * 15);
      const kickFreq = 52 + 95 * Math.exp(-beatAge * 36);
      const kick = Math.sin(2 * Math.PI * kickFreq * beatAge) * kickEnv * 0.42;
      const hatAge = t % (period * 0.5);
      const hat = nextNoise() * Math.exp(-hatAge * 55) * 0.06;
      const bass = Math.tanh(Math.sin(2 * Math.PI * (chord[0] * 0.5) * t) * 1.6) * (0.16 + 0.08 * (1 - beatPos));
      const padL = Math.sin(2 * Math.PI * chord[1] * t + 0.2 * Math.sin(t * 1.3)) * 0.07;
      const padR = Math.sin(2 * Math.PI * chord[2] * 1.002 * t - 0.2 * Math.sin(t * 1.1)) * 0.07;
      l = kick + bass + padL + hat * 0.8;
      r = kick + bass + padR - hat * 0.8;
    } else if (preset === 'ambient') {
      // Airy stereo shimmer pad + deep drone
      const drone = Math.sin(2 * Math.PI * (chord[0] * 0.5) * t) * 0.14;
      for (let c = 0; c < chord.length; c++) {
        const f = chord[c];
        const mod = 1 + 0.0025 * Math.sin(t * (0.7 + c * 0.23));
        const s1 = Math.sin(2 * Math.PI * f * mod * t + c);
        const pan = c / (chord.length - 1);
        l += s1 * 0.075 * (1 - pan * 0.45);
        r += s1 * 0.075 * (0.55 + pan * 0.45);
      }
      l += drone;
      r += drone;
    } else {
      // 'cinematic': warm orchestral fifths swell + gentle beat pulse + bell harmonic on downbeats
      const swell = 0.65 + 0.35 * Math.sin((t / Math.max(2, period * 4)) * Math.PI);
      const sub = Math.sin(2 * Math.PI * (chord[0] * 0.5) * t) * 0.15 * swell;
      const pulseHit = Math.sin(2 * Math.PI * (58 + 50 * Math.exp(-beatAge * 26)) * beatAge) * Math.exp(-beatAge * 12) * 0.22;
      const barAge = t % (period * 2);
      const bell = Math.sin(2 * Math.PI * (chord[3] * 2) * barAge) * Math.exp(-barAge * 2.6) * 0.065;
      for (let c = 0; c < chord.length; c++) {
        const f = chord[c];
        const v1 = Math.sin(2 * Math.PI * f * t) + 0.3 * Math.sin(2 * Math.PI * f * 2 * t);
        const pan = c % 2 === 0 ? 0.7 : 0.3;
        l += v1 * 0.052 * swell * pan;
        r += v1 * 0.052 * swell * (1 - pan + 0.35);
      }
      l += sub + pulseHit + bell * 0.85;
      r += sub + pulseHit + bell * 1.05;
    }

    L[i] = Math.max(-0.92, Math.min(0.92, l * envMaster));
    R[i] = Math.max(-0.92, Math.min(0.92, r * envMaster));
  }
  return buf;
}

/** Encode a 2-channel AudioBuffer into a 16-bit PCM WAV Blob for instant `<audio>` preview playback. */
export function audioBufferToWavBlob(buffer: AudioBuffer): Blob {
  const numCh = Math.min(2, buffer.numberOfChannels);
  const sr = buffer.sampleRate;
  const len = buffer.length;
  const blockAlign = numCh * 2;
  const dataBytes = len * blockAlign;
  const ab = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(ab);
  const writeStr = (off: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i));
  };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + dataBytes, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, numCh, true);
  view.setUint32(24, sr, true);
  view.setUint32(28, sr * blockAlign, true);
  view.setUint16(32, blockAlign, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, dataBytes, true);

  const ch0 = buffer.getChannelData(0);
  const ch1 = numCh > 1 ? buffer.getChannelData(1) : ch0;
  let offset = 44;
  for (let i = 0; i < len; i++) {
    const s0 = Math.max(-1, Math.min(1, ch0[i]));
    view.setInt16(offset, s0 < 0 ? s0 * 0x8000 : s0 * 0x7fff, true);
    offset += 2;
    if (numCh > 1) {
      const s1 = Math.max(-1, Math.min(1, ch1[i]));
      view.setInt16(offset, s1 < 0 ? s1 * 0x8000 : s1 * 0x7fff, true);
      offset += 2;
    }
  }
  return new Blob([ab], { type: 'audio/wav' });
}
