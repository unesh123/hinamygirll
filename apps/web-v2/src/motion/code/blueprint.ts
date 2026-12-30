/**
 * HINA Deterministic Reference Video Blueprint validator & critic prompts.
 * Turns measured cuts, optical flow, BPM/energy curves, and word timestamps
 * into strict, validated shot-by-shot recreation specs (zero vague adjectives).
 */

export interface BlueprintShot {
  id: string;
  start: number;
  end: number;
  startBeat: number;
  cutOnBeat?: boolean;
  energy?: number;
  shotType?: string;
  background?: { kind?: string; colors?: string[]; angleDeg?: number };
  camera?: { move?: string; from?: { x: number; y: number; zoom: number; rotDeg: number }; to?: { x: number; y: number; zoom: number; rotDeg: number }; easing?: string };
  colorShifts?: { atSec: number; durSec: number; from: string; to: string; target: string }[];
  text?: {
    id: string;
    content: string;
    script?: 'latin' | 'devanagari' | 'mixed';
    fontRole?: string;
    inSec: number;
    outSec: number;
    wordRefs?: number[];
    box: { cx: number; cy: number; w: number; h: number; align: 'left' | 'center' | 'right' };
    sizePctH?: number;
    color: string;
    animIn?: Record<string, unknown>;
    animOut?: Record<string, unknown>;
  }[];
  transitionOut?: { type: string; durSec: number; direction?: string; centerSec?: number; evidenceFrames?: number[] };
}

export interface HinaBlueprint {
  meta: { durationSec: number; fps: number; width: number; height: number; bpm: number; beatOffsetSec: number };
  globalStyle?: Record<string, unknown>;
  shots: BlueprintShot[];
}

export interface BlueprintInputPack {
  meta: { durationSec: number; fps: number; width: number; height: number };
  audio: { bpm: number; beatOffsetSec: number };
  cuts: number[];
  words?: { w: string; start: number; end: number }[];
}

const BANNED_ADJECTIVES = /\b(dynamic|engaging|modern|smooth|eye-catching|vibrant|stunning)\b/i;

export function validateBlueprint(bp: HinaBlueprint, input: BlueprintInputPack): { ok: boolean; errors: string[] } {
  const errors: string[] = [];
  const fps = input.meta.fps || 30;
  const f = 1 / fps;
  const cuts = input.cuts || [];
  const near = (a: number, b: number, tol = f * 0.5) => Math.abs(a - b) <= tol;

  if (!bp || !Array.isArray(bp.shots) || bp.shots.length === 0) {
    return { ok: false, errors: ['blueprint.shots must be a non-empty array'] };
  }

  bp.shots.forEach((s, i) => {
    if (cuts.length && !cuts.some((c) => near(c, s.start))) {
      errors.push(`${s.id}: start ${s.start} is not a measured cut`);
    }
    const nextStart = bp.shots[i + 1]?.start ?? input.meta.durationSec;
    if (!near(s.end, nextStart)) {
      errors.push(`${s.id}: end ${s.end} != next start ${nextStart} (gap/overlap)`);
    }
    if (s.end <= s.start) errors.push(`${s.id}: end <= start`);
    const expectBeat = +(((s.start - input.audio.beatOffsetSec) * input.audio.bpm) / 60).toFixed(2);
    if (Math.abs(expectBeat - s.startBeat) > 0.02) {
      errors.push(`${s.id}: startBeat should be ${expectBeat}`);
    }
    (s.text || []).forEach((tx) => {
      if (tx.inSec < s.start - 0.5 || tx.outSec > s.end + 0.5) {
        errors.push(`${tx.id}: in/out far outside shot`);
      }
      if (tx.outSec <= tx.inSec) errors.push(`${tx.id}: outSec <= inSec`);
      if (tx.wordRefs?.length && input.words?.length) {
        const w0 = input.words[tx.wordRefs[0]];
        if (w0 && Math.abs(tx.inSec - w0.start) > 0.15) {
          errors.push(`${tx.id}: inSec not snapped to word "${w0.w}" @${w0.start}`);
        }
        const joined = tx.wordRefs
          .map((r) => input.words?.[r]?.w ?? '')
          .join(' ')
          .replace(/[^\p{L}\p{M}\p{N}]/gu, '');
        const shown = (tx.content || '').replace(/[^\p{L}\p{M}\p{N}]/gu, '');
        if (joined && shown && !shown.includes(joined) && !joined.includes(shown)) {
          errors.push(`${tx.id}: content does not match wordRefs`);
        }
      }
      const { cx, cy, w, h } = tx.box;
      if (cx - w / 2 < -0.01 || cx + w / 2 > 1.01 || cy - h / 2 < -0.01 || cy + h / 2 > 1.01) {
        errors.push(`${tx.id}: box outside frame`);
      }
    });
    const tr = s.transitionOut;
    if (tr && tr.type !== 'hardCut' && tr.type !== 'none' && i < bp.shots.length - 1 && !near(tr.centerSec ?? s.end, s.end)) {
      errors.push(`${s.id}: transition must center on cut ${s.end}`);
    }
  });

  if (BANNED_ADJECTIVES.test(JSON.stringify(bp))) {
    errors.push('vague adjectives present');
  }
  return { ok: errors.length === 0, errors };
}

