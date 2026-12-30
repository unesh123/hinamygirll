export interface RefShot {
  start: number;
  end: number;
  color: string;
  luma: number;
  motion: number;
}

export interface Reference {
  name: string;
  duration: number;
  width?: number;
  height?: number;
  step: number;
  shots: RefShot[];
  cuts: number[];
  frames: { t: number; url: string }[];
}

const SW = 64, SH = 36;

function seek(v: HTMLVideoElement, t: number, signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const cleanup = () => {
      clearTimeout(timer);
      v.removeEventListener('seeked', done);
      v.removeEventListener('error', fail);
      signal?.removeEventListener('abort', onAbort);
    };
    const done = () => {
      cleanup();
      resolve();
    };
    const fail = () => {
      cleanup();
      reject(new Error('The video could not be read.'));
    };
    const onAbort = () => {
      cleanup();
      reject(new Error('Analysis cancelled.'));
    };
    const timer = window.setTimeout(() => {
      cleanup();
      resolve();
    }, 4000);
    v.addEventListener('seeked', done);
    v.addEventListener('error', fail);
    signal?.addEventListener('abort', onAbort, { once: true });
    v.currentTime = t;
  });
}

const hex = (r: number, g: number, b: number) => `#${[r, g, b].map((x) => Math.round(x).toString(16).padStart(2, '0')).join('')}`;

/** Samples the clip adaptively (max ~48 frames + 12 keyframes, first 60s): detects cuts, per-shot colour, brightness and motion. */
export async function analyzeReference(file: File, onProgress: (p: number) => void, signal?: AbortSignal): Promise<Reference> {
  const url = URL.createObjectURL(file);
  const v = document.createElement('video');
  v.muted = true;
  v.playsInline = true;
  v.preload = 'auto';
  v.src = url;
  try {
    await new Promise<void>((res, rej) => {
      const t = window.setTimeout(() => rej(new Error('The video took too long to load.')), 15000);
      v.onloadeddata = () => {
        clearTimeout(t);
        res();
      };
      v.onerror = () => {
        clearTimeout(t);
        rej(new Error('This browser cannot open that video format. Try an MP4 or WebM.'));
      };
    });
    const duration = Math.min(60, v.duration || 0);
    if (!duration) throw new Error('That video has no readable length.');
    const step = Math.max(0.1, Math.min(0.4, Math.round((duration / 48) * 20) / 20));
    const small = document.createElement('canvas');
    small.width = SW;
    small.height = SH;
    const sc = small.getContext('2d', { willReadFrequently: true })!;
    const n = Math.floor(duration / step);
    const lumas: Float32Array[] = [];
    const diffs: number[] = [];
    const colors: [number, number, number][] = [];
    let prev: Float32Array | null = null;
    for (let i = 0; i <= n; i++) {
      if (signal?.aborted) throw new Error('Analysis cancelled.');
      await seek(v, Math.min(duration - 0.01, i * step), signal);
      sc.drawImage(v, 0, 0, SW, SH);
      const d = sc.getImageData(0, 0, SW, SH).data;
      const l = new Float32Array(SW * SH);
      let r = 0, g = 0, b = 0;
      for (let p = 0, q = 0; p < d.length; p += 4, q++) {
        r += d[p];
        g += d[p + 1];
        b += d[p + 2];
        l[q] = (0.2126 * d[p] + 0.7152 * d[p + 1] + 0.0722 * d[p + 2]) / 255;
      }
      const px = SW * SH;
      colors.push([r / px, g / px, b / px]);
      let diff = 0;
      if (prev) for (let q = 0; q < px; q++) diff += Math.abs(l[q] - prev[q]);
      diffs.push(prev ? diff / px : 0);
      lumas.push(l);
      prev = l;
      if (i % 5 === 0) onProgress((i / n) * 0.9);
    }

    const cuts: number[] = [];
    for (let i = 1; i < diffs.length; i++) {
      const win = diffs.slice(Math.max(1, i - 10), i + 10).sort((a, b) => a - b);
      const median = win[Math.floor(win.length / 2)] ?? 0;
      const last = cuts[cuts.length - 1] ?? -1;
      if (diffs[i] > 0.09 && diffs[i] > median * 3 && i * step - last >= 0.25) cuts.push(Math.round(i * step * 10) / 10);
    }

    const bounds = [0, ...cuts, duration];
    const shots: RefShot[] = [];
    for (let s = 0; s < bounds.length - 1; s++) {
      const a = Math.round(bounds[s] / step), b = Math.max(a + 1, Math.round(bounds[s + 1] / step));
      let r = 0, g = 0, bl = 0, lu = 0, mo = 0, k = 0;
      for (let i = a; i < Math.min(b, colors.length); i++) {
        r += colors[i][0];
        g += colors[i][1];
        bl += colors[i][2];
        lu += lumas[i].reduce((x, y) => x + y, 0) / lumas[i].length;
        if (i > a) mo += diffs[i];
        k++;
      }
      k = Math.max(1, k);
      shots.push({ start: Math.round(bounds[s] * 10) / 10, end: Math.round(bounds[s + 1] * 10) / 10, color: hex(r / k, g / k, bl / k), luma: lu / k, motion: mo / Math.max(1, k - 1) });
    }

    const picks = shots.length >= 4 ? shots.map((s) => (s.start + s.end) / 2) : Array.from({ length: 6 }, (_, i) => ((i + 0.5) / 6) * duration);
    const chosen = picks.filter((_, i) => i % Math.ceil(picks.length / 12) === 0).slice(0, 12);
    const big = document.createElement('canvas');
    const ratio = v.videoWidth / v.videoHeight || 16 / 9;
    big.width = ratio >= 1 ? 540 : Math.round(540 * ratio);
    big.height = ratio >= 1 ? Math.round(540 / ratio) : 540;
    const bc = big.getContext('2d')!;
    const frames: Reference['frames'] = [];
    for (const [i, t] of chosen.entries()) {
      await seek(v, Math.min(duration - 0.01, t), signal);
      bc.drawImage(v, 0, 0, big.width, big.height);
      frames.push({ t: Math.round(t * 10) / 10, url: big.toDataURL('image/jpeg', 0.82) });
      onProgress(0.9 + ((i + 1) / chosen.length) * 0.1);
    }
    return { name: file.name, duration, width: v.videoWidth || undefined, height: v.videoHeight || undefined, step, shots, cuts, frames };
  } finally {
    URL.revokeObjectURL(url);
    v.removeAttribute('src');
  }
}

