import { clamp } from './math';

export type V = Record<string, number>;
export type Ctx = CanvasRenderingContext2D;
export interface Glyph { ch: string; x: number; w: number }
export interface Layout { size: number; font: string; glyphs: Glyph[]; y: number; cx: number; cy: number; total: number }
export interface GlyphFx { dx?: number; dy?: number; a?: number; s?: number; sx?: number; r?: number; blur?: number; color?: string; ch?: string }

export const DISPLAY = '"Space Grotesk", Inter, sans-serif';
export const MONO = '"JetBrains Mono", ui-monospace, monospace';
export const deg = Math.PI / 180;

export function layoutLine(
  c: Ctx,
  text: string,
  weight: number,
  scale: number,
  tracking: number,
  W: number,
  H: number,
  x = 0,
  y = 0,
  maxWidthFraction?: number,
  extraHorizontalMarginPx = 0,
): Layout {
  const safeFrac = maxWidthFraction ?? (H > W ? 0.78 : 0.84);
  const maxWidth = Math.max(W * 0.25, W * safeFrac - Math.max(0, extraHorizontalMarginPx));
  c.font = `${Math.round(weight)} 100px ${DISPLAY}`;
  const w100 = c.measureText(text).width + tracking * 100 * Math.max(0, text.length - 1);
  let size = Math.min(H * 0.26, maxWidth / Math.max(0.3, w100 / 100)) * scale;
  let font = `${Math.round(weight)} ${size}px ${DISPLAY}`;
  c.font = font;

  const measureGlyphs = (sz: number) => {
    const out: Glyph[] = [];
    let cursor = 0;
    for (const ch of text) {
      const w = c.measureText(ch).width;
      out.push({ ch, x: cursor, w });
      cursor += w + tracking * sz;
    }
    return { glyphs: out, total: Math.max(0, cursor - tracking * sz) };
  };

  let measured = measureGlyphs(size);
  // Guarantee safe-area fit even after kerning/font rounding, preserving explicit scale <= 1
  if (measured.total > maxWidth && measured.total > 0) {
    size = size * (maxWidth / measured.total);
    font = `${Math.round(weight)} ${size}px ${DISPLAY}`;
    c.font = font;
    measured = measureGlyphs(size);
  }

  const cx = W / 2 + x;
  const cy = H / 2 + y;
  for (const g of measured.glyphs) g.x += cx - measured.total / 2;
  return { size, font, glyphs: measured.glyphs, y: cy + size * 0.35, cx, cy, total: measured.total };
}

export function drawGlyphs(c: Ctx, L: Layout, color: string, per?: (i: number, g: Glyph) => GlyphFx | null, mode: 'fill' | 'stroke' = 'fill') {
  c.font = L.font;
  c.fillStyle = color;
  c.strokeStyle = color;
  c.textBaseline = 'alphabetic';
  L.glyphs.forEach((g, i) => {
    const o = per ? per(i, g) : {};
    if (o === null) return;
    const { dx = 0, dy = 0, a = 1, s = 1, sx = 1, r = 0, blur = 0 } = o;
    if (a <= 0.001) return;
    c.save();
    c.globalAlpha *= a;
    if (blur > 0.3) c.filter = `blur(${blur}px)`;
    if (o.color) {
      c.fillStyle = o.color;
      c.strokeStyle = o.color;
    }
    c.translate(g.x + g.w / 2 + dx, L.y - L.size * 0.35 + dy);
    if (r) c.rotate(r * deg);
    if (s !== 1 || sx !== 1) c.scale(s * sx, s);
    const ch = o.ch ?? g.ch;
    const off = ch === g.ch ? -g.w / 2 : -c.measureText(ch).width / 2;
    if (mode === 'stroke') c.strokeText(ch, off, L.size * 0.35);
    else c.fillText(ch, off, L.size * 0.35);
    c.restore();
  });
}

export function withLayerTransform(c: Ctx, L: Layout, v: V, draw: () => void) {
  c.save();
  c.globalAlpha = clamp(v.opacity);
  c.translate(L.cx, L.cy);
  c.rotate(v.rotation * deg);
  c.translate(-L.cx, -L.cy);
  draw();
  c.restore();
}