const normTxt = (s: string) => s.normalize('NFC').toLowerCase().replace(/[^\p{L}\p{M}\p{N}]/gu, '');
const bigrams = (s: string) => {
  const a = Array.from(s);
  const o = new Set<string>();
  for (let i = 0; i < a.length - 1; i++) o.add(a[i] + a[i + 1]);
  return o;
};
const containment = (c: string, hay: string) => {
  const A = bigrams(c);
  const B = bigrams(hay);
  if (!A.size) return hay.includes(c) ? 1 : 0;
  let k = 0;
  A.forEach((x) => { if (B.has(x)) k++; });
  return k / A.size;
};

/** Flags any blueprint on-screen text missing from OCR boxes and transcript words (anti-hallucination gate). */
export function groundingCheck(
  bp: { shots?: { id: string; text?: { id: string; content?: string }[] }[] },
  pack: { words?: { w: string }[]; shots?: { id: string; frames?: { ocr?: { text: string }[] }[] }[] },
): { ok: boolean; errors: string[] } {
  const errors: string[] = [];
  const words = normTxt((pack.words ?? []).map((w) => w.w).join(' '));
  for (const sh of bp.shots ?? []) {
    const ps = (pack.shots ?? []).find((x) => x.id === sh.id);
    const ocr = normTxt((ps?.frames ?? []).flatMap((f) => (f.ocr ?? []).map((o) => o.text)).join(' '));
    for (const tx of sh.text ?? []) {
      const c = normTxt(tx.content ?? '');
      if (!c) continue;
      const grounded =
        (ocr && (ocr.includes(c) || containment(c, ocr) >= 0.6)) ||
        (words && (words.includes(c) || containment(c, words) >= 0.7));
      if (!grounded) errors.push(`${tx.id} (${sh.id}): "${tx.content}" not in OCR or transcript; possible invented text`);
    }
  }
  return { ok: errors.length === 0, errors };
}

export const BLUEPRINT_ANALYZER_PROMPT = `You are HINA's Reference Blueprint Analyzer. Turn measured data + cut keyframes into a strict HinaBlueprint JSON that a code generator can rebuild shot-for-shot. Output ONLY JSON, no prose, no code fences.
HARD RULES:
1. shot.start/end MUST equal measured input.cuts. Never invent or shift cuts.
2. text.content is character-exact (preserve Devanagari conjuncts, matras, nukta, anusvara, case, punctuation). Never transliterate or translate.
3. box.cx/cy/w/h are normalized fractions [0..1] of frame width/height.
4. Camera moves come from optical flow first (divergence > 0.004 pushIn, < -0.004 pullOut, |meanDx| > 1.5 pan, |curl| > 0.002 roll).
5. Transitions come ONLY from the preCut/postCut frame pair (whipPan, zoomThrough, maskWipe, crossDissolve, flash, matchCut, hardCut).
6. Colors are exact hex values sampled from frames.
7. NEVER write vague adjectives ("dynamic", "engaging", "modern", "smooth", "vibrant", "stunning").`;

export const QA_PATCH_CRITIC_PROMPT = `You are HINA's Visual QA Patch Writer. Scores were computed deterministically by code and are FINAL.
Output ONLY JSON: {"patches":[{"findings":[0],"t":1.2,"category":"contrast","why":"<=140 chars metric -> target","find":"exact unique substring","replace":"replacement"}]}
RULES:
1. Cover every finding with score < 8.5 (lowest first).
2. Use numbers in finding.fix verbatim (fontPx, dxPx, dyPx, scrim, strokePx, factor, hex).
3. "find" must match src character-exact ONCE.
4. Never use Math.random, Date.now, performance.now, timers, fetch, or mutable global state.
5. Never change shot start/end or cut times.
6. Never fix contrast with solid black pill boxes — use scrim, shadow, stroke, or gradient.
7. Devanagari text: never add letterSpacing/tracking and never split by character; use unit: 'cluster' or 'wipe'.`;
