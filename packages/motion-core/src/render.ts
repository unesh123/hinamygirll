import { clamp, perlin, seeded, spring } from './math';
import { compSize, DEFAULT_PARAMS, layerValues, type Comp } from './model';
import { drawKinetic } from './kinetic';
import { deg, DISPLAY, drawGlyphs, layoutLine, MONO, withLayerTransform, type Ctx, type Layout } from './text';

export interface RenderCache {
  text?: HTMLCanvasElement;
  tmp?: HTMLCanvasElement;
  grain?: HTMLCanvasElement;
  noise?: HTMLCanvasElement;
  particles?: { key: string; pts: Float32Array; step: number };
}

const canvasFor = (c: HTMLCanvasElement | undefined, w: number, h: number) => {
  const el = c ?? document.createElement('canvas');
  if (el.width !== w || el.height !== h) {
    el.width = w;
    el.height = h;
  }
  return el;
};

function drawTitle(c: Ctx, comp: Comp, t: number, W: number, H: number, s: number, cache: RenderCache) {
  const v = layerValues(comp, 'title', t);
  const p = comp.params;
  const { ink, accent } = comp.palette;
  const text = comp.title || ' ';

  switch (comp.preset) {
    case 'katana': {
      const a = p.angle * deg;
      const dir = [Math.cos(a), Math.sin(a)];
      const n = [-dir[1], dir[0]];
      const d = p.gap * v.fx;
      const splitReserve = Math.abs(dir[0]) * p.gap + Math.abs(n[0]) * p.gap * 0.06 + (H > W ? W * 0.08 : 0);
      const L = layoutLine(c, text, v.weight, v.scale, v.tracking, W, H, v.x, v.y, H > W ? 0.78 : 0.84, splitReserve);
      const R = Math.hypot(W, H) * 2;
      withLayerTransform(c, L, v, () => {
        for (const side of [1, -1]) {
          c.save();
          c.beginPath();
          c.moveTo(L.cx - dir[0] * R, L.cy - dir[1] * R);
          c.lineTo(L.cx + dir[0] * R, L.cy + dir[1] * R);
          c.lineTo(L.cx + dir[0] * R + n[0] * R * side, L.cy + dir[1] * R + n[1] * R * side);
          c.lineTo(L.cx - dir[0] * R + n[0] * R * side, L.cy - dir[1] * R + n[1] * R * side);
          c.closePath();
          c.clip();
          c.translate(dir[0] * d * 0.5 * side + n[0] * d * 0.06 * side, dir[1] * d * 0.5 * side + n[1] * d * 0.06 * side);
          drawGlyphs(c, L, ink);
          c.restore();
        }
        const blade = p.flash * 4 * v.fx * (1 - v.fx);
        if (blade > 0.01) {
          c.save();
          c.globalAlpha *= clamp(blade);
          c.strokeStyle = accent;
          c.shadowColor = accent;
          c.shadowBlur = 24 * s;
          c.lineWidth = 3;
          const len = L.total * 0.75 + d;
          c.beginPath();
          c.moveTo(L.cx - dir[0] * len, L.cy - dir[1] * len);
          c.lineTo(L.cx + dir[0] * len, L.cy + dir[1] * len);
          c.stroke();
          c.strokeStyle = '#ffffff';
          c.lineWidth = 1;
          c.stroke();
          c.restore();
        }
      });
      return L;
    }

    case 'kinetic': {
      const words = text.split(/\s+/).filter(Boolean);
      const beat = 60 / (p.bpm || 120);
      const longest = words.reduce((a, b) => (b.length > a.length ? b : a), '');
      const probe = layoutLine(c, longest, 700, 1, v.tracking, W * 0.9, H * 3);
      const size = Math.min(probe.size, (H * 0.8) / (words.length * 0.92)) * v.scale;
      const lineH = size * 0.92;
      const top = H / 2 + v.y - (lineH * words.length) / 2 + lineH * 0.5;
      const phase = (t % beat) / beat;
      const current = Math.floor(t / beat);
      const weight = clamp(v.weight + p.swing * Math.exp(-6 * phase) * v.fx, 300, 700);
      const blockL: Layout = { size, font: '', glyphs: [], y: 0, cx: W / 2 + v.x, cy: H / 2 + v.y, total: W * 0.6 };
      withLayerTransform(c, blockL, v, () => {
        words.forEach((w, i) => {
          const local = t - i * beat;
          if (local < 0) return;
          const sp = spring(local, 300, 12, 1);
          const sc = Math.max(0, 1 + (sp - 1) * (0.5 + p.punch * 0.5));
          c.font = `${Math.round(weight)} ${size}px ${DISPLAY}`;
          const ww = c.measureText(w).width;
          const shift = (i % 2 === 0 ? -1 : 1) * W * 0.06;
          c.save();
          c.translate(W / 2 + v.x + shift, top + i * lineH);
          c.scale(sc, sc);
          c.fillStyle = i === current % Math.max(1, words.length) ? accent : ink;
          c.textBaseline = 'middle';
          c.fillText(w, -ww / 2, 0);
          c.restore();
        });
      });
      return { ...blockL, y: top + lineH * (words.length - 0.5) };
    }

    case 'speedlines': {
      const dt = t - p.impact;
      const shake = dt >= 0 ? p.shake * Math.exp(-8 * dt) : 0;
      const sx = shake * Math.sin(2 * Math.PI * 18 * dt);
      const sy = shake * 0.6 * Math.cos(2 * Math.PI * 14 * dt);
      const trailStep = 60 * Math.min(1, W / 1920);
      const L = layoutLine(c, text, v.weight, v.scale, v.tracking, W, H, v.x + sx, v.y + sy, H > W ? 0.78 : 0.84, p.shake * 2);
      withLayerTransform(c, L, v, () => {
        if (dt < 0) {
          for (let k = 4; k >= 1; k--) {
            c.save();
            c.globalAlpha *= 0.12 * (5 - k) * v.fx;
            c.translate(-k * trailStep * v.fx, 0);
            drawGlyphs(c, L, accent);
            c.restore();
          }
        }
        c.save();
        c.transform(1, 0, dt < 0 ? -0.18 * v.fx : 0, 1, 0, 0);
        c.translate(dt < 0 ? L.cy * 0.18 * v.fx : 0, 0);
        drawGlyphs(c, L, ink);
        c.restore();
      });
      return L;
    }

    case 'aura': {
      const L = layoutLine(c, text, v.weight, v.scale, v.tracking, W, H, v.x, v.y);
      const per = (i: number) => {
        const pr = clamp((t - i * p.stagger) / 1.1);
        const e = 1 - Math.pow(1 - pr, 3);
        return { a: e, dy: (1 - e) * 40, blur: (1 - e) * 18 * s };
      };
      withLayerTransform(c, L, v, () => {
        if (p.glow * v.fx > 0.5) {
          c.save();
          c.shadowColor = accent;
          c.shadowBlur = p.glow * v.fx * s;
          c.globalAlpha *= 0.9;
          drawGlyphs(c, L, accent, per);
          c.restore();
        }
        drawGlyphs(c, L, ink, per);
      });
      return L;
    }

    case 'spring': {
      const L = layoutLine(c, text, v.weight, v.scale, v.tracking, W, H, v.x, v.y);
      withLayerTransform(c, L, v, () =>
        drawGlyphs(c, L, ink, (i) => {
          const lt = t - i * p.stagger;
          const sv = spring(lt, p.stiffness, p.damping, p.mass);
          return { dy: p.drop * v.fx * (1 - sv), r: (1 - sv) * 24 * (i % 2 ? 1 : -1) * v.fx, a: lt <= 0 ? 0 : clamp(sv * 4) };
        }),
      );
      return L;
    }

    case 'disintegrate': {
      const L = layoutLine(c, text, v.weight, v.scale, v.tracking, W, H, 0, 0);
      const step = Math.max(2, Math.round(p.density));
      const key = `${text}|${Math.round(v.weight)}|${v.scale.toFixed(2)}|${v.tracking.toFixed(3)}|${step}|${W}x${H}`;
      if (cache.particles?.key !== key) {
        const q = 0.5;
        const off = document.createElement('canvas');
        off.width = Math.ceil(W * q);
        off.height = Math.ceil(H * q);
        const oc = off.getContext('2d', { willReadFrequently: true })!;
        oc.scale(q, q);
        drawGlyphs(oc, L, '#fff');
        const img = oc.getImageData(0, 0, off.width, off.height).data;
        const pts: number[] = [];
        const st = Math.max(1, Math.round(step * q));
        for (let y = 0; y < off.height; y += st) for (let x = 0; x < off.width; x += st) if (img[(y * off.width + x) * 4 + 3] > 128) pts.push(x / q, y / q);
        cache.particles = { key, pts: new Float32Array(pts), step };
      }
      const { pts } = cache.particles;
      const fxAmt = v.fx;
      withLayerTransform(c, { ...L, cx: L.cx + v.x, cy: L.cy + v.y }, v, () => {
        c.translate(v.x, v.y);
        c.fillStyle = ink;
        const sz = step * 1.05;
        const baseA = clamp(v.opacity);
        for (let i = 0; i < pts.length; i += 2) {
          const px = pts[i], py = pts[i + 1];
          const local = t - p.start - (px / W) * p.sweep;
          if (local <= 0) {
            c.globalAlpha = baseA;
            c.fillStyle = ink;
            c.fillRect(px, py, sz, sz);
            continue;
          }
          const a = 1 - local / 1.8;
          if (a <= 0) continue;
          const m = Math.min(1, local) * fxAmt;
          const nx = perlin(px * 0.008, py * 0.008, local * 0.7);
          const ny = perlin(px * 0.008 + 31.4, py * 0.008, local * 0.7);
          c.globalAlpha = baseA * a;
          const r = sz * (1 - local * 0.35);
          if (r <= 0.2) continue;
          c.fillStyle = local < 0.25 ? comp.palette.accent : ink;
          c.fillRect(px + 0.5 * p.wind * fxAmt * local * local + nx * p.turbulence * m, py + ny * p.turbulence * m - 40 * local * fxAmt, r, r);
        }
      });
      return L;
    }

    default:
      return drawKinetic(c, comp, t, W, H, s, v);
  }
}

