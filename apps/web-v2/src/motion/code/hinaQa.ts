/**
 * HINA Deterministic Visual QA Critic (`hinaQa.ts`).
 * Scores 8 rendered frames across 6 objective categories:
 *   composition, safeMargins, contrast (WCAG), motion delta, palette ΔE, legibility.
 * Hard cap: any single category < 6 caps overall score at 7.4.
 * Pass gate: overall >= 8.5 && minCat >= 7.
 */

export interface QaTextItem {
  type: 'text';
  id: string;
  role: string;
  text: string;
  color: string;
  fontPx: number;
  bbox: { x: number; y: number; w: number; h: number };
  maxLineChars: number;
  holdSec: number;
  wordCount?: number;
}

export interface QaFinding {
  category: string;
  t: number;
  id?: string;
  metric: string;
  value: unknown;
  target: unknown;
  score: number;
  fix: Record<string, unknown> | null;
}

export interface QaReport {
  overall: number;
  pass: boolean;
  categories: Record<string, number>;
  times: number[];
  findings: QaFinding[];
}

export interface CodePatch {
  findings?: number[];
  t?: number;
  category?: string;
  why?: string;
  find: string;
  replace: string;
}

const SAFE = { top: 0.08, bottom: 0.2, left: 0.06, right: 0.06, rightUI: 0.14, rightUIFromY: 0.45 };
const clamp = (x: number, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
const lin = (x: number, x0: number, x1: number, y0: number, y1: number) => y0 + (y1 - y0) * clamp((x - x0) / (x1 - x0));
const r2 = (x: number) => Math.round(x * 100) / 100;
const toLin = (c: number) => { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
const relLum = (r: number, g: number, b: number) => 0.2126 * toLin(r) + 0.7152 * toLin(g) + 0.0722 * toLin(b);
const cRatio = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);

function lab(r: number, g: number, b: number): [number, number, number] {
  const R = toLin(r), G = toLin(g), B = toLin(b);
  const f = (v: number) => (v > 0.008856 ? Math.cbrt(v) : 7.787 * v + 16 / 116);
  const x = f((R * 0.4124 + G * 0.3576 + B * 0.1805) / 0.95047);
  const y = f(R * 0.2126 + G * 0.7152 + B * 0.0722);
  const z = f((R * 0.0193 + G * 0.1192 + B * 0.9505) / 1.08883);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}
const dE = (a: [number, number, number], b: [number, number, number]) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

function hex2rgb(h: string): [number, number, number] | null {
  if (typeof h !== 'string') return null;
  let m = h.trim().replace('#', '');
  if (m.length === 3) m = m.split('').map((c) => c + c).join('');
  return /^[0-9a-f]{6}$/i.test(m) ? [parseInt(m.slice(0, 2), 16), parseInt(m.slice(2, 4), 16), parseInt(m.slice(4, 6), 16)] : null;
}

const rgb2hex = (c: [number, number, number]) => '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('').toUpperCase();

export function pickSampleTimes(duration: number, cuts: number[] = [], fps = 30, n = 8): number[] {
  return Array.from({ length: n }, (_, i) => {
    let t = ((i + 0.5) / n) * duration;
    for (const c of cuts) if (Math.abs(t - c) < 3 / fps) t = c + 3 / fps;
    return r2(Math.min(t, Math.max(0.05, duration - 2 / fps)));
  });
}

const FORBIDDEN = /\bMath\.random\b|\bDate\.now\b|\bnew Date\b|\bperformance\.now\b|\brequestAnimationFrame\b|\bsetTimeout\b|\bsetInterval\b|\bfetch\b|\bimport\s*\(/;

export function applyDeterministicPatches(
  src: string,
  patches: CodePatch[],
): { src: string; rejected: { p: CodePatch | null; reason: string }[]; compiled: boolean } {
  let out = src;
  const rejected: { p: CodePatch | null; reason: string }[] = [];
  for (const p of patches || []) {
    if (!p.find || typeof p.replace !== 'string') {
      rejected.push({ p, reason: 'missing find/replace' });
      continue;
    }
    const n = out.split(p.find).length - 1;
    if (n !== 1) {
      rejected.push({ p, reason: n === 0 ? 'find string not found' : `find string matches ${n} times` });
      continue;
    }
    if (FORBIDDEN.test(p.replace)) {
      rejected.push({ p, reason: 'non-deterministic or async API in replace' });
      continue;
    }
    out = out.replace(p.find, () => p.replace);
  }
  try {
    // eslint-disable-next-line no-new-func
    new Function(out + '\n;return typeof render === "function" ? render : null;');
  } catch (e) {
    return { src, rejected: [...rejected, { p: null, reason: `patched code has SyntaxError: ${(e as Error).message}` }], compiled: false };
  }
  return { src: out, rejected, compiled: true };
}

/** Lightweight deterministic scoring over pre-captured frame image data URLs (safe in browser without re-rendering). */
export async function scoreCapturedFrames(
  frames: { t: number; url: string }[],
  itemsByFrame?: QaTextItem[][],
): Promise<QaReport> {
  if (!frames.length) {
    return { overall: 0, pass: false, categories: { composition: 0, motion: 0, palette: 0 }, times: [], findings: [] };
  }
  const SW = 180, SH = 320;
  const cv = document.createElement('canvas');
  cv.width = SW;
  cv.height = SH;
  const ctx = cv.getContext('2d', { willReadFrequently: true });
  if (!ctx) {
    return { overall: 0, pass: false, categories: {}, times: frames.map((f) => f.t), findings: [] };
  }

  const analyzed: { t: number; lum: Float32Array; density: number; cx: number; cy: number; imbalance: number; palette: { lab: [number, number, number]; hex: string; w: number }[] }[] = [];
  for (const f of frames) {
    const img = await new Promise<HTMLImageElement | null>((resolve) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => resolve(null);
      el.src = f.url;
    });
    if (!img) continue;
    ctx.clearRect(0, 0, SW, SH);
    ctx.drawImage(img, 0, 0, SW, SH);
    const d = ctx.getImageData(0, 0, SW, SH).data;
    const lum = new Float32Array(SW * SH);
    const samples: { rgb: [number, number, number]; lab: [number, number, number] }[] = [];
    for (let i = 0, p = 0; i < d.length; i += 4, p++) {
      lum[p] = 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2];
      if (p % 6 === 0) samples.push({ rgb: [d[i], d[i + 1], d[i + 2]], lab: lab(d[i], d[i + 1], d[i + 2]) });
    }
    let tot = 0, cx = 0, cy = 0, left = 0, right = 0;
    for (let y = 1; y < SH - 1; y++) {
      for (let x = 1; x < SW - 1; x++) {
        const i = y * SW + x;
        const gx = -lum[i - SW - 1] - 2 * lum[i - 1] - lum[i + SW - 1] + lum[i - SW + 1] + 2 * lum[i + 1] + lum[i + SW + 1];
        const gy = -lum[i - SW - 1] - 2 * lum[i - SW] - lum[i - SW + 1] + lum[i + SW - 1] + 2 * lum[i + SW] + lum[i + SW + 1];
        const m = Math.hypot(gx, gy) / 1442;
        tot += m; cx += m * x; cy += m * y;
        if (x < SW / 2) left += m; else right += m;
      }
    }
    const n = (SW - 2) * (SH - 2);
    // Deterministic 4-centroid palette summary
    samples.sort((a, b) => a.lab[0] - b.lab[0]);
    const k = 4;
    const palette = Array.from({ length: k }, (_, idx) => {
      const s = samples[Math.min(samples.length - 1, Math.floor(((idx + 0.5) / k) * samples.length))];
      return s ? { lab: s.lab, hex: rgb2hex(s.rgb), w: 1 / k } : { lab: [0, 0, 0] as [number, number, number], hex: '#000000', w: 1 / k };
    });
    analyzed.push({
      t: f.t,
      lum,
      density: tot / n,
      cx: tot ? cx / tot / SW : 0.5,
      cy: tot ? cy / tot / SH : 0.5,
      imbalance: tot ? Math.abs(left - right) / tot : 0,
      palette,
    });
  }

  const cat: Record<string, number[]> = { composition: [], motion: [], palette: [], safeMargins: [], contrast: [], legibility: [] };
  const findings: QaFinding[] = [];
  const pushScore = (category: string, f: QaFinding) => {
    cat[category].push(f.score);
    if (f.score < 8.5) findings.push({ ...f, score: r2(f.score) });
  };

  analyzed.forEach((F, idx) => {
    const pts = [[1 / 3, 1 / 3], [2 / 3, 1 / 3], [1 / 3, 2 / 3], [2 / 3, 2 / 3], [0.5, 0.5]];
    const dist = Math.min(...pts.map(([x, y]) => Math.hypot(F.cx - x, (F.cy - y) * (16 / 9)) / 2.04));
    const sComp = Math.min(
      lin(dist, 0.08, 0.3, 10, 5),
      lin(F.imbalance, 0.45, 0.8, 10, 6),
      F.density < 0.012 ? lin(F.density, 0.004, 0.012, 5, 10) : lin(F.density, 0.16, 0.3, 10, 5),
    );
    pushScore('composition', {
      category: 'composition',
      t: F.t,
      metric: 'centroid/balance/density',
      value: { cx: r2(F.cx), cy: r2(F.cy), imbalance: r2(F.imbalance), density: +F.density.toFixed(4) },
      target: { imbalanceMax: 0.45, density: [0.012, 0.16] },
      score: sComp,
      fix: F.density < 0.012 ? { action: 'addLayer', hint: 'background texture/secondary visual element' } : { action: 'rebalanceHero' },
    });

    if (idx > 0) {
      let diff = 0;
      const prev = analyzed[idx - 1];
      for (let i = 0; i < F.lum.length; i++) diff += Math.abs(F.lum[i] - prev.lum[i]);
      const motionPct = (diff / F.lum.length / 255) * 100;
      const sMot = motionPct < 1.2 ? lin(motionPct, 0, 1.2, 4, 10) : 10;
      pushScore('motion', {
        category: 'motion',
        t: F.t,
        metric: 'frameToFrameLumaDelta%',
        value: r2(motionPct),
        target: '>= 1.2% across sample gap',
        score: sMot,
        fix: motionPct < 1.2 ? { action: 'addMotion', hint: 'increase camera push, scene switch, or element choreography' } : null,
      });

      const palDelta = F.palette.reduce((sum, p, pi) => sum + dE(p.lab, prev.palette[pi].lab), 0) / F.palette.length;
      const sPal = palDelta < 2.5 ? lin(palDelta, 0, 2.5, 6, 9) : 10;
      pushScore('palette', {
        category: 'palette',
        t: F.t,
        metric: 'paletteProgressionDeltaE',
        value: r2(palDelta),
        target: '>= 2.5 across scenes',
        score: sPal,
        fix: palDelta < 2.5 ? { action: 'introduceColorShifts', hint: 'shift hue/warmth across acts' } : null,
      });
    }

    const items = itemsByFrame?.[idx] ?? [];
    for (const it of items) {
      const bb = it.bbox;
      const over = Math.max(SAFE.left * 1080 - bb.x, bb.x + bb.w - (1 - SAFE.right) * 1080, SAFE.top * 1920 - bb.y, bb.y + bb.h - (1 - SAFE.bottom) * 1920, 0);
      pushScore('safeMargins', {
        category: 'safeMargins',
        t: F.t,
        id: it.id,
        metric: 'overflowPx',
        value: Math.round(over),
        target: 0,
        score: over <= 0 ? 10 : Math.max(3, 10 - (over / 19.2) * 1.5),
        fix: over > 0 ? { action: 'moveInsideSafeMargins', overflowPx: Math.round(over) } : null,
      });
      const rgb = hex2rgb(it.color);
      if (rgb) {
        const cr = cRatio(relLum(...rgb), 0.05);
        pushScore('contrast', {
          category: 'contrast',
          t: F.t,
          id: it.id,
          metric: 'WCAG ratio',
          value: r2(cr),
          target: 4.5,
          score: cr >= 4.5 ? 10 : (8.5 * (cr - 1)) / 3.5,
          fix: cr < 4.5 ? { action: 'raiseScrimOrShadow', strokePx: 2 } : null,
        });
      }
      pushScore('legibility', {
        category: 'legibility',
        t: F.t,
        id: it.id,
        metric: 'fontPx/maxLineChars',
        value: { fontPx: it.fontPx, maxLineChars: it.maxLineChars },
        target: { fontPxMin: 54, maxLineChars: 26 },
        score: Math.min(lin(it.fontPx, 30, 54, 4, 10), lin(it.maxLineChars, 26, 40, 10, 5)),
        fix: { action: 'adjustType', fontPxMin: 54, maxChars: 26 },
      });
    }
  });

  const weights: Record<string, number> = { composition: 0.25, motion: 0.25, palette: 0.2, safeMargins: 0.1, contrast: 0.1, legibility: 0.1 };
  const categories: Record<string, number> = {};
  let overall = 0;
  let wSum = 0;
  for (const [k, arr] of Object.entries(cat)) {
    if (!arr.length) continue;
    const avg = arr.reduce((a, b) => a + b, 0) / arr.length;
    const s = 0.7 * Math.min(...arr) + 0.3 * avg;
    categories[k] = r2(s);
    overall += weights[k] * s;
    wSum += weights[k];
  }
  if (wSum > 0) overall /= wSum;
  const minCat = Object.values(categories).length ? Math.min(...Object.values(categories)) : 0;
  if (minCat < 6) overall = Math.min(overall, 7.4);
  findings.sort((a, b) => a.score - b.score);
  return { overall: r2(overall), pass: overall >= 8.5 && minCat >= 7, categories, times: analyzed.map((f) => f.t), findings };
}
