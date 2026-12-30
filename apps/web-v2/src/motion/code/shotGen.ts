/**
 * HINA Per-Shot Code Generator & Assembler (`shotGen.ts`).
 * Generates one `draw(g, tl, k, s)` function per shot between <<<DRAW ... DRAW>>> markers
 * (never wrapping JS inside JSON!), validates syntax + deterministic rules, provides a
 * zero-LLM deterministic fallback per shot, and assembles transitions + subtitles + post FX.
 */

import type { BlueprintShot, HinaBlueprint } from '@/motion/code/blueprint';

export const FONT_MAP: Record<string, string> = {
  neoGrotesk: '"Inter"',
  grotesk: '"Inter"',
  geometricSans: '"Space Grotesk"',
  humanistSans: '"Inter"',
  condensedSans: '"Anton"',
  extendedSans: '"Syne"',
  didone: '"Playfair Display"',
  oldstyleSerif: '"Playfair Display"',
  slabSerif: '"Space Grotesk"',
  mono: '"JetBrains Mono"',
  script: '"Playfair Display"',
  display: '"Bebas Neue"',
  devanagariSans: '"Noto Sans Devanagari"',
  devanagariSerif: '"Noto Sans Devanagari"',
  devanagariDisplay: '"Noto Sans Devanagari"',
};

const EASE_MAP: Record<string, string> = {
  linear: 'HFX.E.linear',
  outCubic: 'HFX.E.outCubic',
  outQuint: 'HFX.E.outQuint',
  outExpo: 'HFX.E.outExpo',
  inOutExpo: 'HFX.E.inOutExpo',
  outBack: 'HFX.E.outBack',
  spring: 'HFX.E.editorial',
};

const TR_MAP: Record<string, string> = {
  whipPan: 'whipPan',
  zoomThrough: 'zoomThrough',
  maskWipe: 'maskWipe',
  crossDissolve: 'crossDissolve',
  flash: 'flash',
  slide: 'whipPan',
  glitch: 'flash',
  textMatte: 'maskWipe',
  matchCut: 'hardCut',
};