const level = (m: number) => (m < 0.015 ? 'still' : m < 0.04 ? 'gentle' : m < 0.08 ? 'moving' : 'fast');

/** Plain-text brief of the measured reference for the model, including how tightly its cuts follow the music. */
export function referenceBrief(ref: Reference, beats: number[] | null): string {
  const avg = ref.shots.length ? ref.duration / ref.shots.length : ref.duration;
  const lines = [
    `"${ref.name}", ${ref.duration.toFixed(1)}s analysed at ${ref.step}s resolution. ${ref.shots.length} shot(s), average shot ${avg.toFixed(2)}s.`,
    `Cut times (s): ${ref.cuts.length ? ref.cuts.join(', ') : 'none (one continuous shot)'}.`,
  ];
  if (beats?.length && ref.cuts.length) {
    const near = ref.cuts.filter((c) => beats.some((b) => Math.abs(b - c) < 0.09)).length;
    lines.push(`${Math.round((near / ref.cuts.length) * 100)}% of cuts land within 90ms of a beat of its soundtrack.`);
  }
  lines.push('Shots (start-end, average colour, brightness 0-1, motion):');
  for (const s of ref.shots.slice(0, 80)) lines.push(`- ${s.start}-${s.end}s ${s.color} b${s.luma.toFixed(2)} ${level(s.motion)}`);
  return lines.join('\n');
}
