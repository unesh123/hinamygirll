/**
 * HINA Deterministic FX Runtime (`HFX`) — injected globally into `playerDoc()`
 * alongside `hinaRuntime`, so `render(k, t, s)` can call `HFX.*` in live Chat,
 * Motion Studio, and headless `testRender` with zero external dependencies.
 *
 * Contract: output depends only on (arguments, t). Safe for out-of-order seeking.
 */
export const HINA_FX_SOURCE = `(function (root) {
'use strict';
const TAU = Math.PI * 2;
const clamp = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
const lerp = (a, b, p) => a + (b - a) * p;
const prog = (t, t0, t1) => (t1 <= t0 ? (t >= t1 ? 1 : 0) : clamp((t - t0) / (t1 - t0)));
const smooth = (t, t0, t1) => { const p = prog(t, t0, t1); return p * p * (3 - 2 * p); };
const bell = p => Math.sin(Math.PI * clamp(p));

/* ---------- deterministic randomness ---------- */
function hash1(n) { n |= 0; n = Math.imul(n ^ (n >>> 16), 0x7feb352d); n = Math.imul(n ^ (n >>> 15), 0x846ca68b); return ((n ^ (n >>> 16)) >>> 0) / 4294967296; }
const hash2 = (a, b) => hash1(Math.imul(a | 0, 374761393) + Math.imul(b | 0, 668265263));
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6d2b79f5) | 0; let x = Math.imul(a ^ (a >>> 15), 1 | a); x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x; return ((x ^ (x >>> 14)) >>> 0) / 4294967296; }; }

/* ---------- scratch buffers ---------- */
const mkCanvas = (w, h) => (typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(w, h) : Object.assign(document.createElement('canvas'), { width: w, height: h }));
const HAS_FILTER = typeof CanvasRenderingContext2D !== 'undefined' && 'filter' in CanvasRenderingContext2D.prototype;
const _bufs = new Map();
function buffer(key, w, h) {
  let c = _bufs.get(key);
  if (!c) { c = mkCanvas(w, h); _bufs.set(key, c); }
  if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
  const g = c.getContext('2d');
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.globalAlpha = 1;
  g.globalCompositeOperation = 'source-over';
  if (HAS_FILTER) g.filter = 'none';
  g.clearRect(0, 0, w, h);
  return { c, g };
}

/* ---------- easing ---------- */
function cubicBezier(x1, y1, x2, y2) {
  const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
  const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
  const sx = u => ((ax * u + bx) * u + cx) * u, sy = u => ((ay * u + by) * u + cy) * u, dx = u => (3 * ax * u + 2 * bx) * u + cx;
  return p => {
    if (p <= 0) return 0; if (p >= 1) return 1;
    let u = p;
    for (let i = 0; i < 8; i++) { const e = sx(u) - p, d = dx(u); if (Math.abs(e) < 1e-6 || Math.abs(d) < 1e-6) break; u -= e / d; }
    if (Math.abs(sx(u) - p) > 1e-4) { let lo = 0, hi = 1; for (let i = 0; i < 30; i++) { u = (lo + hi) / 2; if (sx(u) < p) lo = u; else hi = u; } }
    return sy(u);
  };
}
const E = {
  linear: p => p,
  outCubic: p => 1 - Math.pow(1 - p, 3),
  inCubic: p => p * p * p,
  inOutCubic: p => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2),
  outQuint: p => 1 - Math.pow(1 - p, 5),
  inExpo: p => (p <= 0 ? 0 : Math.pow(2, 10 * p - 10)),
  outExpo: p => (p >= 1 ? 1 : 1 - Math.pow(2, -10 * p)),
  inOutExpo: p => (p <= 0 ? 0 : p >= 1 ? 1 : p < 0.5 ? Math.pow(2, 20 * p - 10) / 2 : (2 - Math.pow(2, -20 * p + 10)) / 2),
  outBack: p => { const s = 1.70158; return 1 + (s + 1) * Math.pow(p - 1, 3) + s * Math.pow(p - 1, 2); },
  editorial: cubicBezier(0.16, 1, 0.3, 1),
  snap: cubicBezier(0.7, 0, 0.2, 1),
  bezier: cubicBezier,
};
const vel = (f, p, h = 1e-3) => { const a = clamp(p - h), b = clamp(p + h); return (f(b) - f(a)) / (b - a || 1); };

/* ---------- closed-form damped spring ---------- */
function spring(t, { stiffness = 180, damping = 12, mass = 1, from = 0, to = 1, v0 = 0 } = {}) {
  if (t <= 0) return { x: from, v: v0 };
  const w0 = Math.sqrt(stiffness / mass), z = damping / (2 * Math.sqrt(stiffness * mass)), x0 = from - to;
  let x, v;
  if (z < 1 - 1e-6) {
    const wd = w0 * Math.sqrt(1 - z * z), e = Math.exp(-z * w0 * t), A = x0, B = (v0 + z * w0 * x0) / wd;
    const c = Math.cos(wd * t), s = Math.sin(wd * t);
    x = e * (A * c + B * s); v = e * (-z * w0 * (A * c + B * s) + wd * (-A * s + B * c));
  } else if (z <= 1 + 1e-6) {
    const e = Math.exp(-w0 * t), B = v0 + w0 * x0;
    x = e * (x0 + B * t); v = e * (B - w0 * (x0 + B * t));
  } else {
    const r = Math.sqrt(z * z - 1), r1 = -w0 * (z - r), r2 = -w0 * (z + r);
    const B = (v0 - r1 * x0) / (r2 - r1), A = x0 - B;
    x = A * Math.exp(r1 * t) + B * Math.exp(r2 * t); v = A * r1 * Math.exp(r1 * t) + B * r2 * Math.exp(r2 * t);
  }
  return { x: to + x, v };
}

/* ---------- squash & stretch ---------- */
function squashStretch(v, a, { stretch = 0.25, squash = 0.3, vRef = 4, aRef = 60 } = {}) {
  const s = 1 + stretch * Math.tanh(Math.abs(v) / vRef) - squash * Math.tanh(Math.max(0, -a) / aRef);
  const along = clamp(s, 0.45, 2.2);
  return { along, across: 1 / along };
}
function springMotion(t, o = {}) {
  const k = o.stiffness ?? 180, c = o.damping ?? 12, m = o.mass ?? 1;
  const { x, v } = spring(t, { ...o, from: 0, to: 1 });
  const a = (-k * (x - 1) - c * v) / m;
  return { x, v, a, ...squashStretch(v, a, o.squash) };
}
function applySquash(ctx, x, y, angle, along, across) { ctx.translate(x, y); ctx.rotate(angle); ctx.scale(along, across); ctx.rotate(-angle); }

/* ---------- smear frames ---------- */
function motionBlur(ctx, t, draw, { fps = 30, shutter = 0.5, samples = 6, key = 'mb' } = {}) {
  const W = ctx.canvas.width, H = ctx.canvas.height;
  const acc = buffer(key + '_acc', W, H), tmp = buffer(key + '_tmp', W, H);
  for (let i = 0; i < samples; i++) {
    const ts = t - (shutter / fps) * (samples > 1 ? i / (samples - 1) : 0);
    tmp.g.setTransform(1, 0, 0, 1, 0, 0); tmp.g.clearRect(0, 0, W, H);
    draw(tmp.g, ts);
    acc.g.globalAlpha = 1 / (i + 1); acc.g.drawImage(tmp.c, 0, 0);
  }
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.drawImage(acc.c, 0, 0); ctx.restore();
}
function smear(ctx, x, y, vx, vy, drawAtOrigin, { trail = 0.045, copies = 4, minSpeed = 350 } = {}) {
  const speed = Math.hypot(vx, vy);
  if (speed < minSpeed) { ctx.save(); ctx.translate(x, y); drawAtOrigin(ctx); ctx.restore(); return; }
  const ang = Math.atan2(vy, vx), len = speed * trail;
  for (let i = copies - 1; i >= 0; i--) {
    const f = i / copies;
    ctx.save(); ctx.globalAlpha *= i === 0 ? 1 : 0.4 * (1 - f);
    ctx.translate(x - Math.cos(ang) * len * f, y - Math.sin(ang) * len * f);
    ctx.rotate(ang); ctx.scale(1 + Math.min(0.6, len / 400) * (1 - f), 1 - 0.12 * (1 - f)); ctx.rotate(-ang);
    drawAtOrigin(ctx); ctx.restore();
  }
}

/* ---------- script-safe text segmentation (Devanagari + Latin) ---------- */
const _seg = typeof Intl !== 'undefined' && Intl.Segmenter ? new Intl.Segmenter(undefined, { granularity: 'grapheme' }) : null;
const MARK = /^[\\u0900-\\u0903\\u093A-\\u094F\\u0951-\\u0957\\u0962\\u0963\\u200C\\u200D]/;
const isDeva = s => /[\\u0900-\\u097F]/.test(s);
function clusters(str) {
  const raw = _seg ? Array.from(_seg.segment(str), s => s.segment) : Array.from(str);
  const out = [];
  for (const s of raw) {
    const prev = out[out.length - 1];
    if (prev && (/[\\u094D\\u200D]$/.test(prev) || MARK.test(s))) out[out.length - 1] = prev + s;
    else out.push(s);
  }
  return out;
}
const fontPx = font => +((/(\\d+(?:\\.\\d+)?)px/.exec(font) || [0, 48])[1]);
function setTracking(ctx, text, trackingEm = 0, px) {
  if ('letterSpacing' in ctx) ctx.letterSpacing = isDeva(text) || !trackingEm ? '0px' : (trackingEm * px) + 'px';
}

/* ---------- layout ---------- */
const _layout = new Map();
function layoutText(ctx, text, { font, maxWidth = 1e9, lineHeight = 1.15, balance = true, tracking = 0 } = {}) {
  const key = [font, maxWidth | 0, lineHeight, balance, tracking, text].join('|');
  const hit = _layout.get(key);
  if (hit) return hit;
  const px = fontPx(font);
  ctx.save(); ctx.font = font; setTracking(ctx, text, tracking, px);
  const words = String(text || '').split(/\\s+/).filter(Boolean);
  const wrap = mw => {
    const L = []; let cur = '';
    for (const w of words) { const n = cur ? cur + ' ' + w : w; if (cur && ctx.measureText(n).width > mw) { L.push(cur); cur = w; } else cur = n; }
    if (cur) L.push(cur); return L;
  };
  let lines = wrap(maxWidth);
  if (balance && lines.length > 1) {
    let lo = maxWidth * 0.4, hi = maxWidth;
    for (let i = 0; i < 14; i++) { const mid = (lo + hi) / 2; if (wrap(mid).length <= lines.length) hi = mid; else lo = mid; }
    lines = wrap(hi);
  }
  const lh = px * lineHeight;
  const out = lines.map((s, i) => {
    const m = ctx.measureText(s); let pre = '';
    const cls = clusters(s).map(c => { const x = ctx.measureText(pre).width; pre += c; return { s: c, x, w: ctx.measureText(pre).width - x }; });
    let pos = 0;
    const ws = s.split(' ').map(w => { const x = ctx.measureText(s.slice(0, pos)).width; pos += w.length + 1; return { s: w, x, w: ctx.measureText(w).width }; });
    return { s, width: m.width, asc: m.actualBoundingBoxAscent || px * 0.8, desc: m.actualBoundingBoxDescent || px * 0.25, y: i * lh, clusters: cls, words: ws };
  });
  ctx.restore();
  const res = { lines: out, px, lh, height: Math.max(0, out.length - 1) * lh + px * 1.05, width: Math.max(0, ...out.map(l => l.width)) };
  if (_layout.size > 600) _layout.clear();
  _layout.set(key, res);
  return res;
}
function paintText(g, s, x, y, st) {
  if (st.shadow) { g.save(); g.shadowColor = st.shadow.color || 'rgba(0,0,0,0.5)'; g.shadowBlur = st.shadow.blur ?? 18; g.shadowOffsetY = st.shadow.y ?? 4; g.fillStyle = st.color; g.fillText(s, x, y); g.restore(); }
  if (st.stroke) { g.lineJoin = 'round'; g.miterLimit = 2; g.lineWidth = st.stroke.width; g.strokeStyle = st.stroke.color; g.strokeText(s, x, y); }
  g.fillStyle = st.color; g.fillText(s, x, y);
}

/* ---------- QA registry ---------- */
const qa = { frame: { t: 0, items: [] }, begin(t) { this.frame = { t, items: [] }; }, push(r) { this.frame.items.push(r); } };

/* ---------- kinetic text ---------- */
function kineticText(ctx, t, sp) {
  const L = layoutText(ctx, sp.text, sp);
  const ease = sp.ease || E.editorial, easeOut = sp.easeOut || E.inCubic;
  const dur = sp.dur ?? 0.6, stg = sp.stagger ?? 0.06, rise = sp.rise ?? 1.05, unit = sp.unit || 'line';
  const outDur = sp.outDur ?? 0.35, outStg = sp.outStagger ?? 0.03, align = sp.align || 'center';
  const style = { color: sp.color || '#fff', shadow: sp.shadow, stroke: sp.stroke };
  const top = sp.y - L.height / 2, pad = L.px * 0.14;
  let ui = 0, visible = false, x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  ctx.save(); ctx.font = sp.font; setTracking(ctx, sp.text, sp.tracking, L.px); ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
  L.lines.forEach((ln, li) => {
    const lx = align === 'center' ? sp.x - ln.width / 2 : align === 'right' ? sp.x - ln.width : sp.x;
    const by = top + ln.y + L.px * 0.8;
    const box = { x: lx - pad, y: by - ln.asc - pad, w: ln.width + pad * 2, h: ln.asc + ln.desc + pad * 2 };
    if (unit === 'wipe') {
      const p = ease(prog(t, sp.start + li * stg, sp.start + li * stg + dur));
      const q = sp.outStart != null ? easeOut(prog(t, sp.outStart + li * outStg, sp.outStart + li * outStg + outDur)) : 0;
      if (p <= 0 || q >= 1) return;
      const f = sp.feather ?? L.px * 0.8, bw = Math.max(2, Math.ceil(box.w)), bh = Math.max(2, Math.ceil(box.h));
      const b = buffer('kt_wipe', bw, bh);
      b.g.font = sp.font; setTracking(b.g, sp.text, sp.tracking, L.px); b.g.textBaseline = 'alphabetic';
      paintText(b.g, ln.s, pad, ln.asc + pad, style);
      b.g.globalCompositeOperation = 'destination-in';
      const e = p * (bw + f) - f, gr = b.g.createLinearGradient(e, 0, e + f, 0);
      gr.addColorStop(0, 'rgba(0,0,0,1)'); gr.addColorStop(1, 'rgba(0,0,0,0)');
      b.g.fillStyle = gr; b.g.fillRect(0, 0, bw, bh);
      if (q > 0) {
        const e2 = q * (bw + f) - f, g2 = b.g.createLinearGradient(e2, 0, e2 + f, 0);
        g2.addColorStop(0, 'rgba(0,0,0,0)'); g2.addColorStop(1, 'rgba(0,0,0,1)');
        b.g.fillStyle = g2; b.g.fillRect(0, 0, bw, bh);
      }
      ctx.drawImage(b.c, box.x, box.y); visible = true;
    } else {
      const units = unit === 'line' ? [{ s: ln.s, x: 0 }] : unit === 'word' ? ln.words : ln.clusters;
      ctx.save(); ctx.beginPath(); ctx.rect(box.x, box.y, box.w, box.h); ctx.clip();
      for (const u of units) {
        const tIn = sp.start + ui * stg;
        const p = ease(prog(t, tIn, tIn + dur));
        const q = sp.outStart != null ? easeOut(prog(t, sp.outStart + ui * outStg, sp.outStart + ui * outStg + outDur)) : 0;
        ui++;
        if (p <= 0 || q >= 1) continue;
        const dy = (1 - p) * L.lh * rise - q * L.lh * rise;
        paintText(ctx, u.s, lx + u.x, by + dy, style); visible = true;
      }
      ctx.restore();
    }
    x0 = Math.min(x0, box.x); y0 = Math.min(y0, box.y); x1 = Math.max(x1, box.x + box.w); y1 = Math.max(y1, box.y + box.h);
  });
  ctx.restore();
  const bbox = { x: x0, y: y0, w: Math.max(0, x1 - x0), h: Math.max(0, y1 - y0) };
  if (visible) qa.push({ type: 'text', id: sp.id || String(sp.text).slice(0, 16), role: sp.role || 'headline', text: sp.text, color: style.color, fontPx: L.px, bbox, maxLineChars: Math.max(0, ...L.lines.map(l => l.s.length)), holdSec: (sp.outStart ?? Infinity) - sp.start });
  return { bbox, visible };
}

/* ---------- 9:16 editorial subtitles (no pill boxes) ---------- */
const SAFE = { top: 0.08, bottom: 0.2, left: 0.06, right: 0.06, rightUI: 0.14, rightUIFromY: 0.45 };
const _phr = new WeakMap();
function phrases(words, { maxChars = 30, gap = 0.35 } = {}) {
  const k = maxChars + '|' + gap, c = _phr.get(words); if (c && c.k === k) return c.list;
  const list = []; let cur = null;
  words.forEach((w, i) => {
    const prev = words[i - 1];
    if (!cur || w.start - prev.end > gap || /[.!?।,;:]$/.test(prev.w) || cur.chars + w.w.length + 1 > maxChars) { cur = { words: [], chars: 0 }; list.push(cur); }
    cur.words.push(w); cur.chars += w.w.length + 1;
  });
  list.forEach((p, i) => { p.start = p.words[0].start; p.end = p.words[p.words.length - 1].end; p.text = p.words.map(w => w.w).join(' '); p.next = list[i + 1]?.start ?? Infinity; });
  _phr.set(words, { k, list }); return list;
}
function subtitles(ctx, t, words, o = {}) {
  if (!Array.isArray(words) || !words.length) return null;
  const W = ctx.canvas.width, H = ctx.canvas.height;
  const font = o.font || ('800 ' + Math.round(H * 0.034) + 'px "Inter", "Noto Sans Devanagari", sans-serif');
  const color = o.color || '#FFFFFF', accent = o.accent || '#FFD84A', mode = o.mode || 'reveal';
  const ph = phrases(words, o).find(p => t >= p.start - 0.1 && t < Math.min(p.end + 0.4, p.next - 0.02));
  if (!ph) return null;
  const maxW = o.maxWidth || W * (1 - SAFE.left - SAFE.rightUI) * 0.92;
  const L = layoutText(ctx, ph.text, { font, maxWidth: maxW, lineHeight: o.lineHeight || 1.12 });
  const cy = clamp(o.y ?? 0.68, SAFE.top + 0.05, 1 - SAFE.bottom - 0.03) * H;
  const exitAt = Math.min(ph.end + 0.25, ph.next - 0.14);
  const out = E.inCubic(prog(t, exitAt, exitAt + 0.14)), inA = E.outCubic(prog(t, ph.start - 0.1, ph.start + 0.05));
  const alpha = inA * (1 - out), top = cy - L.height / 2 - out * L.px * 0.35;
  const cx = (SAFE.left + (1 - SAFE.left - SAFE.rightUI) / 2) * W;
  const style = { stroke: o.stroke === false ? null : { width: Math.max(2, L.px * 0.06), color: 'rgba(0,0,0,0.35)' }, shadow: o.shadow === false ? null : { color: 'rgba(0,0,0,0.55)', blur: L.px * 0.35, y: L.px * 0.06 } };
  ctx.save(); ctx.globalAlpha *= alpha;
  const sa = o.scrim ?? 0.28;
  if (sa > 0) {
    const y0 = top - L.px * 1.8, y1 = top + L.height + L.px * 1.8, g = ctx.createLinearGradient(0, y0, 0, y1);
    g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(0.5, 'rgba(0,0,0,' + sa + ')'); g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g; ctx.fillRect(0, y0, W, y1 - y0);
  }
  ctx.font = font; ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
  let gi = 0, bx0 = 1e9, by0 = 1e9, bx1 = -1e9, by1 = -1e9;
  L.lines.forEach(ln => {
    const lx = cx - ln.width / 2, by = top + ln.y + L.px * 0.8, pad = L.px * 0.16;
    ctx.save(); ctx.beginPath(); ctx.rect(lx - pad * 2, by - ln.asc - pad, ln.width + pad * 4, ln.asc + ln.desc + pad * 2); ctx.clip();
    ln.words.forEach(wd => {
      const w = ph.words[gi++]; if (!w) return;
      const pIn = E.editorial(prog(t, w.start - 0.06, w.start + 0.2));
      if (mode === 'reveal' && pIn <= 0) return;
      const active = t >= w.start && t < w.end, spoken = t >= w.end;
      const sc = active || (t >= w.start && t < w.start + 0.4) ? spring(t - w.start, { stiffness: 420, damping: 16, from: 0.86, to: 1 }).x : 1;
      const dy = mode === 'reveal' ? (1 - pIn) * L.lh * 0.7 : 0;
      ctx.save(); ctx.globalAlpha *= mode === 'highlight' && !active && !spoken ? 0.5 : 1;
      ctx.translate(lx + wd.x + wd.w / 2, by + dy - L.px * 0.35); ctx.scale(sc, sc); ctx.translate(-wd.w / 2, L.px * 0.35);
      paintText(ctx, wd.s, 0, 0, { ...style, color: active ? accent : color });
      ctx.restore();
    });
    ctx.restore();
    bx0 = Math.min(bx0, lx); by0 = Math.min(by0, by - ln.asc); bx1 = Math.max(bx1, lx + ln.width); by1 = Math.max(by1, by + ln.desc);
  });
  ctx.restore();
  qa.push({ type: 'text', id: 'sub@' + ph.start.toFixed(2), role: 'subtitle', text: ph.text, color, fontPx: L.px, bbox: { x: bx0, y: by0, w: Math.max(0, bx1 - bx0), h: Math.max(0, by1 - by0) }, maxLineChars: Math.max(0, ...L.lines.map(l => l.s.length)), holdSec: ph.end - ph.start, wordCount: ph.words.length });
  return ph;
}

/* ---------- volumetric light cone ---------- */
function lightCone(ctx, t, { x, y, angle = Math.PI / 2, spread = 0.38, length = 1500, color = [255, 236, 200], intensity = 0.55, layers = 5, flicker = 0.06, dust = 70, seed = 7 } = {}) {
  ctx.save(); ctx.globalCompositeOperation = 'screen';
  const fl = 1 - flicker * (0.5 + 0.5 * Math.sin(t * 13.1 + seed) * Math.sin(t * 7.3 + seed * 0.5));
  for (let i = 0; i < layers; i++) {
    const f = (i + 1) / layers, sp = spread * (1.3 - f * 0.8), a = (intensity * fl * (0.25 + 0.75 * f)) / layers;
    const g = ctx.createRadialGradient(x, y, 0, x, y, length * (0.7 + 0.3 * f));
    g.addColorStop(0, 'rgba(' + color + ',' + a + ')'); g.addColorStop(0.55, 'rgba(' + color + ',' + (a * 0.35) + ')'); g.addColorStop(1, 'rgba(' + color + ',0)');
    ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(x, y); ctx.arc(x, y, length, angle - sp / 2, angle + sp / 2); ctx.closePath(); ctx.fill();
  }
  const r = rng(seed);
  for (let i = 0; i < dust; i++) {
    const u = r(), v = r(), ph = r() * TAU, sz = 0.8 + r() * 2.4;
    const d = ((u + t * 0.025 * (0.5 + v)) % 1) * length;
    const off = (v - 0.5) * spread * 0.85 + Math.sin(t * 0.6 + ph) * 0.015;
    const tw = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(t * 2.3 + ph));
    ctx.fillStyle = 'rgba(' + color + ',' + (0.55 * tw * (1 - d / length) * intensity) + ')';
    ctx.beginPath(); ctx.arc(x + Math.cos(angle + off) * d, y + Math.sin(angle + off) * d, sz, 0, TAU); ctx.fill();
  }
  ctx.restore();
}

/* ---------- blur, halation, film grain, vignette ---------- */
function blurred(src, px, key) {
  const w = src.width, h = src.height;
  if (HAS_FILTER) { const b = buffer(key, w, h); b.g.filter = 'blur(' + px + 'px)'; b.g.drawImage(src, 0, 0); b.g.filter = 'none'; return b.c; }
  let cur = src, cw = w, ch = h, lvl = 0;
  while (px > 1.5 && cw > 8 && ch > 8) { cw >>= 1; ch >>= 1; const b = buffer(key + '_d' + (lvl++), cw, ch); b.g.drawImage(cur, 0, 0, cw, ch); cur = b.c; px /= 2; }
  const o = buffer(key, w, h); o.g.imageSmoothingQuality = 'high'; o.g.drawImage(cur, 0, 0, w, h); return o.c;
}
function halation(ctx, { threshold = 0.75, radius = 0.022, strength = 0.5, tint = [255, 80, 35], bloom = 0.3, scale = 0.25 } = {}) {
  const W = ctx.canvas.width, H = ctx.canvas.height, w = Math.max(8, Math.round(W * scale)), h = Math.max(8, Math.round(H * scale));
  const s = buffer('hal_s', w, h); s.g.drawImage(ctx.canvas, 0, 0, w, h);
  const img = s.g.getImageData(0, 0, w, h), d = img.data;
  for (let i = 0; i < d.length; i += 4) {
    const L = (0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2]) / 255;
    const m = Math.pow(clamp((L - threshold) / (1 - threshold)), 2);
    d[i] = (tint[0] * (1 - bloom) + d[i] * bloom) * m;
    d[i + 1] = (tint[1] * (1 - bloom) + d[i + 1] * bloom) * m;
    d[i + 2] = (tint[2] * (1 - bloom) + d[i + 2] * bloom) * m;
    d[i + 3] = 255;
  }
  s.g.putImageData(img, 0, 0);
  const bl = blurred(s.c, radius * H * scale, 'hal_b');
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalCompositeOperation = 'screen'; ctx.globalAlpha = strength; ctx.drawImage(bl, 0, 0, W, H); ctx.restore();
}
const _grain = new Map();
function grainTile(seed, size, idx) {
  const key = seed + '_' + size + '_' + idx; let c = _grain.get(key); if (c) return c;
  c = mkCanvas(size, size); const g = c.getContext('2d'), img = g.createImageData(size, size), r = rng(seed * 977 + idx * 131);
  for (let i = 0; i < size * size; i++) { const v = 128 + ((r() + r() + r() - 1.5) / 1.5) * 127; img.data[i * 4] = img.data[i * 4 + 1] = img.data[i * 4 + 2] = v; img.data[i * 4 + 3] = 255; }
  g.putImageData(img, 0, 0); _grain.set(key, c); return c;
}
function filmGrain(ctx, t, { fps = 24, fine = 0.08, coarse = 0.05, seed = 1, tiles = 6, size = 256 } = {}) {
  const W = ctx.canvas.width, H = ctx.canvas.height, f = Math.floor(t * fps + 1e-6);
  ctx.save(); ctx.globalCompositeOperation = 'overlay';
  [[fine, 1, 0], [coarse, 2.2, 101]].forEach(([amt, sc, salt]) => {
    if (amt <= 0) return;
    const tile = grainTile(seed + salt, size, f % tiles), ox = Math.floor(hash2(f, 3 + salt) * size), oy = Math.floor(hash2(f, 7 + salt) * size);
    ctx.setTransform(sc, 0, 0, sc, -ox, -oy); ctx.globalAlpha = amt; ctx.fillStyle = ctx.createPattern(tile, 'repeat'); ctx.fillRect(0, 0, (W + ox) / sc + 2, (H + oy) / sc + 2);
  });
  ctx.restore();
}
function vignette(ctx, { amount = 0.35, softness = 0.65 } = {}) {
  const W = ctx.canvas.width, H = ctx.canvas.height, R = Math.hypot(W, H) / 2;
  const g = ctx.createRadialGradient(W / 2, H / 2, R * (1 - softness), W / 2, H / 2, R);
  g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,' + amount + ')');
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.fillStyle = g; ctx.fillRect(0, 0, W, H); ctx.restore();
}

/* ---------- transitions & shot sequencer ---------- */
function dirBlur(src, dx, dy, len, n, key) {
  const b = buffer(key, src.width, src.height);
  for (let i = 0; i < n; i++) { const o = (n > 1 ? i / (n - 1) - 0.5 : 0) * len; b.g.globalAlpha = 1 / (i + 1); b.g.drawImage(src, dx * o, dy * o); }
  return b.c;
}
function zoomBlur(src, amt, n, key) {
  const W = src.width, H = src.height, b = buffer(key, W, H);
  for (let i = 0; i < n; i++) { const s = 1 + amt * (i / Math.max(1, n - 1)); b.g.globalAlpha = 1 / (i + 1); b.g.drawImage(src, (W - W * s) / 2, (H - H * s) / 2, W * s, H * s); }
  return b.c;
}
const DIRS = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };
function transition(ctx, p, drawA, drawB, type = 'whipPan', o = {}) {
  const W = ctx.canvas.width, H = ctx.canvas.height; p = clamp(p);
  const A = buffer('tr_a', W, H), B = buffer('tr_b', W, H); drawA(A.g); drawB(B.g);
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0);
  if (type === 'whipPan') {
    const dirKey = o.direction === -1 ? 'left' : o.direction === 1 ? 'right' : (o.direction || 'left');
    const [dx, dy] = DIRS[dirKey] || DIRS.left, D = dx ? W : H, ease = E.inOutExpo, e = ease(p);
    const len = Math.min((o.maxBlur ?? 0.35) * D, vel(ease, p) * D * 0.05);
    const n = len > 4 ? Math.min(14, 4 + Math.round(len / 40)) : 1;
    const a = n > 1 ? dirBlur(A.c, dx, dy, len, n, 'tr_ab') : A.c;
    const b = n > 1 ? dirBlur(B.c, dx, dy, len, n, 'tr_bb') : B.c;
    ctx.drawImage(a, dx * e * D, dy * e * D); ctx.drawImage(b, dx * (e - 1) * D, dy * (e - 1) * D);
  } else if (type === 'zoomThrough') {
    const pa = clamp(p / 0.55), pb = clamp((p - 0.45) / 0.55), mix = smooth(p, 0.42, 0.58);
    const sA = 1 + (o.depth ?? 2.5) * E.inExpo(pa), sB = 1 + 0.6 * (1 - E.outExpo(pb));
    const put = (src, s, amt, key, alpha) => { const img = amt > 0.01 ? zoomBlur(src, amt, 8, key) : src; ctx.globalAlpha = alpha; ctx.drawImage(img, (W - W * s) / 2, (H - H * s) / 2, W * s, H * s); };
    put(B.c, sB, 0.22 * (1 - E.outExpo(pb)), 'tr_bz', 1);
    if (mix < 1) put(A.c, sA, 0.28 * E.inExpo(pa), 'tr_az', 1 - mix);
    const fl = (o.flash ?? 0.35) * bell(prog(p, 0.4, 0.6));
    if (fl > 0) { ctx.globalAlpha = fl; ctx.fillStyle = o.flashColor || '#fff'; ctx.fillRect(0, 0, W, H); }
  } else if (type === 'maskWipe') {
    ctx.drawImage(A.c, 0, 0);
    const D = Math.hypot(W, H), e = lerp(-D / 2, D / 2, E.inOutCubic(p)), ang = ((o.angleDeg ?? 15) * Math.PI) / 180;
    ctx.save(); ctx.translate(W / 2, H / 2); ctx.rotate(ang); ctx.beginPath(); ctx.rect(-D / 2, -D / 2, e + D / 2, D);
    if (o.edgeColor) { ctx.fillStyle = o.edgeColor; ctx.fillRect(e - (o.edgeWidth ?? 10), -D / 2, o.edgeWidth ?? 10, D); }
    ctx.restore(); ctx.clip(); ctx.drawImage(B.c, 0, 0);
  } else if (type === 'flash') {
    ctx.drawImage(p < 0.5 ? A.c : B.c, 0, 0); ctx.globalAlpha = bell(p); ctx.fillStyle = o.flashColor || '#fff'; ctx.fillRect(0, 0, W, H);
  } else if (type === 'crossDissolve') {
    ctx.drawImage(A.c, 0, 0); ctx.globalAlpha = E.inOutCubic(p); ctx.drawImage(B.c, 0, 0);
  } else {
    ctx.drawImage(p < 0.5 ? A.c : B.c, 0, 0);
  }
  ctx.restore();
}
function sequence(ctx, t, shots) {
  if (!Array.isArray(shots) || !shots.length) return { index: -1, transition: null };
  for (let i = 0; i < shots.length - 1; i++) {
    const s = shots[i], n = shots[i + 1], tr = s.out;
    if (!tr || tr.type === 'hardCut' || tr.type === 'none' || !(tr.durSec > 0)) continue;
    const a = s.end - tr.durSec / 2, b = s.end + tr.durSec / 2;
    if (t >= a && t < b) { transition(ctx, (t - a) / (b - a), g => s.draw(g, t - s.start), g => n.draw(g, Math.max(0, t - n.start)), tr.type, tr); return { index: i, transition: tr.type }; }
  }
  let i = shots.findIndex(s => t >= s.start && t < s.end);
  if (i < 0) i = shots.length - 1;
  shots[i].draw(ctx, Math.max(0, t - shots[i].start));
  return { index: i, transition: null };
}
const beatPhase = (t, bpm, offset = 0) => { const b = ((t - offset) * bpm) / 60; return { index: Math.floor(b), phase: b - Math.floor(b) }; };
const beatPulse = (t, bpm, offset = 0, decay = 7) => { const { phase } = beatPhase(t, bpm, offset); return t < offset ? 0 : Math.exp(-decay * phase * (60 / bpm)); };

let _params = {};
function setParams(p) { _params = p || {}; }
function P(key, def, lo, hi) { const v = _params[key]; return typeof v === 'number' && Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : def; }
function tint(hex, dh = 0, ds = 0, dl = 0) {
  const n = parseInt(String(hex || '#000000').replace('#', ''), 16);
  const r = ((n >> 16) & 255) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn;
  let h = 0, s = d ? d / (1 - Math.abs(2 * l - 1)) : 0;
  if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h = ((h * 60 + dh) % 360 + 360) % 360; s = clamp(s + ds); const L = clamp(l + dl);
  const c = (1 - Math.abs(2 * L - 1)) * s, x = c * (1 - Math.abs((h / 60) % 2 - 1)), m = L - c / 2;
  const [R, G, B] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  return '#' + [R, G, B].map(v => Math.round((v + m) * 255).toString(16).padStart(2, '0')).join('');
}

const pop = {
  sunburst(ctx, o = {}) {
    const cx = o.cx ?? 540, cy = o.cy ?? 960, rays = o.rays ?? 20, R = o.R ?? 1800, rot = o.rot ?? 0;
    const cA = o.colorA || '#FDC42A', cB = o.colorB || '#F59E0B';
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(rot);
    ctx.fillStyle = cB; ctx.fillRect(-R, -R, R * 2, R * 2);
    ctx.fillStyle = cA;
    const step = TAU / rays;
    for (let i = 0; i < rays; i += 2) {
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.arc(0, 0, R, i * step, (i + 1) * step); ctx.closePath(); ctx.fill();
    }
    ctx.restore();
  },
  halftone(ctx, o = {}) {
    const x0 = o.x ?? 0, y0 = o.y ?? 0, w = o.w ?? 1080, h = o.h ?? 1920;
    const step = o.step ?? 30, maxR = o.maxR ?? 9, color = o.color || 'rgba(0,0,0,0.16)';
    const radial = !!o.radial, cx = o.cx ?? (x0 + w / 2), cy = o.cy ?? (y0 + h / 2), maxD = Math.hypot(w, h) * 0.52;
    ctx.save(); ctx.fillStyle = color;
    for (let y = y0 + step / 2; y < y0 + h; y += step) {
      const rowOff = (Math.floor((y - y0) / step) % 2) * (step / 2);
      for (let x = x0 + rowOff; x < x0 + w; x += step) {
        const d = radial ? clamp(Math.hypot(x - cx, y - cy) / (maxD || 1)) : 0.72;
        const r = maxR * (radial ? (0.28 + 0.72 * d) : 0.75);
        if (r > 0.6) { ctx.beginPath(); ctx.arc(x, y, r, 0, TAU); ctx.fill(); }
      }
    }
    ctx.restore();
  },
  dhakaBorder(ctx, o = {}) {
    const y = o.y ?? 0, h = o.h ?? 64, W = o.W ?? 1080;
    const rot = o.rot ?? 0, cx0 = o.cx ?? W / 2, phase = o.phase ?? 0;
    const bg = o.bg || '#2b0f1b';
    const colors = o.colors || ['#a10a30', '#f97316', '#00a86b', '#fdc42a', '#fffdf2'];
    const tw = Math.max(24, h * 0.92);
    ctx.save();
    if (rot) { ctx.translate(cx0, y + h / 2); ctx.rotate(rot); ctx.translate(-W / 2, -(h / 2)); }
    else { ctx.translate(0, y); }
    ctx.beginPath(); ctx.rect(0, 0, W, h); ctx.clip();
    // Crisp dark woven base + outer white/black selvedge bars
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, h);
    ctx.fillStyle = '#fffdf2'; ctx.fillRect(0, 0, W, 3); ctx.fillRect(0, h - 3, W, 3);
    ctx.fillStyle = colors[3]; ctx.fillRect(0, 4, W, 3); ctx.fillRect(0, h - 7, W, 3);
    // Layered diamond tapestry weave (authentic Nepali Dhaka palpa/topi geometry)
    const startX = -tw * 2 + (phase % tw);
    for (let x = startX; x < W + tw * 2; x += tw) {
      const cx = x + tw / 2, cy = h / 2;
      const drawDiamond = (rx, ry, fill, stroke, lw = 1) => {
        ctx.beginPath();
        ctx.moveTo(cx, cy - ry); ctx.lineTo(cx + rx, cy); ctx.lineTo(cx, cy + ry); ctx.lineTo(cx - rx, cy);
        ctx.closePath();
        if (fill) { ctx.fillStyle = fill; ctx.fill(); }
        if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw; ctx.stroke(); }
      };
      // Interlocking diagonal weave cross-bars
      ctx.fillStyle = colors[0];
      ctx.beginPath(); ctx.moveTo(x, 8); ctx.lineTo(cx, cy); ctx.lineTo(x, h - 8); ctx.closePath(); ctx.fill();
      ctx.fillStyle = colors[1];
      ctx.beginPath(); ctx.moveTo(x + tw, 8); ctx.lineTo(cx, cy); ctx.lineTo(x + tw, h - 8); ctx.closePath(); ctx.fill();
      // Outer nested woven diamond + stepped teeth
      drawDiamond(tw * 0.44, h * 0.39, colors[2], colors[4], 1.5);
      drawDiamond(tw * 0.32, h * 0.28, colors[0], '#1a0820', 1);
      drawDiamond(tw * 0.20, h * 0.17, colors[3], null);
      drawDiamond(tw * 0.09, h * 0.08, colors[4], null);
      // Corner micro-diamonds at intersections
      ctx.fillStyle = colors[4];
      ctx.fillRect(x - 3, cy - 3, 6, 6);
      ctx.fillStyle = colors[3];
      ctx.fillRect(x - 2, 10, 4, 4);
      ctx.fillRect(x - 2, h - 14, 4, 4);
    }
    ctx.restore();
  },
  scallopMedallion(ctx, o = {}) {
    const cx = o.cx ?? 540, cy = o.cy ?? 1060, r = o.r ?? 320, lobes = o.lobes ?? 18, rot = o.rot ?? 0;
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(rot);
    // Drop shadow
    ctx.save(); ctx.translate(10, 14);
    ctx.fillStyle = 'rgba(20,10,20,0.4)';
    ctx.beginPath();
    for (let i = 0; i <= 120; i++) {
      const a = (i / 120) * TAU;
      const rr = r + 24 * Math.abs(Math.sin(a * lobes * 0.5));
      if (i === 0) ctx.moveTo(Math.cos(a) * rr, Math.sin(a) * rr); else ctx.lineTo(Math.cos(a) * rr, Math.sin(a) * rr);
    }
    ctx.closePath(); ctx.fill(); ctx.restore();
    // Outer white sticker ring
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    for (let i = 0; i <= 120; i++) {
      const a = (i / 120) * TAU;
      const rr = r + 24 * Math.abs(Math.sin(a * lobes * 0.5));
      if (i === 0) ctx.moveTo(Math.cos(a) * rr, Math.sin(a) * rr); else ctx.lineTo(Math.cos(a) * rr, Math.sin(a) * rr);
    }
    ctx.closePath(); ctx.fill();
    // Gold border ring
    ctx.fillStyle = o.outerColor || '#FDC42A';
    ctx.beginPath(); ctx.arc(0, 0, r * 0.92, 0, TAU); ctx.fill();
    // Inner disc
    ctx.fillStyle = o.innerColor || '#1B4DFF';
    ctx.beginPath(); ctx.arc(0, 0, r * 0.85, 0, TAU); ctx.fill();
    ctx.restore();
  },
  heartStamp(ctx, o = {}) {
    const cx = o.cx ?? 540, cy = o.cy ?? 960, sz = o.size ?? 320, rot = o.rot ?? 0;
    const drawHeart = (s) => {
      ctx.beginPath();
      ctx.moveTo(0, s * 0.35);
      ctx.bezierCurveTo(-s * 0.62, -s * 0.25, -s * 0.45, -s * 0.72, 0, -s * 0.32);
      ctx.bezierCurveTo(s * 0.45, -s * 0.72, s * 0.62, -s * 0.25, 0, s * 0.35);
      ctx.closePath();
    };
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(rot);
    ctx.save(); ctx.translate(10, 14); drawHeart(sz * 1.07); ctx.fillStyle = 'rgba(20,10,18,0.42)'; ctx.fill(); ctx.restore();
    drawHeart(sz * 1.08); ctx.fillStyle = o.border || '#FFFFFF'; ctx.fill();
    drawHeart(sz); ctx.fillStyle = o.fill || '#FDC42A'; ctx.fill();
    ctx.restore();
  },
  speechBubble(ctx, o = {}) {
    const cx = o.cx ?? 540, cy = o.cy ?? 460, w = o.w ?? 640, h = o.h ?? 300, r = o.r ?? 54, rot = o.rot ?? -0.04;
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(rot);
    const rr = (pad, fill) => {
      const x = -w / 2 - pad, y = -h / 2 - pad, ww = w + pad * 2, hh = h + pad * 2;
      ctx.beginPath(); ctx.roundRect(x, y, ww, hh, r + pad * 0.6);
      ctx.moveTo(-40, h / 2 + pad - 4); ctx.lineTo(-95, h / 2 + pad + 62); ctx.lineTo(35, h / 2 + pad - 4);
      ctx.fillStyle = fill; ctx.fill();
    };
    ctx.save(); ctx.translate(12, 16); rr(14, 'rgba(20,10,18,0.45)'); ctx.restore();
    rr(14, o.border || '#FFFFFF');
    rr(0, o.fill || '#E11D48');
    ctx.restore();
  },
  marigoldFlower(ctx, o = {}) {
    const cx = o.cx ?? 200, cy = o.cy ?? 200, r = o.r ?? 64, rot = o.rot ?? 0;
    const c1 = o.color || '#FF8C00', c2 = o.inner || '#FFD43B';
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(rot);
    for (let ring = 0; ring < 3; ring++) {
      const cnt = 14 - ring * 3, rr = r * (1 - ring * 0.28);
      ctx.fillStyle = ring === 2 ? '#D9480F' : (ring === 1 ? c2 : c1);
      for (let i = 0; i < cnt; i++) {
        const a = (i / cnt) * TAU + ring * 0.22;
        ctx.save(); ctx.rotate(a);
        ctx.beginPath(); ctx.ellipse(rr * 0.62, 0, rr * 0.42, rr * 0.22, 0, 0, TAU); ctx.fill();
        ctx.restore();
      }
    }
    ctx.restore();
  },
  stickerText(ctx, text, o = {}) {
    const x = o.x ?? 540, y = o.y ?? 960, rot = o.rot ?? 0, sc = o.scale ?? 1;
    const font = o.font || '900 132px "Noto Sans Devanagari", "Nirmala UI", "Inter", sans-serif';
    const fill = o.fill || '#FFFFFF', stroke = o.stroke || '#FFFFFF', outer = o.outer || '#1C1427';
    const ow = o.outlineW ?? 22, sx = o.shadowX ?? 9, sy = o.shadowY ?? 12;
    const extrude = Math.max(0, Math.min(24, Math.floor(o.extrude ?? 0)));
    ctx.save(); ctx.translate(x, y); ctx.rotate(rot); ctx.scale(sc, sc);
    ctx.font = font; ctx.textAlign = o.align || 'center'; ctx.textBaseline = 'middle';
    ctx.lineJoin = 'round'; ctx.miterLimit = 2;
    if (o.echoColor) {
      const ex = o.echoX ?? 16, ey = o.echoY ?? 28;
      ctx.lineWidth = o.echoWidth ?? Math.max(6, ow * 0.48);
      ctx.strokeStyle = o.echoColor;
      ctx.strokeText(text, ex, ey);
    }
    if (extrude > 0) {
      // Solid 3D stacked extrusion shadow (iconic pop-art poster look)
      for (let i = extrude; i >= 1; i--) {
        const dx = (sx / extrude) * i;
        const dy = (sy / extrude) * i;
        ctx.lineWidth = ow + 6; ctx.strokeStyle = outer; ctx.strokeText(text, dx, dy);
        ctx.fillStyle = outer; ctx.fillText(text, dx, dy);
      }
    } else if (sx !== 0 || sy !== 0) {
      // Offset drop shadow
      ctx.lineWidth = ow + 8; ctx.strokeStyle = outer; ctx.strokeText(text, sx, sy);
      ctx.fillStyle = outer; ctx.fillText(text, sx, sy);
    }
    // Crisp die-cut sticker border
    ctx.lineWidth = ow; ctx.strokeStyle = stroke; ctx.strokeText(text, 0, 0);
    // Rich fill
    ctx.fillStyle = fill; ctx.fillText(text, 0, 0);
    ctx.restore();
  },
  starBadge(ctx, o = {}) {
    const cx = o.cx ?? 540, cy = o.cy ?? 960, outerR = o.outerR ?? 260, innerR = o.innerR ?? 145, points = o.points ?? 5, rot = o.rot ?? -0.18;
    const drawStar = (pad) => {
      ctx.beginPath();
      for (let i = 0; i < points * 2; i++) {
        const a = (i * Math.PI) / points + rot;
        const rr = (i % 2 === 0 ? outerR : innerR) + pad;
        if (i === 0) ctx.moveTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr);
        else ctx.lineTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr);
      }
      ctx.closePath();
    };
    ctx.save(); ctx.lineJoin = 'round';
    ctx.save(); ctx.translate(12, 16); drawStar(18); ctx.fillStyle = 'rgba(20,10,18,0.42)'; ctx.fill(); ctx.restore();
    drawStar(20); ctx.fillStyle = o.border || '#FFFFFF'; ctx.fill();
    drawStar(0); ctx.fillStyle = o.fill || '#E11D48'; ctx.fill();
    ctx.restore();
  },
  burstTicks(ctx, cx, cy, tLocal, o = {}) {
    const dur = o.dur ?? 0.36;
    if (tLocal < 0 || tLocal > dur) return;
    const p = tLocal / dur;
    const r0 = (o.rInner ?? 220) + p * 180;
    const len = (o.len ?? 90) * (1 - E.outCubic(p));
    const count = o.count ?? 14;
    const colors = o.colors || ['#1C1427', '#CE0E3B', '#1B4DFF', '#FDC42A'];
    ctx.save(); ctx.translate(cx, cy); ctx.lineCap = 'round'; ctx.globalAlpha = 1 - p * 0.92;
    for (let i = 0; i < count; i++) {
      const a = (i / count) * TAU + (o.rot ?? 0);
      ctx.strokeStyle = colors[i % colors.length];
      ctx.lineWidth = Math.max(2, (o.width ?? 14) * (1 - p * 0.6));
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * r0, Math.sin(a) * r0);
      ctx.lineTo(Math.cos(a) * (r0 + len), Math.sin(a) * (r0 + len));
      ctx.stroke();
    }
    ctx.restore();
  },
  echoSlamText(ctx, text, tLocal, o = {}) {
    // Signature Nepali pop-art rainbow echo-collapse trail (exact match to kanchi-mayalu-her frames!)
    const x = o.x ?? 540, y = o.y ?? 960, rot = o.rot ?? -0.025;
    const font = o.font || '900 198px "Noto Sans Devanagari", "Nirmala UI", "Inter", sans-serif';
    const settle = clamp(tLocal / (o.settleDur ?? 0.34));
    const sp = springMotion(Math.max(0, tLocal), { stiffness: o.stiffness ?? 260, damping: o.damping ?? 13 });
    const sc = (0.76 + 0.24 * Math.min(1.22, Number.isFinite(sp.x) ? sp.x : 1)) * (o.scale ?? 1);
    const trailColors = o.trailColors || ['#00C2FF', '#FF4D8D', '#FF922B', '#1B4DFF'];
    const gapMax = o.gapMax ?? 96;
    const gap = gapMax * (1 - E.outExpo(settle));
    ctx.save();
    // Trailing stacked rainbow echoes collapsing from above
    if (gap > 2.5) {
      for (let i = trailColors.length; i >= 1; i--) {
        ctx.save();
        ctx.globalAlpha = (1 - settle * 0.72) * (0.45 + (trailColors.length - i) * 0.14);
        pop.stickerText(ctx, text, {
          x: x + Math.sin(i * 1.4) * gap * 0.08,
          y: y - i * gap,
          font, fill: trailColors[i - 1], stroke: '#FFFFFF', outer: '#1C1427',
          outlineW: (o.outlineW ?? 26) * 0.85, rot, scale: sc * (1 - i * 0.02),
          shadowX: 4, shadowY: 6,
        });
        ctx.restore();
      }
    }
    // Primary sharp die-cut sticker word
    pop.stickerText(ctx, text, {
      x, y, font, fill: o.fill || '#CE0E3B', stroke: o.stroke || '#FFFFFF',
      outer: o.outer || '#1C1427', outlineW: o.outlineW ?? 30, rot, scale: sc,
    });
    if (o.burst !== false) pop.burstTicks(ctx, x, y, tLocal, { rInner: o.burstR ?? 210, len: 105, dur: 0.34, count: 14 });
    ctx.restore();
  },
  syllables(text, tLocal, stepDur = 0.22) {
    // Devanagari grapheme-cluster safe progressive reveal (NEVER breaks conjuncts like न्छी!)
    const parts = clusters(text);
    const n = Math.max(1, Math.min(parts.length, 1 + Math.floor(Math.max(0, tLocal) / stepDur)));
    return parts.slice(0, n).join('');
  },
  energyAt(arr, t, fps = 30) {
    if (!Array.isArray(arr) || !arr.length) return 0;
    const f = Math.max(0, t * fps);
    const i0 = Math.min(arr.length - 1, Math.floor(f));
    const i1 = Math.min(arr.length - 1, i0 + 1);
    return lerp(arr[i0] || 0, arr[i1] || 0, f - i0);
  },
  directionalBlur(ctx, drawFn, vx, vy, samples = 5) {
    const mag = Math.hypot(vx, vy);
    if (mag < 6) { drawFn(ctx); return; }
    const W = ctx.canvas.width, H = ctx.canvas.height;
    const b = buffer('pop_dblur', W, H);
    drawFn(b.g);
    ctx.save();
    for (let i = 0; i < samples; i++) {
      const k = (i / (samples - 1)) - 0.5;
      ctx.globalAlpha = 1 / samples;
      ctx.drawImage(b.c, vx * k, vy * k);
    }
    ctx.restore();
  },
  squashPop(tLocal, stiffness = 280, damping = 12) {
    // Area-preserving After Effects rubbery squash & stretch on entrance / beat hits
    const sp = springMotion(Math.max(0, tLocal), { stiffness, damping });
    const velAmt = clamp((Number.isFinite(sp.v) ? sp.v : 0) * 0.045, -0.28, 0.28);
    const sc = Math.max(0.05, Math.min(1.26, Number.isFinite(sp.x) ? sp.x : 1));
    return { sx: sc * (1 - velAmt * 0.45), sy: sc * (1 + velAmt * 0.45), pos: sc };
  },
  rgbSplitText(ctx, text, tLocal, o = {}) {
    // Brief chromatic aberration split flash on heavy drum hits
    const dur = o.dur ?? 0.16;
    const p = clamp(tLocal / dur);
    const shift = (o.maxShift ?? 22) * (1 - E.outExpo(p));
    if (shift > 1.2) {
      ctx.save(); ctx.globalCompositeOperation = 'screen'; ctx.globalAlpha = (1 - p) * 0.72;
      pop.stickerText(ctx, text, { ...o, x: (o.x ?? 540) - shift, fill: '#00F0FF', stroke: '#00F0FF', outer: 'rgba(0,0,0,0)', shadowX: 0, shadowY: 0, outlineW: 6 });
      pop.stickerText(ctx, text, { ...o, x: (o.x ?? 540) + shift, fill: '#FF2A6D', stroke: '#FF2A6D', outer: 'rgba(0,0,0,0)', shadowX: 0, shadowY: 0, outlineW: 6 });
      ctx.restore();
    }
    pop.stickerText(ctx, text, o);
  },
  cameraPanFrame(ctx, drawWorld, camX, camY, prevCamX, prevCamY, zoom = 1, rot = 0) {
    // True continuous 60fps virtual camera with velocity-driven directional motion blur!
    const vx = (camX - prevCamX) * 0.85;
    const vy = (camY - prevCamY) * 0.85;
    const speed = Math.hypot(vx, vy);
    const renderCam = (g) => {
      const W = g.canvas.width, H = g.canvas.height;
      g.save();
      g.translate(W / 2, H / 2);
      g.scale(zoom, zoom);
      g.rotate(rot);
      g.translate(-camX, -camY);
      drawWorld(g);
      g.restore();
    };
    if (speed > 8) pop.directionalBlur(ctx, renderCam, vx, vy, Math.min(7, 3 + Math.round(speed / 35)));
    else renderCam(ctx);
  },
  nepaliGirlAvatar(ctx, o = {}) {
    const cx = o.cx ?? 540, cy = o.cy ?? 1080, sc = o.scale ?? 1;
    const beat = o.beat ?? 0, tilt = o.tilt ?? 0, smile = o.smile ?? 1, blink = !!o.blink;
    const crown = o.crown !== false;
    const jhumkaLag = Math.sin((o.t ?? 0) * 6.5 - 0.8) * (0.14 + beat * 0.25);
    ctx.save();
    ctx.translate(cx, cy - beat * 16);
    ctx.rotate(tilt);
    ctx.scale(sc * (1 + beat * 0.045), sc * (1 - beat * 0.015 + beat * 0.04));
    // Tight die-cut sticker aura hugging hair + shoulders
    ctx.save(); ctx.fillStyle = '#FFFFFF';
    ctx.beginPath(); ctx.ellipse(0, -10, 152, 166, 0, 0, TAU); ctx.fill();
    ctx.beginPath(); ctx.ellipse(0, 200, 192, 134, 0, Math.PI, TAU); ctx.lineTo(192, 286); ctx.lineTo(-192, 286); ctx.closePath(); ctx.fill();
    ctx.restore();
    // Shoulders & traditional maroon Dhaka shawl with smooth shading gradient
    const shawlGrad = ctx.createLinearGradient(-160, 120, 160, 280);
    shawlGrad.addColorStop(0, '#8E1734'); shawlGrad.addColorStop(0.5, '#6E1128'); shawlGrad.addColorStop(1, '#470A19');
    ctx.fillStyle = shawlGrad;
    ctx.beginPath(); ctx.ellipse(0, 215, 178, 128, 0, Math.PI, TAU); ctx.lineTo(178, 275); ctx.lineTo(-178, 275); ctx.closePath(); ctx.fill();
    // Gold Dhaka weave trim on shawl
    ctx.strokeStyle = '#FDC42A'; ctx.lineWidth = 9; ctx.beginPath(); ctx.moveTo(-125, 140); ctx.lineTo(0, 260); ctx.lineTo(125, 140); ctx.stroke();
    ctx.strokeStyle = '#F5EFE2'; ctx.lineWidth = 3.5; ctx.setLineDash([10, 8]); ctx.beginPath(); ctx.moveTo(-115, 134); ctx.lineTo(0, 246); ctx.lineTo(115, 134); ctx.stroke(); ctx.setLineDash([]);
    // Green pote bead necklace with golden tilahari pendant
    for (let i = -6; i <= 6; i++) {
      ctx.fillStyle = i % 2 === 0 ? '#1FB173' : '#126E48';
      ctx.beginPath(); ctx.arc(i * 15, 145 + Math.cos(i * 0.25) * 44, 7.8, 0, TAU); ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,0.42)';
      ctx.beginPath(); ctx.arc(i * 15 - 2, 143 + Math.cos(i * 0.25) * 44, 2.2, 0, TAU); ctx.fill();
    }
    ctx.fillStyle = '#FDC42A'; ctx.beginPath(); ctx.ellipse(0, 196, 21, 13, 0, 0, TAU); ctx.fill();
    ctx.fillStyle = '#E11D48'; ctx.beginPath(); ctx.arc(0, 196, 5.5, 0, TAU); ctx.fill();
    // Hair back with glossy sheen
    const hairGrad = ctx.createLinearGradient(0, -140, 0, 160);
    hairGrad.addColorStop(0, '#2B2338'); hairGrad.addColorStop(1, '#120F18');
    ctx.fillStyle = hairGrad;
    ctx.beginPath(); ctx.ellipse(0, -10, 138, 152, 0, 0, TAU); ctx.fill();
    ctx.beginPath(); ctx.ellipse(-108, 72, 46, 86, 0.2, 0, TAU); ctx.fill();
    ctx.beginPath(); ctx.ellipse(108, 72, 46, 86, -0.2, 0, TAU); ctx.fill();
    // Neck with soft jaw shadow
    ctx.fillStyle = '#E7B695'; ctx.fillRect(-30, 86, 60, 58);
    ctx.fillStyle = 'rgba(130,65,45,0.28)'; ctx.beginPath(); ctx.ellipse(0, 92, 36, 17, 0, 0, TAU); ctx.fill();
    // Face with smooth radial skin shading
    const skinGrad = ctx.createRadialGradient(-20, -28, 18, 0, 4, 120);
    skinGrad.addColorStop(0, '#FFE0C9'); skinGrad.addColorStop(0.68, '#F2C7A8'); skinGrad.addColorStop(1, '#DC9F7A');
    ctx.fillStyle = skinGrad; ctx.beginPath(); ctx.ellipse(0, -4, 102, 114, 0, 0, TAU); ctx.fill();
    // Soft rosy blush
    ctx.fillStyle = 'rgba(235, 80, 105, 0.34)';
    ctx.beginPath(); ctx.ellipse(-56, 26, 24, 13, 0, 0, TAU); ctx.fill();
    ctx.beginPath(); ctx.ellipse(56, 26, 24, 13, 0, 0, TAU); ctx.fill();
    // Swinging gold jhumka earrings (spring pendulum lag!)
    for (const side of [-1, 1]) {
      ctx.save(); ctx.translate(side * 102, 26); ctx.rotate(jhumkaLag * side);
      ctx.fillStyle = '#FDC42A'; ctx.beginPath(); ctx.arc(0, 0, 8, 0, TAU); ctx.fill();
      ctx.beginPath(); ctx.moveTo(-11, 22); ctx.lineTo(0, 4); ctx.lineTo(11, 22); ctx.closePath(); ctx.fill();
      ctx.fillStyle = '#CE0E3B'; ctx.beginPath(); ctx.arc(0, 24, 4, 0, TAU); ctx.fill();
      ctx.restore();
    }
    // Red Nepali tika / bindi
    ctx.fillStyle = '#CE0E3B'; ctx.beginPath(); ctx.arc(0, -34, 8.5, 0, TAU); ctx.fill();
    // Expressive eyebrows (lift slightly on beat!)
    const browLift = -beat * 4;
    ctx.strokeStyle = '#241B26'; ctx.lineWidth = 5; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(-60, -18 + browLift); ctx.quadraticCurveTo(-40, -33 + browLift, -18, -20 + browLift); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(18, -20 + browLift); ctx.quadraticCurveTo(40, -33 + browLift, 60, -18 + browLift); ctx.stroke();
    // Eyes with crisp shine & eyelashes
    if (blink) {
      ctx.strokeStyle = '#1E1622'; ctx.lineWidth = 5;
      ctx.beginPath(); ctx.moveTo(-54, 4); ctx.quadraticCurveTo(-38, 12, -22, 4); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(22, 4); ctx.quadraticCurveTo(38, 12, 54, 4); ctx.stroke();
    } else {
      for (const ex of [-38, 38]) {
        ctx.fillStyle = '#FFFFFF'; ctx.beginPath(); ctx.ellipse(ex, 4, 19.5, 13.5, 0, 0, TAU); ctx.fill();
        ctx.fillStyle = '#2A1814'; ctx.beginPath(); ctx.arc(ex, 4, 10.5, 0, TAU); ctx.fill();
        ctx.fillStyle = '#FFFFFF'; ctx.beginPath(); ctx.arc(ex - 4, -1, 4, 0, TAU); ctx.fill();
        ctx.beginPath(); ctx.arc(ex + 3.5, 7, 1.8, 0, TAU); ctx.fill();
        ctx.strokeStyle = '#1B1420'; ctx.lineWidth = 3.2;
        ctx.beginPath(); ctx.ellipse(ex, 4, 19.5, 13.5, 0, Math.PI * 1.05, Math.PI * 1.95); ctx.stroke();
      }
    }
    // Nose & cheerful glossy smile
    ctx.strokeStyle = '#C98F70'; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(0, 12); ctx.quadraticCurveTo(8, 30, 0, 36); ctx.stroke();
    ctx.fillStyle = '#E11D48';
    ctx.beginPath(); ctx.arc(0, 52, 26 * (0.7 + 0.3 * smile), 0, Math.PI); ctx.closePath(); ctx.fill();
    ctx.fillStyle = '#FFFFFF'; ctx.fillRect(-15, 52, 30, 7.5);
    // Glossy bangs / fringe + hair highlight arc
    ctx.fillStyle = hairGrad;
    ctx.beginPath();
    ctx.moveTo(-104, -18); ctx.quadraticCurveTo(-110, -124, 0, -128); ctx.quadraticCurveTo(110, -124, 104, -18);
    ctx.quadraticCurveTo(64, -76, 36, -54); ctx.quadraticCurveTo(14, -84, -8, -50);
    ctx.quadraticCurveTo(-36, -86, -64, -56); ctx.quadraticCurveTo(-84, -74, -104, -18);
    ctx.closePath(); ctx.fill();
    ctx.strokeStyle = 'rgba(255,255,255,0.22)'; ctx.lineWidth = 6; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.arc(0, -34, 86, Math.PI * 1.18, Math.PI * 1.48); ctx.stroke();
    // Marigold & crimson floral crown
    if (crown) {
      const flowers = [[-86, -88, 29, '#CE0E3B'], [-46, -118, 33, '#FF8C00'], [0, -130, 36, '#FDC42A'], [46, -118, 33, '#CE0E3B'], [86, -88, 29, '#FF8C00']];
      for (const [fx, fy, fr, fc] of flowers) pop.marigoldFlower(ctx, { cx: fx, cy: fy, r: fr, color: fc, inner: '#FFD43B', rot: beat * 0.22 + (o.t ?? 0) * 0.35 });
    }
    ctx.restore();
  },
};

const HFX = { TAU, clamp, lerp, prog, smooth, bell, hash1, hash2, rng, buffer, blurred, E, cubicBezier, vel, spring, springMotion, squashStretch, applySquash, motionBlur, smear, clusters, isDeva, layoutText, paintText, kineticText, subtitles, phrases, SAFE, lightCone, halation, filmGrain, vignette, transition, sequence, beatPhase, beatPulse, qa, setParams, P, tint, pop };
if (typeof module !== 'undefined' && module.exports) module.exports = HFX;
root.HFX = HFX;
})(typeof globalThis !== 'undefined' ? globalThis : this);`;