const FORBIDDEN = /\bMath\.random\b|\bDate\.now\b|\bnew Date\b|\bperformance\.now\b|\bsetTimeout\b|\bsetInterval\b|\bfetch\b|\bimport\s*\(/;
const safeId = (id: string) => id.replace(/[^A-Za-z0-9_]/g, '_');
const r2 = (x: number) => Math.round(x * 100) / 100;

export function parseDraw(raw: string): { ok: true; code: string } | { ok: false; error: string } {
  const m =
    /<<<DRAW\s*([\s\S]*?)\s*DRAW>>>/.exec(raw || '') ??
    /```(?:js|javascript|ts)?\s*(function\s+draw[\s\S]*?)```/.exec(raw || '');
  const code = m?.[1]?.trim();
  if (!code) return { ok: false, error: 'missing DRAW block (truncated or wrong format)' };
  if (!/^function\s+draw\s*\(\s*g\s*,\s*tl\s*,\s*k\s*,\s*s\s*\)/.test(code)) {
    return { ok: false, error: 'must start with function draw(g, tl, k, s)' };
  }
  if (FORBIDDEN.test(code)) return { ok: false, error: 'non-deterministic API used' };
  try {
    // eslint-disable-next-line no-new-func
    new Function('HFX', code + '\n;return draw;');
  } catch (e) {
    return { ok: false, error: `SyntaxError: ${(e as Error).message}` };
  }
  return { ok: true, code };
}

/** Deterministic zero-LLM fallback shot straight from blueprint data. */
export function fallbackDraw(shot: BlueprintShot, bp: HinaBlueprint): string {
  const D = r2(shot.end - shot.start);
  const bg: string[] = shot.background?.colors?.length ? shot.background.colors : ['#0E0E10', '#18181E'];
  const bgCode =
    bg.length > 1
      ? `const gr = g.createLinearGradient(0, 0, 0, H); ${bg.map((c, i) => `gr.addColorStop(${(i / (bg.length - 1)).toFixed(3)}, ${JSON.stringify(c)});`).join(' ')} g.fillStyle = gr;`
      : `g.fillStyle = ${JSON.stringify(bg[0])};`;

  const cam = shot.camera;
  const camCode =
    cam && cam.move !== 'static' && cam.from && cam.to
      ? `const cp = HFX.E.inOutCubic(HFX.prog(tl, 0, D));
  const cz = ${cam.from.zoom} + (${cam.to.zoom} - ${cam.from.zoom}) * cp;
  const cx = (${cam.from.x} + (${cam.to.x} - ${cam.from.x}) * cp) * W, cy = (${cam.from.y} + (${cam.to.y} - ${cam.from.y}) * cp) * H;
  const cr = (${cam.from.rotDeg} + (${cam.to.rotDeg} - ${cam.from.rotDeg}) * cp) * Math.PI / 180;
  g.translate(W / 2 + cx, H / 2 + cy); g.rotate(cr); g.scale(cz, cz); g.translate(-W / 2, -H / 2);`
      : '';

  const fonts = (bp.globalStyle?.fonts as { role: string; class: string; weight: number; trackingEm?: number }[]) || [];
  const texts = (shot.text || [])
    .filter((tx) => tx.fontRole !== 'subtitle')
    .map((tx) => {
      const deva = tx.script !== 'latin';
      const font = fonts.find((f) => f.role === tx.fontRole) ?? { class: deva ? 'devanagariSans' : 'neoGrotesk', weight: 800, trackingEm: 0 };
      const px = Math.max(24, Math.round((((tx.sizePctH ?? 6) / 100) * 1920) / 0.72));
      const a = (tx.animIn ?? {}) as Record<string, unknown>;
      const unit = a.type === 'wipe' ? 'wipe' : a.unit === 'word' ? 'word' : a.unit === 'cluster' ? 'cluster' : 'line';
      const outObj = tx.animOut as Record<string, unknown> | undefined;
      const hasOut = Boolean(outObj && outObj.type !== 'none');
      const spec = {
        id: tx.id,
        role: tx.fontRole || 'headline',
        text: tx.content,
        x: Math.round(tx.box.cx * 1080),
        y: Math.round(tx.box.cy * 1920),
        maxWidth: Math.round(Math.max(tx.box.w, 0.3) * 1080 * 1.05),
        font: `${font.weight} ${px}px ${FONT_MAP[font.class] ?? '"Inter"'}`,
        color: tx.color,
        align: tx.box.align,
        unit,
        tracking: deva ? 0 : font.trackingEm ?? 0,
        start: r2(tx.inSec - shot.start),
        dur: Number(a.durSec ?? 0.5),
        stagger: Number(a.staggerSec ?? 0.05),
        outStart: hasOut ? r2(tx.outSec - shot.start - Number(outObj?.durSec ?? 0.3)) : undefined,
        outDur: hasOut ? Number(outObj?.durSec ?? 0.3) : undefined,
        shadow: { blur: 24, y: 4 },
      };
      return `HFX.kineticText(g, tl, Object.assign(${JSON.stringify(spec)}, { ease: ${EASE_MAP[String(a.easing ?? '')] ?? 'HFX.E.editorial'} }));`;
    })
    .join('\n  ');

  return `function draw_${safeId(shot.id)}(g, tl, k, s) {
  const W = 1080, H = 1920, D = ${D};
  g.save();
  ${bgCode} g.fillRect(0, 0, W, H);
  ${camCode}
  ${texts}
  g.restore();
}`;
}

/** Assembles per-shot draw functions with exact blueprint timing, transitions, subtitles, and film finishing. */
export function assembleRender(bp: HinaBlueprint, draws: Record<string, string>): string {
  const shots = bp.shots;
  const shotsSrc = shots
    .map((sh, i) => {
      const tr = sh.transitionOut;
      const next = shots[i + 1];
      let out: Record<string, unknown> | null = null;
      if (next && tr && TR_MAP[tr.type] && TR_MAP[tr.type] !== 'hardCut') {
        const maxDur = Math.min(sh.end - sh.start, next.end - next.start) * 0.8;
        out = {
          type: TR_MAP[tr.type],
          durSec: r2(Math.min(tr.durSec || 0.25, 0.6, maxDur)),
          direction: tr.direction === 'none' ? undefined : tr.direction,
        };
      }
      return `{ id: ${JSON.stringify(sh.id)}, start: ${sh.start}, end: ${sh.end}, out: ${JSON.stringify(out)}, draw: (g, tl) => draw_${safeId(sh.id)}(g, tl, k, s) }`;
    })
    .join(',\n    ');

  const tex = (bp.globalStyle?.texture ?? {}) as { halation?: number; vignette?: number; grain?: number };
  const post = [
    (tex.halation ?? 0) > 0 ? `HFX.halation(ctx, { strength: ${r2(0.6 * (tex.halation ?? 0))} });` : '',
    (tex.vignette ?? 0) > 0 ? `HFX.vignette(ctx, { amount: ${r2(0.5 * (tex.vignette ?? 0))} });` : '',
    (tex.grain ?? 0) > 0 ? `HFX.filmGrain(ctx, t, { fine: ${r2(0.12 * (tex.grain ?? 0))}, coarse: ${r2(0.07 * (tex.grain ?? 0))} });` : '',
  ]
    .filter(Boolean)
    .join('\n  ');

  return `const P = HFX.P;

${shots.map((sh) => draws[sh.id] ?? fallbackDraw(sh, bp)).join('\n\n')}

function render(k, t, s) {
  const ctx = k.ctx;
  HFX.setParams(s && s.params);
  HFX.qa.begin(t);
  HFX.sequence(ctx, t, [
    ${shotsSrc}
  ]);
  if (s && Array.isArray(s.words) && s.words.length) HFX.subtitles(ctx, t, s.words, { y: 0.72, accent: '#FFD84A', mode: 'reveal' });
  ${post}
}`;
}
