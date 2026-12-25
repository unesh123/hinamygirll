import { clamp, perlin, seeded } from './math';
import type { Comp } from './model';
import { drawGlyphs, layoutLine, withLayerTransform, type Ctx, type Layout, type V } from './text';

const SCRAMBLE = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#%&@$*+=<>/';
const easeOutCubic = (x: number) => 1 - Math.pow(1 - clamp(x), 3);
const easeOutBack = (x: number, o: number) => {
  const c1 = 1.70158 * o, c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
};

export function drawKinetic(c: Ctx, comp: Comp, t: number, W: number, H: number, s: number, v: V): Layout {
  const p = comp.params;
  const { ink, accent } = comp.palette;
  const text = comp.title || ' ';
  const line = (scale = v.scale, dx = 0, dy = 0) => layoutLine(c, text, v.weight, scale, v.tracking, W, H, v.x + dx, v.y + dy);

  switch (comp.preset) {
    case 'glitch': {
      const L = line();
      const env = p.settle > 0 ? clamp(1 - t / p.settle) : 0;
      const burst = perlin(t * 1.7, 0.3, 0) > 0.42 ? 0.4 : 0;
      const amt = p.intensity * v.fx * Math.max(env, burst);
      withLayerTransform(c, L, v, () => {
        if (amt < 0.01) return drawGlyphs(c, L, ink);
        const frame = Math.floor(t * p.rate);
        const n = Math.max(2, Math.round(p.slices));
        const top = L.cy - L.size * 0.75, h = L.size * 1.5;
        for (let k = 0; k < n; k++) {
          const rng = seeded(frame * 131 + k * 17 + 1);
          const dx = (rng() - 0.5) * 2 * amt * W * 0.12 * (rng() > 0.55 ? 1 : 0.15);
          c.save();
          c.beginPath();
          c.rect(0, top + (k * h) / n, W, h / n + 1);
          c.clip();
          c.save();
          c.globalAlpha *= 0.85;
          c.translate(dx - amt * 22, 0);
          drawGlyphs(c, L, accent);
          c.restore();
          c.translate(dx, 0);
          drawGlyphs(c, L, ink);
          c.restore();
        }
      });
      return L;
    }

    case 'typewriter': {
      const L = line();
      const shown = Math.min(L.glyphs.length, Math.floor(t * p.cps));
      withLayerTransform(c, L, v, () => {
        drawGlyphs(c, L, ink, (i) => {
          if (i >= shown) return null;
          const r = seeded(i * 7 + 3);
          return { dx: (r() - 0.5) * p.jitter, dy: (r() - 0.5) * p.jitter, r: (r() - 0.5) * p.jitter * 0.3 };
        });
        const blinkOn = shown < L.glyphs.length || p.blink <= 0 || Math.floor(t * p.blink * 2) % 2 === 0;
        if (blinkOn) {
          const g = L.glyphs[shown] ?? L.glyphs[L.glyphs.length - 1];
          const x = shown < L.glyphs.length ? g.x : g.x + g.w + L.size * 0.06;
          c.fillStyle = accent;
          c.fillRect(x, L.y - L.size * 0.74, Math.max(3, L.size * 0.07), L.size * 0.86);
        }
      });
      return L;
    }

    case 'scramble': {
      const L = line();
      const n = L.glyphs.length;
      const frame = Math.floor(t * p.rate);
      withLayerTransform(c, L, v, () =>
        drawGlyphs(c, L, ink, (i, g) => {
          if (g.ch === ' ') return null;
          const lock = i * p.stagger + (p.resolve * (i + 1)) / n;
          if (t >= lock) return { a: clamp((t - lock) * 8 + 0.6) };
          if (t < i * p.stagger * 0.5) return null;
          const r = seeded(frame * 31 + i * 7 + 1);
          return { ch: SCRAMBLE[Math.floor(r() * SCRAMBLE.length)], color: accent, a: 0.55 + r() * 0.4 };
        }),
      );
      return L;
    }

    case 'wave': {
      const L = line();
      withLayerTransform(c, L, v, () =>
        drawGlyphs(c, L, ink, (i) => {
          const ph = 2 * Math.PI * (p.freq * t - i * p.phase * 0.25);
          return { dy: -p.amp * v.fx * Math.sin(ph), r: p.tilt * v.fx * Math.cos(ph), a: clamp((t - i * 0.04) / 0.4) };
        }),
      );
      return L;
    }

    case 'slam': {
      const dt = t - p.impact;
      const k = clamp(t / Math.max(0.05, p.impact));
      const sc = dt < 0 ? p.from + (1 - p.from) * k * k * k : 1 + 0.08 * Math.exp(-9 * dt) * Math.cos(2 * Math.PI * 6 * dt);
      const sh = dt >= 0 ? p.shake * Math.exp(-7 * dt) : 0;
      const L = line(v.scale * sc, sh * Math.sin(2 * Math.PI * 16 * dt), sh * 0.6 * Math.cos(2 * Math.PI * 13 * dt));
      withLayerTransform(c, L, v, () => {
        if (dt >= 0 && dt < 1.2 && p.ring > 0) {
          const q = dt / 1.2;
          c.save();
          c.globalAlpha *= (1 - q) * p.ring * v.fx;
          c.strokeStyle = accent;
          c.lineWidth = 2 + 14 * (1 - q);
          c.beginPath();
          c.ellipse(L.cx, L.cy, L.total * 0.3 + q * W * 0.9, (L.total * 0.3 + q * W * 0.9) * 0.55, 0, 0, Math.PI * 2);
          c.stroke();
          c.restore();
        }
        drawGlyphs(c, L, ink, () => ({ a: dt < 0 ? clamp(k * 3) : 1, blur: dt < 0 ? (1 - k) * 10 * s : 0 }));
      });
      return L;
    }

    case 'mask': {
      const L = line();
      withLayerTransform(c, L, v, () => {
        c.save();
        c.beginPath();
        c.rect(0, L.y - L.size * 0.98, W, L.size * 1.22);
        c.clip();
        drawGlyphs(c, L, ink, (i) => {
          const x = clamp((t - i * p.stagger) / Math.max(0.05, p.rise));
          if (x <= 0) return null;
          return { dy: (1 - easeOutBack(x, p.overshoot)) * L.size * 1.05 * v.fx };
        });
        c.restore();
        const w = easeOutCubic((t - 0.15 - L.glyphs.length * p.stagger * 0.5) / 0.9) * L.total;
        if (w > 1) {
          c.fillStyle = accent;
          c.fillRect(L.cx - L.total / 2, L.y + L.size * 0.14, w, Math.max(2, L.size * 0.035));
        }
      });
      return L;
    }

    case 'orbit': {
      const L = line();
      const e = easeOutCubic(t / Math.max(0.1, p.collapse));
      const R = p.radius * v.fx;
      const n = Math.max(1, L.glyphs.length);
      withLayerTransform(c, L, v, () =>
        drawGlyphs(c, L, ink, (i, g) => {
          const th = (i / n) * Math.PI * 2 + p.spin * Math.PI * 2 * (1 - e) + t * 0.6 * (1 - e);
          const px = L.cx + Math.cos(th) * R, py = L.cy + Math.sin(th) * R * 0.28;
          const depth = (Math.sin(th) + 1) / 2;
          return {
            dx: (px - (g.x + g.w / 2)) * (1 - e),
            dy: (py - L.cy) * (1 - e),
            s: 1 + 0.35 * Math.sin(th) * (1 - e),
            a: (0.3 + 0.7 * depth) * (1 - e) + e,
            color: e < 0.98 && depth > 0.8 ? accent : undefined,
          };
        }),
      );
      return L;
    }

    case 'neon': {
      const L = line();
      const level = (i: number) => {
        const onAt = p.on * seeded(i + 3)();
        const lt = t - onAt;
        if (lt < 0) return 0.06;
        if (lt < 0.5) return seeded(Math.floor(t * 24) + i * 97)() > 0.45 ? 1 : 0.12;
        return perlin(t * 3, i * 1.3, 0) > 1 - p.flicker * 0.9 ? 0.25 : 1;
      };
      withLayerTransform(c, L, v, () => {
        c.save();
        c.shadowColor = accent;
        c.shadowBlur = p.glow * v.fx * s;
        drawGlyphs(c, L, accent, (i) => ({ a: level(i) }));
        c.restore();
        c.save();
        c.lineWidth = Math.max(1, L.size * 0.012);
        drawGlyphs(c, L, ink, (i) => ({ a: level(i) * 0.9 }), 'stroke');
        c.restore();
      });
      return L;
    }

    case 'echo': {
      const L = line();
      const n = Math.max(1, Math.round(p.copies));
      withLayerTransform(c, L, v, () => {
        c.save();
        c.lineWidth = Math.max(1, L.size * 0.01);
        for (let k = n; k >= 1; k--) {
          const ph = (t * 0.5 + k / n) % 1;
          const EL = line(v.scale * (1 + (ph * p.spread * v.fx) / 300));
          c.globalAlpha = clamp(v.opacity) * (1 - ph) * p.decay;
          drawGlyphs(c, EL, k % 2 ? accent : ink, undefined, 'stroke');
        }
        c.restore();
        drawGlyphs(c, L, ink, (i) => ({ a: clamp((t - i * 0.03) / 0.5) }));
      });
      return L;
    }

    case 'stroke': {
      const L = line();
      const dash = L.size * 6;
      withLayerTransform(c, L, v, () => {
        c.save();
        c.lineWidth = p.width;
        c.lineJoin = 'round';
        c.setLineDash([dash, dash]);
        drawGlyphs(
          c,
          L,
          accent,
          (i) => {
            const k = easeOutCubic((t - i * 0.08) / Math.max(0.1, p.draw));
            if (k <= 0) return null;
            c.lineDashOffset = dash * (1 - k);
            return {};
          },
          'stroke',
        );
        c.restore();
        drawGlyphs(c, L, ink, (i) => ({ a: clamp((t - p.draw - p.fill - i * 0.03) / 0.5) * v.fx }));
      });
      return L;
    }

    default:
      return line();
  }
}