function drawSubtitle(c: Ctx, comp: Comp, t: number, W: number, H: number, title: Layout) {
  const sub = comp.subtitle.trim();
  if (!sub) return;
  const v = layerValues(comp, 'subtitle', t);
  if (v.opacity <= 0.001) return;
  const size = Math.max(18, Math.min(44, title.size * 0.11));
  c.save();
  c.globalAlpha = clamp(v.opacity) * 0.78;
  c.font = `500 ${size}px ${MONO}`;
  c.fillStyle = comp.palette.ink;
  c.textBaseline = 'top';
  const chars = [...sub.toUpperCase()];
  const widths = chars.map((ch) => c.measureText(ch).width + v.tracking * size);
  const total = widths.reduce((a, b) => a + b, 0) - v.tracking * size;
  let x = W / 2 - total / 2;
  const y = Math.min(H - size * 3, title.y + title.size * 0.28 + v.y);
  chars.forEach((ch, i) => {
    c.fillText(ch, x, y);
    x += widths[i];
  });
  c.restore();
}

function drawBackground(c: Ctx, comp: Comp, t: number, W: number, H: number, cache: RenderCache) {
  const p = comp.params;
  if (comp.preset === 'aura') {
    const v = layerValues(comp, 'title', t);
    const nw = 64, nh = Math.round((64 * H) / W);
    const n = canvasFor(cache.noise, nw, nh);
    cache.noise = n;
    const nc = n.getContext('2d')!;
    const img = nc.createImageData(nw, nh);
    const hex = comp.palette.accent;
    const r = parseInt(hex.slice(1, 3), 16), g = parseInt(hex.slice(3, 5), 16), b = parseInt(hex.slice(5, 7), 16);
    for (let y = 0; y < nh; y++)
      for (let x = 0; x < nw; x++) {
        const val = (perlin(x * 0.07, y * 0.07, t * p.drift) + 1) / 2;
        const fall = 1 - Math.hypot(x / nw - 0.5, (y / nh - 0.5) * 1.3) * 1.4;
        const i = (y * nw + x) * 4;
        img.data[i] = r;
        img.data[i + 1] = g;
        img.data[i + 2] = b;
        img.data[i + 3] = clamp(val * val * Math.max(0, fall)) * 150 * (0.3 + 0.7 * v.fx);
      }
    nc.putImageData(img, 0, 0);
    c.save();
    c.imageSmoothingEnabled = true;
    c.imageSmoothingQuality = 'high';
    c.drawImage(n, 0, 0, W, H);
    c.restore();
  }
  if (comp.preset === 'speedlines') {
    const v = layerValues(comp, 'title', t);
    const rng = seeded(7);
    c.save();
    c.fillStyle = comp.palette.ink;
    for (let i = 0; i < p.lines; i++) {
      const y = rng() * H, len = 80 + rng() * 700, th = 1 + rng() * 3, ph = rng(), sp = 0.5 + rng(), al = 0.08 + rng() * 0.45;
      const span = W + len;
      const x = ((((ph * span + p.speed * sp * t) % span) + span) % span) - len;
      c.globalAlpha = al * v.fx;
      c.fillRect(x, y, len, th);
    }
    const dt = t - p.impact;
    if (dt >= 0 && dt < 0.6) {
      c.globalAlpha = 0.45 * Math.exp(-10 * dt);
      c.fillStyle = comp.palette.accent;
      c.fillRect(0, 0, W, H);
    }
    c.restore();
  }
}

function composite(ctx: Ctx, src: HTMLCanvasElement, cache: RenderCache, amount: number, blend: GlobalCompositeOperation, lightBg: boolean) {
  if (amount < 0.4 || lightBg) {
    ctx.globalCompositeOperation = blend;
    ctx.drawImage(src, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    return;
  }
  const tmp = canvasFor(cache.tmp, src.width, src.height);
  cache.tmp = tmp;
  const tc = tmp.getContext('2d')!;
  for (const [color, dx] of [['#ff0000', -amount], ['#00ff00', 0], ['#0000ff', amount]] as const) {
    tc.globalCompositeOperation = 'source-over';
    tc.clearRect(0, 0, tmp.width, tmp.height);
    tc.drawImage(src, 0, 0);
    tc.globalCompositeOperation = 'multiply';
    tc.fillStyle = color;
    tc.fillRect(0, 0, tmp.width, tmp.height);
    tc.globalCompositeOperation = 'destination-in';
    tc.drawImage(src, 0, 0);
    ctx.globalCompositeOperation = 'lighter';
    ctx.drawImage(tmp, dx, 0);
  }
  ctx.globalCompositeOperation = 'source-over';
}

function grainTile(cache: RenderCache) {
  if (cache.grain) return cache.grain;
  const g = canvasFor(undefined, 256, 256);
  const gc = g.getContext('2d')!;
  const img = gc.createImageData(256, 256);
  const rng = seeded(99);
  for (let i = 0; i < img.data.length; i += 4) {
    const v = rng() * 255;
    img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
    img.data[i + 3] = 255;
  }
  gc.putImageData(img, 0, 0);
  cache.grain = g;
  return g;
}

const isLight = (hex: string) => {
  const r = parseInt(hex.slice(1, 3), 16), g = parseInt(hex.slice(3, 5), 16), b = parseInt(hex.slice(5, 7), 16);
  return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 > 0.55;
};

export function renderFrame(ctx: Ctx, rawComp: Comp, t: number, cache: RenderCache) {
  const comp: Comp = {
    ...rawComp,
    params: { ...(DEFAULT_PARAMS[rawComp.preset] ?? {}), ...(rawComp.params ?? {}) },
    effects: {
      chromatic: Number(rawComp.effects?.chromatic ?? 0) || 0,
      grain: Number(rawComp.effects?.grain ?? 0) || 0,
      vignette: Number(rawComp.effects?.vignette ?? 0) || 0,
      letterbox: Number(rawComp.effects?.letterbox ?? 0) || 0,
    },
  };
  const { W, H } = compSize(comp.aspect);
  const pw = ctx.canvas.width, ph = ctx.canvas.height;
  const s = pw / W;
  const cam = layerValues(comp, 'camera', t);
  const titleLayer = comp.layers.find((l) => l.id === 'title')!;
  const subLayer = comp.layers.find((l) => l.id === 'subtitle')!;
  const camLayer = comp.layers.find((l) => l.id === 'camera')!;
  const safeBlend: GlobalCompositeOperation =
    (titleLayer.blend as string) === 'normal' ? 'source-over' : (titleLayer.blend || 'source-over');

  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = 1;
  ctx.globalCompositeOperation = 'source-over';
  ctx.fillStyle = comp.palette.bg;
  ctx.fillRect(0, 0, pw, ph);
  ctx.setTransform(s, 0, 0, s, 0, 0);
  drawBackground(ctx, comp, t, W, H, cache);

  const text = canvasFor(cache.text, pw, ph);
  cache.text = text;
  const tc = text.getContext('2d')!;
  tc.setTransform(1, 0, 0, 1, 0, 0);
  tc.clearRect(0, 0, pw, ph);
  tc.setTransform(s, 0, 0, s, 0, 0);
  if (camLayer.visible) {
    const hx = cam.shake ? cam.shake * perlin(t * 2.1, 0.5, 0) : 0;
    const hy = cam.shake ? cam.shake * perlin(0.5, t * 2.3, 3) : 0;
    tc.translate(W / 2 + hx, H / 2 + hy);
    tc.rotate(cam.rotation * deg);
    tc.scale(cam.zoom, cam.zoom * Math.cos(cam.tilt * deg));
    tc.transform(1, 0, Math.sin(cam.tilt * deg) * 0.15, 1, 0, 0);
    tc.translate(-W / 2, -H / 2);
  }
  let L: Layout | undefined;
  if (titleLayer.visible) L = drawTitle(tc, comp, t, W, H, s, cache);
  if (subLayer.visible) {
    const ref = L ?? layoutLine(tc, comp.title || ' ', 600, 1, 0, W, H);
    drawSubtitle(tc, comp, t, W, H, comp.preset === 'kinetic' ? { ...ref, y: H * 0.86, size: ref.size } : ref);
  }

  ctx.setTransform(1, 0, 0, 1, 0, 0);
  composite(ctx, text, cache, comp.effects.chromatic * s, safeBlend, isLight(comp.palette.bg));

  ctx.setTransform(s, 0, 0, s, 0, 0);
  if (comp.effects.vignette > 0) {
    const g = ctx.createRadialGradient(W / 2, H / 2, Math.min(W, H) * 0.25, W / 2, H / 2, Math.hypot(W, H) * 0.6);
    g.addColorStop(0, 'rgba(0,0,0,0)');
    g.addColorStop(1, `rgba(0,0,0,${comp.effects.vignette * 0.85})`);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
  }
  if (comp.effects.letterbox > 0) {
    const bar = H * comp.effects.letterbox * 0.14;
    ctx.fillStyle = '#000';
    ctx.fillRect(0, 0, W, bar);
    ctx.fillRect(0, H - bar, W, bar);
  }
  if (comp.effects.grain > 0) {
    const tile = grainTile(cache);
    const frame = Math.round(t * comp.fps);
    const rng = seeded(frame + 1);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.save();
    ctx.globalAlpha = comp.effects.grain * 0.22;
    ctx.globalCompositeOperation = 'overlay';
    const pat = ctx.createPattern(tile, 'repeat')!;
    ctx.translate(-rng() * 256, -rng() * 256);
    ctx.fillStyle = pat;
    ctx.fillRect(0, 0, pw + 256, ph + 256);
    ctx.restore();
  }
}
