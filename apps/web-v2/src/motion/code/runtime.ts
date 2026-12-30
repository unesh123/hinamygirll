/* eslint-disable @typescript-eslint/no-explicit-any */
// Runs inside the sandboxed player frame. Must stay self-contained: it is injected via Function#toString.
export function hinaRuntime() {
  const canvas = document.getElementById('c') as HTMLCanvasElement;
  const ctx = canvas.getContext('2d') as CanvasRenderingContext2D;
  const buf = document.createElement('canvas');
  const bctx = buf.getContext('2d') as CanvasRenderingContext2D;
  const post = (m: any, transfer?: Transferable[]) => window.parent.postMessage({ __hm: 1, ...m }, '*', transfer ?? []);

  let W = 1080, H = 1920, S = 1;
  let scene: { setup: any; render: any } | null = null;
  let state: any = null;
  let kit: any = null;
  let t = 0;
  let playing = false;
  let capture = false;
  let failed = '';
  let okSent = false;
  let videos: HTMLVideoElement[] = [];
  let wants: number[] = [];
  let images: { name: string; kind: string; el: HTMLImageElement; w: number; h: number }[] = [];
  let imagesReady: Promise<unknown> = Promise.resolve();
  let fontsReady: Promise<unknown> = Promise.resolve();
  let brand: any = null;
  let fontKey = '';
  let previewRes = 1280;
  let busy = false;

  // ---------- math ----------
  const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const lerp = (a: number, b: number, p: number) => a + (b - a) * p;
  const map = (v: number, a: number, b: number, c: number, d: number) => c + ((v - a) / (b - a || 1e-9)) * (d - c);
  const bezier = (x1: number, y1: number, x2: number, y2: number) => (p: number) => {
    p = clamp(p);
    let lo = 0, hi = 1, u = p;
    for (let i = 0; i < 24; i++) {
      u = (lo + hi) / 2;
      const x = 3 * (1 - u) * (1 - u) * u * x1 + 3 * (1 - u) * u * u * x2 + u * u * u;
      if (x < p) lo = u;
      else hi = u;
    }
    return 3 * (1 - u) * (1 - u) * u * y1 + 3 * (1 - u) * u * u * y2 + u * u * u;
  };
  const ease: Record<string, (p: number) => number> = {
    linear: (p) => clamp(p),
    inQuad: (p) => clamp(p) ** 2,
    outQuad: (p) => 1 - (1 - clamp(p)) ** 2,
    inOutQuad: (p) => ((p = clamp(p)) < 0.5 ? 2 * p * p : 1 - (-2 * p + 2) ** 2 / 2),
    inCubic: (p) => clamp(p) ** 3,
    outCubic: (p) => 1 - (1 - clamp(p)) ** 3,
    inOutCubic: (p) => ((p = clamp(p)) < 0.5 ? 4 * p * p * p : 1 - (-2 * p + 2) ** 3 / 2),
    inExpo: (p) => ((p = clamp(p)) === 0 ? 0 : 2 ** (10 * p - 10)),
    outExpo: (p) => ((p = clamp(p)) === 1 ? 1 : 1 - 2 ** (-10 * p)),
    inOutExpo: (p) => ((p = clamp(p)) === 0 || p === 1 ? p : p < 0.5 ? 2 ** (20 * p - 10) / 2 : (2 - 2 ** (-20 * p + 10)) / 2),
    outBack: (p) => 1 + 2.70158 * (clamp(p) - 1) ** 3 + 1.70158 * (clamp(p) - 1) ** 2,
    outElastic: (p) => ((p = clamp(p)) === 0 || p === 1 ? p : 2 ** (-10 * p) * Math.sin((p * 10 - 0.75) * ((2 * Math.PI) / 3)) + 1),
    snap: bezier(0.16, 1, 0.3, 1),
  };
  const spring = (tt: number, o: any = {}) => {
    const k = o.stiffness ?? 170, d = o.damping ?? 12, m = o.mass ?? 1;
    if (tt <= 0) return 0;
    const w0 = Math.sqrt(k / m), z = d / (2 * Math.sqrt(k * m));
    if (z < 1) {
      const wd = w0 * Math.sqrt(1 - z * z);
      return 1 - Math.exp(-z * w0 * tt) * (Math.cos(wd * tt) + ((z * w0) / wd) * Math.sin(wd * tt));
    }
    return 1 - Math.exp(-w0 * tt) * (1 + w0 * tt);
  };
  const rand = (seed: number) => {
    let s = (seed * 2654435761) >>> 0 || 1;
    return () => {
      s ^= s << 13;
      s ^= s >>> 17;
      s ^= s << 5;
      return (s >>> 0) / 4294967296;
    };
  };
  const perm = (() => {
    const r = rand(1337);
    const p = Array.from({ length: 256 }, (_, i) => i);
    for (let i = 255; i > 0; i--) {
      const j = Math.floor(r() * (i + 1));
      [p[i], p[j]] = [p[j], p[i]];
    }
    return [...p, ...p];
  })();
  const fade = (x: number) => x * x * x * (x * (x * 6 - 15) + 10);
  const grad = (h: number, x: number, y: number, z: number) => {
    const u = h < 8 ? x : y, v = h < 4 ? y : h === 12 || h === 14 ? x : z;
    return ((h & 1) === 0 ? u : -u) + ((h & 2) === 0 ? v : -v);
  };
  const noise = (x: number, y = 0, z = 0) => {
    const X = Math.floor(x) & 255, Y = Math.floor(y) & 255, Z = Math.floor(z) & 255;
    x -= Math.floor(x);
    y -= Math.floor(y);
    z -= Math.floor(z);
    const u = fade(x), v = fade(y), w = fade(z);
    const A = perm[X] + Y, AA = perm[A] + Z, AB = perm[A + 1] + Z, B = perm[X + 1] + Y, BA = perm[B] + Z, BB = perm[B + 1] + Z;
    return lerp(
      lerp(lerp(grad(perm[AA] & 15, x, y, z), grad(perm[BA] & 15, x - 1, y, z), u), lerp(grad(perm[AB] & 15, x, y - 1, z), grad(perm[BB] & 15, x - 1, y - 1, z), u), v),
      lerp(lerp(grad(perm[AA + 1] & 15, x, y, z - 1), grad(perm[BA + 1] & 15, x - 1, y, z - 1), u), lerp(grad(perm[AB + 1] & 15, x, y - 1, z - 1), grad(perm[BB + 1] & 15, x - 1, y - 1, z - 1), u), v),
      w,
    );
  };
  const progress = (tt: number, start: number, dur: number, e: any = 'outExpo') => {
    const f = typeof e === 'function' ? e : ease[e] ?? ease.outExpo;
    return f(clamp((tt - start) / (dur || 1e-6)));
  };

  // ---------- beats ----------
  let beats: number[] = [];
  let energyEnv: number[] = [];
  let audioDur = 0;
  let bpm = 120;
  const beatList = () => {
    if (beats.length) return beats;
    const out: number[] = [];
    for (let x = 0; x <= (kit?.duration ?? 30) + 1; x += 60 / bpm) out.push(x);
    return out;
  };
  const beat = (tt: number) => {
    const list = beatList();
    let lo = 0, hi = list.length - 1, i = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (list[mid] <= tt) {
        i = mid;
        lo = mid + 1;
      } else hi = mid - 1;
    }
    const t0 = i >= 0 ? list[i] : 0;
    const next = list[i + 1] ?? t0 + 60 / bpm;
    return { index: i, time: t0, next, since: tt - t0, phase: clamp((tt - t0) / (next - t0 || 1)) };
  };
  const pulse = (tt: number, decay = 0.22, every = 1) => {
    const b = beat(tt);
    if (b.index < 0 || b.index % every !== 0) return 0;
    return Math.exp(-b.since / Math.max(0.01, decay));
  };
  const energy = (tt: number) => {
    if (!energyEnv.length || !audioDur) return 0.5 + 0.5 * pulse(tt, 0.3);
    const f = clamp(tt / audioDur) * (energyEnv.length - 1);
    const i = Math.floor(f);
    return lerp(energyEnv[i], energyEnv[Math.min(energyEnv.length - 1, i + 1)], f - i);
  };
  const cut = (tt: number, n: number, every = 1, offset = 0) => {
    const b = beat(tt);
    const list = beatList();
    const slot = Math.max(0, Math.floor(Math.max(0, b.index) / every));
    const start = b.index < 0 ? 0 : list[slot * every] ?? b.time;
    const end = list[(slot + 1) * every] ?? start + (60 / bpm) * every;
    return { index: n > 0 ? (slot + offset) % n : 0, slot, start, end, local: tt - start, progress: clamp((tt - start) / (end - start || 1)) };
  };

  // ---------- drawing helpers ----------
  const FONT = '"Space Grotesk", Inter, sans-serif';
  // Google Fonts rejects the whole stylesheet when a weight list is asked of a one-weight family.
  const SINGLE_WEIGHT = /^(Anton|Bebas Neue|Archivo Black|Black Ops One|Bungee)$/;
  const seg = typeof Intl !== 'undefined' && (Intl as any).Segmenter ? new (Intl as any).Segmenter(undefined, { granularity: 'grapheme' }) : null;
  const segChars = (str: string): string[] => (seg ? Array.from(seg.segment(String(str)), (x: any) => x.segment) : [...String(str)]);
  const fam = (f?: string) => (f ? `"${f}", ${FONT}` : FONT);
  const font = (size: number, weight = 700, family?: string) => {
    ctx.font = `${weight} ${size}px ${fam(family)}`;
  };
  const measure = (str: string, size: number, weight = 700, family?: string, tracking = 0) => {
    font(size, weight, family);
    const gs = segChars(str);
    return ctx.measureText(str).width + tracking * size * Math.max(0, gs.length - 1);
  };
  const fit = (str: string, maxW: number, weight = 700, family?: string, tracking = 0, maxSize = 400) => {
    const w = measure(str, 100, weight, family, tracking);
    return Math.min(maxSize, (maxW / Math.max(1, w)) * 100);
  };
  const glyphs = (str: string, x: number, size: number, weight: number, family: string | undefined, tracking: number, align: string) => {
    font(size, weight, family);
    const chars = segChars(str);
    const ws = chars.map((c) => ctx.measureText(c).width);
    const total = ws.reduce((a, b) => a + b, 0) + tracking * size * Math.max(0, chars.length - 1);
    let cx = align === 'left' ? x : align === 'right' ? x - total : x - total / 2;
    return chars.map((ch, i) => {
      const g = { ch, x: cx, w: ws[i], i, n: chars.length, total };
      cx += ws[i] + tracking * size;
      return g;
    });
  };
  const applyStyle = (o: any) => {
    if (o.alpha != null) ctx.globalAlpha *= clamp(o.alpha);
    if (o.blur > 0.3) ctx.filter = `blur(${o.blur}px)`;
    if (o.glow) {
      ctx.shadowColor = o.glowColor ?? o.color ?? kit.palette.accent;
      ctx.shadowBlur = o.glow;
    }
    if (o.blend) ctx.globalCompositeOperation = o.blend;
  };
  const text = (str: string, x: number, y: number, o: any = {}) => {
    const size = o.size ?? 120;
    ctx.save();
    applyStyle(o);
    const gs = glyphs(String(str), x, size, o.weight ?? 700, o.family, o.tracking ?? 0, o.align ?? 'center');
    ctx.textBaseline = 'middle';
    ctx.fillStyle = o.color ?? kit.palette.ink;
    ctx.strokeStyle = o.color ?? kit.palette.ink;
    ctx.lineWidth = o.strokeWidth ?? 3;
    for (const g of gs) {
      if (o.stroke) ctx.strokeText(g.ch, g.x, y);
      else ctx.fillText(g.ch, g.x, y);
    }
    ctx.restore();
    return { width: gs[0]?.total ?? 0, size };
  };
  const letters = (str: string, o: any, per: (i: number, n: number, ch: string) => any) => {
    const size = o.size ?? 140;
    const gs = glyphs(String(str), o.x ?? W / 2, size, o.weight ?? 700, o.family, o.tracking ?? 0, o.align ?? 'center');
    const y = o.y ?? H / 2;
    ctx.textBaseline = 'middle';
    for (const g of gs) {
      const f = per ? per(g.i, g.n, g.ch) || {} : {};
      if (f.hide) continue;
      ctx.save();
      applyStyle({ ...o, ...f });
      ctx.fillStyle = f.color ?? o.color ?? kit.palette.ink;
      ctx.strokeStyle = ctx.fillStyle;
      ctx.lineWidth = o.strokeWidth ?? 3;
      ctx.translate(g.x + g.w / 2 + (f.dx ?? 0), y + (f.dy ?? 0));
      if (f.rotate) ctx.rotate((f.rotate * Math.PI) / 180);
      const s = f.scale ?? 1;
      if (s !== 1 || f.sx || f.sy) ctx.scale(s * (f.sx ?? 1), s * (f.sy ?? 1));
      const ch = f.ch ?? g.ch;
      if (o.stroke || f.stroke) ctx.strokeText(ch, -ctx.measureText(ch).width / 2, 0);
      else ctx.fillText(ch, -ctx.measureText(ch).width / 2, 0);
      ctx.restore();
    }
    return { width: gs[0]?.total ?? 0, size };
  };
  const words = (str: string, tt: number, o: any = {}) => {
    const list = String(str).split(/\s+/).filter(Boolean);
    const start = o.start ?? 0, stagger = o.stagger ?? 0.08, dur = o.dur ?? 0.5, style = o.style ?? 'rise';
    const tracking = o.tracking ?? 0;
    const safeMaxW = W * (H > W ? 0.8 : 0.88);
    let size = o.size ?? fit(str, safeMaxW, o.weight ?? 700, o.family, tracking);
    const gapFor = (sz: number) => Math.max(sz * 0.36, sz * (0.28 + tracking * 1.4));
    let gap = gapFor(size);
    font(size, o.weight ?? 700, o.family);
    let ws = list.map((w) => measure(w, size, o.weight ?? 700, o.family, tracking));
    let total = ws.reduce((a, b) => a + b, 0) + gap * Math.max(0, list.length - 1);
    if (total > safeMaxW && total > 0) {
      size = size * (safeMaxW / total);
      gap = gapFor(size);
      font(size, o.weight ?? 700, o.family);
      ws = list.map((w) => measure(w, size, o.weight ?? 700, o.family, tracking));
      total = ws.reduce((a, b) => a + b, 0) + gap * Math.max(0, list.length - 1);
    }
    let x = (o.x ?? W / 2) - total / 2;
    const y = o.y ?? H / 2;
    list.forEach((w, i) => {
      const p = progress(tt, start + i * stagger, dur, o.ease ?? 'outExpo');
      const sp = spring(tt - start - i * stagger, { stiffness: 220, damping: 14 });
      const accent = (o.accentWords ?? []).includes(w.replace(/[^\w]/g, '').toUpperCase()) || (o.accentWords ?? []).includes(w);
      const f: any = { alpha: p, color: accent ? kit.palette.accent : o.color };
      if (style === 'rise') f.dy = (1 - p) * size * 0.6;
      if (style === 'blur') f.blur = (1 - p) * 24;
      if (style === 'pop') f.scale = sp;
      if (style === 'slam') {
        f.scale = 1 + (1 - p) * 2.5;
        f.alpha = p > 0 ? 1 : 0;
      }
      ctx.save();
      applyStyle({ ...o, ...f });
      ctx.translate(x + ws[i] / 2, y + (f.dy ?? 0));
      if (f.scale != null) ctx.scale(f.scale, f.scale);
      text(w, 0, 0, { ...o, size, color: f.color, alpha: 1, blur: 0, glow: o.glow, align: 'center' });
      ctx.restore();
      x += ws[i] + gap;
    });
    return { width: total, size };
  };
  const bg = (fill?: any) => {
    ctx.save();
    ctx.fillStyle = fill ?? kit.palette.bg;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  };
  const gradient = (colors: string[], angle = 90, x = 0, y = 0, w = W, h = H) => {
    const a = (angle * Math.PI) / 180;
    const cx = x + w / 2, cy = y + h / 2, r = Math.hypot(w, h) / 2;
    const g = ctx.createLinearGradient(cx - Math.cos(a) * r, cy - Math.sin(a) * r, cx + Math.cos(a) * r, cy + Math.sin(a) * r);
    colors.forEach((c, i) => g.addColorStop(i / Math.max(1, colors.length - 1), c));
    return g;
  };
  const camera = (o: any, draw: () => void) => {
    ctx.save();
    ctx.translate(W / 2 + (o.x ?? 0), H / 2 + (o.y ?? 0));
    if (o.rotate) ctx.rotate((o.rotate * Math.PI) / 180);
    const z = o.zoom ?? 1;
    ctx.scale(z, z);
    ctx.translate(-W / 2, -H / 2);
    draw();
    ctx.restore();
  };
  const shake = (tt: number, amp = 20, freq = 8) => ({ x: noise(tt * freq, 0.3) * amp, y: noise(0.7, tt * freq) * amp });

  // ---------- effects ----------
  const katana = (str: string, tt: number, o: any = {}) => {
    const start = o.start ?? 0.2, dur = o.dur ?? 0.9;
    const p = progress(tt, start, dur, 'outExpo');
    const a = ((o.angle ?? -18) * Math.PI) / 180;
    const dir = [Math.cos(a), Math.sin(a)], n = [-dir[1], dir[0]];
    const isPortrait = H > W;
    const safeFrac = isPortrait ? 0.72 : 0.82;
    const baseFit = o.size ?? fit(str, W * safeFrac, o.weight ?? 800, o.family, o.tracking ?? -0.02);
    const maxGap = Math.min(o.gap ?? baseFit * 0.45, W * (isPortrait ? 0.12 : 0.18));
    const gapReserve = Math.abs(dir[0]) * maxGap + Math.abs(n[0]) * maxGap * 0.05;
    const size = o.size ?? fit(str, Math.max(W * 0.3, W * safeFrac - gapReserve), o.weight ?? 800, o.family, o.tracking ?? -0.02);
    const x = o.x ?? W / 2, y = o.y ?? H / 2;
    const gap = Math.min(o.gap ?? size * 0.45, maxGap) * p;
    const R = Math.hypot(W, H) * 2;
    const appear = progress(tt, start - 0.35, 0.3, 'outCubic');
    for (const side of [1, -1]) {
      ctx.save();
      ctx.globalAlpha *= appear;
      ctx.beginPath();
      ctx.moveTo(x - dir[0] * R, y - dir[1] * R);
      ctx.lineTo(x + dir[0] * R, y + dir[1] * R);
      ctx.lineTo(x + dir[0] * R + n[0] * R * side, y + dir[1] * R + n[1] * R * side);
      ctx.lineTo(x - dir[0] * R + n[0] * R * side, y - dir[1] * R + n[1] * R * side);
      ctx.closePath();
      ctx.clip();
      ctx.translate(dir[0] * gap * 0.5 * side + n[0] * gap * 0.05 * side, dir[1] * gap * 0.5 * side + n[1] * gap * 0.05 * side);
      text(str, x, y, { ...o, size, weight: o.weight ?? 800, tracking: o.tracking ?? -0.02 });
      ctx.restore();
    }
    const blade = Math.sin(clamp((tt - start + 0.12) / 0.3) * Math.PI);
    if (blade > 0.01) {
      ctx.save();
      ctx.globalAlpha *= blade;
      ctx.strokeStyle = o.bladeColor ?? '#ffffff';
      ctx.shadowColor = o.glowColor ?? kit.palette.accent;
      ctx.shadowBlur = 40;
      ctx.lineWidth = 6 * blade;
      ctx.beginPath();
      ctx.moveTo(x - dir[0] * W, y - dir[1] * W);
      ctx.lineTo(x + dir[0] * W, y + dir[1] * W);
      ctx.stroke();
      ctx.restore();
      flash(blade * (o.flash ?? 0.35), o.glowColor ?? kit.palette.accent);
    }
    return { progress: p, size };
  };
  const speedLines = (tt: number, o: any = {}) => {
    const count = o.count ?? 90, cx = o.x ?? W / 2, cy = o.y ?? H / 2, I = clamp(o.intensity ?? 1, 0, 2);
    const r = rand(o.seed ?? 7);
    const inner = o.inner ?? Math.min(W, H) * 0.22, outer = Math.hypot(W, H);
    ctx.save();
    ctx.strokeStyle = o.color ?? kit.palette.ink;
    ctx.lineCap = 'round';
    for (let i = 0; i < count; i++) {
      const ang = r() * Math.PI * 2, sp = 0.5 + r(), len = (0.15 + r() * 0.35) * outer * I, w = (1 + r() * 4) * I;
      const phase = (tt * (o.speed ?? 1.6) * sp + r()) % 1;
      const d0 = inner + phase * outer;
      ctx.globalAlpha = (o.alpha ?? 0.5) * (1 - phase) * I;
      ctx.lineWidth = w;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(ang) * d0, cy + Math.sin(ang) * d0);
      ctx.lineTo(cx + Math.cos(ang) * (d0 + len), cy + Math.sin(ang) * (d0 + len));
      ctx.stroke();
    }
    ctx.restore();
  };
  const aura = (str: string, tt: number, o: any = {}) => {
    const size = o.size ?? fit(str, W * 0.8, o.weight ?? 700, o.family, o.tracking ?? 0.02);
    const glow = (o.glow ?? 60) * (0.75 + 0.25 * Math.sin(tt * 2.4)) * (1 + (o.beat ?? 0) * pulse(tt, 0.3));
    for (let k = 3; k >= 1; k--) {
      text(str, (o.x ?? W / 2) + noise(tt * 0.6, k) * 8, (o.y ?? H / 2) + noise(k, tt * 0.6) * 8, { ...o, size, glow: glow * k, glowColor: o.glowColor ?? kit.palette.accent, alpha: (o.alpha ?? 1) * (0.25 * k), color: o.glowColor ?? kit.palette.accent, blend: 'lighter' });
    }
    text(str, o.x ?? W / 2, o.y ?? H / 2, { ...o, size, glow: glow * 0.4, glowColor: o.glowColor ?? kit.palette.accent });
  };
  const particles = (tt: number, o: any = {}) => {
    const r = rand(o.seed ?? 3), count = o.count ?? 160;
    const ox = o.x ?? W / 2, oy = o.y ?? H / 2, spread = o.spread ?? Math.max(W, H) * 0.6, speed = o.speed ?? 60, size = o.size ?? 4;
    ctx.save();
    ctx.fillStyle = o.color ?? kit.palette.accent;
    if (o.glow) {
      ctx.shadowColor = ctx.fillStyle as string;
      ctx.shadowBlur = o.glow;
    }
    for (let i = 0; i < count; i++) {
      const bx = ox + (r() - 0.5) * spread * 2, by = oy + (r() - 0.5) * spread * 2, ph = r() * 10, s = size * (0.3 + r());
      const x = bx + noise(i * 0.13, tt * 0.25 + ph) * speed * 3 + (o.windX ?? 0) * tt;
      const y = by + noise(ph, i * 0.17 + tt * 0.25) * speed * 3 + (o.windY ?? -speed * 0.3) * tt;
      const yy = ((y % (H + 40)) + H + 40) % (H + 40) - 20;
      ctx.globalAlpha = (o.alpha ?? 0.8) * (0.4 + 0.6 * Math.abs(Math.sin(tt * 1.3 + ph)));
      ctx.beginPath();
      ctx.arc(((x % (W + 40)) + W + 40) % (W + 40) - 20, yy, s, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  };
  const flash = (amount: number, color = '#ffffff') => {
    if (amount <= 0.002) return;
    ctx.save();
    ctx.globalAlpha = clamp(amount);
    ctx.globalCompositeOperation = 'lighter';
    ctx.fillStyle = color;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  };
  const snapshot = () => {
    if (buf.width !== canvas.width || buf.height !== canvas.height) {
      buf.width = canvas.width;
      buf.height = canvas.height;
    }
    bctx.setTransform(1, 0, 0, 1, 0, 0);
    bctx.globalCompositeOperation = 'copy';
    bctx.drawImage(canvas, 0, 0);
    bctx.globalCompositeOperation = 'source-over';
  };
  const raw = (fn: () => void) => {
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    fn();
    ctx.restore();
  };
  const glitch = (amount: number, tt: number, o: any = {}) => {
    if (amount <= 0.01) return;
    snapshot();
    const r = rand(Math.floor(tt * (o.rate ?? 14)) + 1);
    raw(() => {
      const slices = o.slices ?? 12;
      for (let i = 0; i < slices; i++) {
        if (r() > amount) continue;
        const y = r() * canvas.height, h = (0.01 + r() * 0.08) * canvas.height, dx = (r() - 0.5) * canvas.width * 0.12 * amount;
        ctx.drawImage(buf, 0, y, canvas.width, h, dx, y, canvas.width, h);
      }
    });
    if (amount > 0.3) chromatic(amount * 14);
  };
  const chromatic = (amount: number) => {
    if (amount <= 0.2) return;
    snapshot();
    const d = amount * S;
    raw(() => {
      ctx.globalCompositeOperation = 'lighter';
      ctx.globalAlpha = 0.5;
      ctx.filter = 'url(#r)';
      ctx.drawImage(buf, -d, 0);
      ctx.filter = 'url(#b)';
      ctx.drawImage(buf, d, 0);
    });
  };
  const grade = (o: any = {}) => {
    const f = `contrast(${o.contrast ?? 1.08}) saturate(${o.saturate ?? 1.05}) brightness(${o.brightness ?? 1})${o.hue ? ` hue-rotate(${o.hue}deg)` : ''}${o.sepia ? ` sepia(${o.sepia})` : ''}`;
    snapshot();
    raw(() => {
      ctx.globalCompositeOperation = 'copy';
      ctx.filter = f;
      ctx.drawImage(buf, 0, 0);
    });
    if (o.tint && o.tintAmount) {
      ctx.save();
      ctx.globalCompositeOperation = 'soft-light';
      ctx.globalAlpha = clamp(o.tintAmount);
      ctx.fillStyle = o.tint;
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
    }
  };
  let grainTile: HTMLCanvasElement | null = null;
  const grain = (amount = 0.25, tt = t) => {
    if (amount <= 0) return;
    if (!grainTile) {
      grainTile = document.createElement('canvas');
      grainTile.width = grainTile.height = 256;
      const g = grainTile.getContext('2d') as CanvasRenderingContext2D;
      const img = g.createImageData(256, 256);
      const r = rand(99);
      for (let i = 0; i < img.data.length; i += 4) {
        img.data[i] = img.data[i + 1] = img.data[i + 2] = r() * 255;
        img.data[i + 3] = 255;
      }
      g.putImageData(img, 0, 0);
    }
    const r = rand(Math.floor(tt * (kit?.fps ?? 30)) + 1);
    raw(() => {
      ctx.globalAlpha = clamp(amount) * 0.22;
      ctx.globalCompositeOperation = 'overlay';
      ctx.translate(-r() * 256, -r() * 256);
      ctx.fillStyle = ctx.createPattern(grainTile as HTMLCanvasElement, 'repeat') as CanvasPattern;
      ctx.fillRect(0, 0, canvas.width + 256, canvas.height + 256);
    });
  };
  const vignette = (amount = 0.5) => {
    if (amount <= 0) return;
    const g = ctx.createRadialGradient(W / 2, H / 2, Math.min(W, H) * 0.25, W / 2, H / 2, Math.hypot(W, H) * 0.6);
    g.addColorStop(0, 'rgba(0,0,0,0)');
    g.addColorStop(1, `rgba(0,0,0,${clamp(amount) * 0.85})`);
    ctx.save();
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  };
  const letterbox = (amount = 1, color = '#000') => {
    const bar = H * clamp(amount) * 0.12;
    ctx.save();
    ctx.fillStyle = color;
    ctx.fillRect(0, 0, W, bar);
    ctx.fillRect(0, H - bar, W, bar);
    ctx.restore();
  };
  const wipe = (p: number, o: any = {}) => {
    p = clamp(p);
    if (p <= 0) return;
    const a = ((o.angle ?? 0) * Math.PI) / 180, R = Math.hypot(W, H);
    ctx.save();
    ctx.translate(W / 2, H / 2);
    ctx.rotate(a);
    ctx.fillStyle = o.color ?? kit.palette.accent;
    ctx.fillRect(-R / 2 - R + p * 2 * R * (o.out ? 1 : 0.5), -R / 2, R, R);
    ctx.restore();
  };
  const lightLeak = (tt: number, amount = 0.4, color?: string) => {
    if (amount <= 0) return;
    const x = W * (0.5 + 0.5 * noise(tt * 0.2, 1)), y = H * (0.5 + 0.5 * noise(2, tt * 0.2));
    const g = ctx.createRadialGradient(x, y, 0, x, y, Math.max(W, H) * 0.7);
    g.addColorStop(0, color ?? '#ff8a3d');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.save();
    ctx.globalCompositeOperation = 'screen';
    ctx.globalAlpha = clamp(amount);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  };

  // ---------- multi-line safe text, 2.5D layered worlds, characters & motion UI ----------
  const parseHex = (hex: string): [number, number, number] => {
    const h = String(hex || '#8899ff').trim().replace(/^#/, '');
    if (h.length === 3) return [parseInt(h[0] + h[0], 16) || 128, parseInt(h[1] + h[1], 16) || 128, parseInt(h[2] + h[2], 16) || 128];
    if (h.length >= 6) return [parseInt(h.slice(0, 2), 16) || 128, parseInt(h.slice(2, 4), 16) || 128, parseInt(h.slice(4, 6), 16) || 128];
    return [140, 160, 255];
  };
  const rgbStr = (r: number, g: number, b: number, a = 1) =>
    a >= 0.999 ? `rgb(${Math.round(clamp(r, 0, 255))},${Math.round(clamp(g, 0, 255))},${Math.round(clamp(b, 0, 255))})` : `rgba(${Math.round(clamp(r, 0, 255))},${Math.round(clamp(g, 0, 255))},${Math.round(clamp(b, 0, 255))},${clamp(a).toFixed(3)})`;
  const mixHex = (c1: string, c2: string, p: number, a = 1) => {
    const [r1, g1, b1] = parseHex(c1);
    const [r2, g2, b2] = parseHex(c2);
    return rgbStr(lerp(r1, r2, p), lerp(g1, g2, p), lerp(b1, b2, p), a);
  };

  const textBlock = (str: string, x: number, y: number, o: any = {}) => {
    const maxW = o.maxW ?? W * (H > W ? 0.8 : 0.84);
    const size = o.size ?? Math.round(Math.min(W, H) * 0.042);
    const weight = o.weight ?? 600;
    const tracking = o.tracking ?? 0;
    const lh = o.lineHeight ?? 1.28;
    const align = o.align ?? 'center';
    const rawLines = String(str ?? '').split('\n');
    const lines: string[] = [];
    for (const rl of rawLines) {
      const ws = rl.split(/\s+/).filter(Boolean);
      if (!ws.length) {
        lines.push('');
        continue;
      }
      let cur = ws[0];
      for (let i = 1; i < ws.length; i++) {
        const cand = `${cur} ${ws[i]}`;
        if (measure(cand, size, weight, o.family, tracking) <= maxW) cur = cand;
        else {
          lines.push(cur);
          cur = ws[i];
        }
      }
      lines.push(cur);
    }
    const totalH = lines.length * size * lh;
    const startY = o.valign === 'top' ? y + size * 0.5 : o.valign === 'bottom' ? y - totalH + size * 0.5 : y - totalH / 2 + (size * lh) / 2;
    let widest = 0;
    for (const ln of lines) widest = Math.max(widest, measure(ln, size, weight, o.family, tracking));
    ctx.save();
    applyStyle(o);
    if (o.plate) {
      const padX = o.padX ?? size * 0.7, padY = o.padY ?? size * 0.45;
      const bx = align === 'left' ? x - padX : align === 'right' ? x - widest - padX : x - widest / 2 - padX;
      const by = startY - size * 0.55 - padY;
      ctx.fillStyle = typeof o.plate === 'string' ? o.plate : 'rgba(8,10,16,0.68)';
      ctx.beginPath();
      ctx.roundRect(bx, by, widest + padX * 2, totalH + padY * 2, o.radius ?? size * 0.35);
      ctx.fill();
    }
    lines.forEach((ln, idx) => {
      if (ln) text(ln, x, startY + idx * size * lh, { ...o, size, weight, align, alpha: 1, blur: 0 });
    });
    ctx.restore();
    return { width: widest, height: totalH, lines: lines.length };
  };

  const layers = (cam: any, planes: any[]) => {
    const cx = cam?.x ?? 0, cy = cam?.y ?? 0, cz = cam?.zoom ?? 1, rot = cam?.rotate ?? 0;
    const list = Array.isArray(planes) ? [...planes].sort((a, b) => (a?.z ?? 1) - (b?.z ?? 1)) : [];
    for (const p of list) {
      if (!p || typeof p.draw !== 'function') continue;
      const z = p.z ?? 1;
      const pz = Math.max(0.05, 1 + (cz - 1) * z);
      ctx.save();
      if (p.alpha != null) ctx.globalAlpha *= clamp(p.alpha);
      if (p.blur && p.blur > 0.25) ctx.filter = `blur(${p.blur}px)`;
      if (p.blend) ctx.globalCompositeOperation = p.blend;
      ctx.translate(W / 2 - cx * z, H / 2 - cy * z);
      if (rot) ctx.rotate(((rot * z) * Math.PI) / 180);
      ctx.scale(pz, pz);
      ctx.translate(-W / 2, -H / 2);
      p.draw();
      ctx.restore();
    }
  };

  const sky = (tt: number, o: any = {}) => {
    const presets: Record<string, string[]> = {
      dawn: ['#0d1326', '#2b244d', '#9e4758', '#f39c6b', '#ffdca8'],
      sunset: ['#100d24', '#3b1d4a', '#a83358', '#f26a44', '#ffc46b'],
      midnight: ['#04060e', '#0a1228', '#132448', '#1c3766'],
      cyber: ['#05050b', '#0d1026', '#18143c', '#0e2d44'],
      aurora: ['#040812', '#091a2e', '#0f3847', '#1a5a58'],
      studio: ['#090a0f', '#121521', '#1b2033'],
    };
    const cols = Array.isArray(o.colors) && o.colors.length >= 2 ? o.colors : presets[o.preset ?? 'dawn'] ?? presets.dawn;
    bg(gradient(cols, o.angle ?? 90));
    const starAmt = o.stars ?? (o.preset === 'midnight' || o.preset === 'cyber' || o.preset === 'aurora' ? 0.85 : 0.25);
    if (starAmt > 0.02) {
      const r = rand(o.seed ?? 41);
      const count = Math.round(110 * clamp(starAmt, 0, 2));
      ctx.save();
      ctx.fillStyle = '#ffffff';
      for (let i = 0; i < count; i++) {
        const sx = r() * W, sy = r() * H * 0.72, sr = 0.8 + r() * 2.1, ph = r() * 6.28;
        ctx.globalAlpha = starAmt * (0.25 + 0.75 * Math.abs(Math.sin(tt * (0.8 + r()) + ph)));
        ctx.beginPath();
        ctx.arc(sx, sy, sr, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }
    if (o.preset === 'aurora' || o.aurora) {
      ctx.save();
      ctx.globalCompositeOperation = 'screen';
      for (let b = 0; b < 3; b++) {
        const ay = H * (0.2 + b * 0.07);
        const col = b === 0 ? '#32ffaa' : b === 1 ? '#38bdf8' : '#a855f7';
        ctx.fillStyle = col;
        ctx.globalAlpha = 0.14;
        ctx.beginPath();
        ctx.moveTo(0, ay + H * 0.18);
        for (let x = 0; x <= W; x += 24) {
          const wave = Math.sin(x * 0.004 + tt * (0.6 + b * 0.2) + b) * H * 0.045 + noise(x * 0.003, tt * 0.25 + b) * H * 0.04;
          ctx.lineTo(x, ay + wave);
        }
        ctx.lineTo(W, ay + H * 0.22);
        ctx.closePath();
        ctx.fill();
      }
      ctx.restore();
    }
    if (o.sun !== false) {
      const sx = o.sunX ?? W * 0.52, sy = o.sunY ?? H * 0.44;
      const rad = o.sunRadius ?? Math.min(W, H) * 0.095;
      const sunCol = o.sunColor ?? (o.preset === 'cyber' ? '#38bdf8' : o.preset === 'midnight' ? '#dbeafe' : '#ffe4a0');
      const halo = ctx.createRadialGradient(sx, sy, rad * 0.15, sx, sy, rad * 4.5);
      halo.addColorStop(0, sunCol);
      halo.addColorStop(0.35, mixHex(sunCol, cols[Math.min(2, cols.length - 1)], 0.5, 0.38));
      halo.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.save();
      ctx.globalCompositeOperation = 'screen';
      ctx.fillStyle = halo;
      ctx.fillRect(0, 0, W, H);
      if (o.rays !== false) {
        const rays = o.rayCount ?? 10;
        ctx.translate(sx, sy);
        ctx.rotate(tt * 0.03);
        for (let i = 0; i < rays; i++) {
          const a = (i / rays) * Math.PI * 2;
          ctx.save();
          ctx.rotate(a);
          ctx.globalAlpha = 0.07 + 0.04 * Math.sin(tt * 1.1 + i);
          ctx.fillStyle = sunCol;
          ctx.beginPath();
          ctx.moveTo(0, -rad * 0.25);
          ctx.lineTo(Math.max(W, H) * 0.9, -rad * 1.5);
          ctx.lineTo(Math.max(W, H) * 0.9, rad * 1.5);
          ctx.lineTo(0, rad * 0.25);
          ctx.closePath();
          ctx.fill();
          ctx.restore();
        }
      }
      ctx.restore();
      ctx.save();
      ctx.fillStyle = sunCol;
      ctx.shadowColor = sunCol;
      ctx.shadowBlur = rad * 0.8;
      ctx.beginPath();
      ctx.arc(sx, sy, rad, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    const cloudAmt = o.clouds ?? 0.45;
    if (cloudAmt > 0.02) {
      const r = rand(o.seed ?? 19);
      ctx.save();
      for (let i = 0; i < 7; i++) {
        const speed = 14 + r() * 22;
        const cw = W * (0.28 + r() * 0.32), ch = cw * 0.22;
        const span = W + cw * 2;
        const cx = ((((r() * span + tt * speed) % span) + span) % span) - cw;
        const cy = H * (0.14 + r() * 0.34);
        ctx.globalAlpha = cloudAmt * (0.12 + r() * 0.14);
        ctx.fillStyle = cols[cols.length - 1];
        ctx.beginPath();
        ctx.ellipse(cx, cy, cw * 0.5, ch * 0.5, 0, 0, Math.PI * 2);
        ctx.ellipse(cx - cw * 0.22, cy + ch * 0.1, cw * 0.32, ch * 0.38, 0, 0, Math.PI * 2);
        ctx.ellipse(cx + cw * 0.24, cy + ch * 0.08, cw * 0.34, ch * 0.4, 0, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }
  };

  // Periodic wrap-safe ridge & skyline generators (guaranteed zero vertical edge seams at any t or camX)
  const mountains = (tt: number, o: any = {}) => {
    const count = Math.max(1, Math.min(7, o.layers ?? 4));
    const camX = o.camX ?? tt * 45;
    const baseY = o.baseY ?? H * 0.82;
    const maxH = o.height ?? H * 0.34;
    const farCol = o.farColor ?? '#3b3359';
    const nearCol = o.nearColor ?? '#0a0c16';
    const fogCol = o.fogColor ?? '#f4a261';
    for (let l = 0; l < count; l++) {
      const depth = count === 1 ? 1 : l / (count - 1);
      const par = 0.18 + depth * 0.82;
      const y0 = lerp(baseY - maxH * 0.42, baseY, depth);
      const amp = maxH * (0.55 - depth * 0.24);
      const col = mixHex(farCol, nearCol, Math.pow(depth, 0.85));
      const step = 16;
      ctx.save();
      ctx.fillStyle = col;
      ctx.beginPath();
      ctx.moveTo(-step, H + 20);
      for (let sx = -step; sx <= W + step; sx += step) {
        const wx = (sx + camX * par) * 0.0028 + l * 4.7;
        const h =
          Math.sin(wx) * 0.46 +
          Math.sin(wx * 2.13 + 1.3) * 0.28 +
          Math.sin(wx * 4.37 + 2.9) * 0.15 +
          Math.cos(wx * 7.91 + l) * 0.07;
        const ry = y0 - (h * 0.5 + 0.5) * amp;
        ctx.lineTo(sx, ry);
      }
      ctx.lineTo(W + step, H + 20);
      ctx.closePath();
      ctx.fill();
      if (o.fog !== false && l < count - 1) {
        const fg = ctx.createLinearGradient(0, y0 - amp * 0.3, 0, y0 + amp * 0.45);
        fg.addColorStop(0, 'rgba(0,0,0,0)');
        fg.addColorStop(1, mixHex(fogCol, col, 0.55, 0.22 * (1 - depth)));
        ctx.fillStyle = fg;
        ctx.fillRect(0, y0 - amp * 0.3, W, amp * 0.8);
      }
      ctx.restore();
    }
  };

  const cityline = (tt: number, o: any = {}) => {
    const count = Math.max(1, Math.min(5, o.layers ?? 3));
    const camX = o.camX ?? tt * 60;
    const baseY = o.baseY ?? H * 0.84;
    const maxH = o.height ?? H * 0.38;
    const colNear = o.color ?? '#090b14';
    const colFar = o.farColor ?? '#1e2642';
    const winCol = o.accent ?? kit.palette.accent;
    for (let l = 0; l < count; l++) {
      const depth = count === 1 ? 1 : l / (count - 1);
      const par = 0.25 + depth * 0.75;
      const bw = Math.round(lerp(44, 88, depth));
      const scroll = camX * par;
      const firstIdx = Math.floor(scroll / bw) - 2;
      const visCount = Math.ceil(W / bw) + 5;
      const fill = mixHex(colFar, colNear, depth);
      ctx.save();
      for (let k = 0; k < visCount; k++) {
        const idx = firstIdx + k;
        const r = rand(idx * 977 + l * 131 + 17);
        const sx = idx * bw - scroll;
        const bh = maxH * (0.25 + r() * 0.75) * (0.65 + depth * 0.35);
        const by = baseY - bh + depth * 28;
        ctx.fillStyle = fill;
        ctx.fillRect(sx, by, bw - 3, H - by);
        if (r() > 0.62) {
          ctx.fillRect(sx + bw * 0.35, by - 18, 3, 18);
        }
        if (o.windows !== false && depth > 0.25) {
          ctx.fillStyle = winCol;
          const cols = Math.max(2, Math.floor((bw - 12) / 11));
          const rows = Math.min(18, Math.floor((bh - 16) / 15));
          for (let rw = 0; rw < rows; rw++) {
            for (let cl = 0; cl < cols; cl++) {
              if (r() > 0.42) continue;
              const blink = 0.45 + 0.55 * Math.sin(tt * (0.8 + r() * 1.5) + rw + cl);
              ctx.globalAlpha = (0.25 + 0.55 * depth) * blink;
              ctx.fillRect(sx + 6 + cl * 11, by + 10 + rw * 15, 6, 8);
            }
          }
          ctx.globalAlpha = 1;
        }
      }
      ctx.restore();
    }
  };

  const character2d = (x: number, y: number, scale = 1, o: any = {}) => {
    const tt = o.t ?? t;
    const act = o.action ?? 'idle';
    const style = o.style ?? 'editorial';
    const dir = o.facing === 'left' ? -1 : 1;
    const speed = act === 'run' ? 9.5 : act === 'walk' ? 5.2 : 2.2;
    const ph = (o.phase ?? 0) + tt * speed;
    const stride = act === 'run' ? 0.82 : act === 'walk' ? 0.48 : 0.04;
    const bounce = act === 'run' ? Math.abs(Math.sin(ph)) * 14 : act === 'walk' ? Math.abs(Math.sin(ph)) * 6 : act === 'float' ? Math.sin(ph) * 14 : Math.sin(ph) * 2.5;
    const lean = act === 'run' ? 0.22 : act === 'walk' ? 0.08 : 0;
    const primary = o.color ?? kit.palette.accent;
    const ink = o.ink ?? kit.palette.ink;
    const skin = style === 'robot' ? '#cbd5e1' : (o.skin ?? '#f6d5be');
    const dark = '#111522';

    ctx.save();
    ctx.translate(x, y);
    ctx.scale(scale * dir, scale);

    // Ground contact shadow (shrinks slightly at jump apex)
    if (o.shadow !== false) {
      const shScale = clamp(1 - bounce / 55, 0.45, 1.05);
      ctx.save();
      ctx.fillStyle = 'rgba(0,0,0,0.38)';
      ctx.beginPath();
      ctx.ellipse(0, 0, 42 * shScale, 10 * shScale, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    ctx.translate(0, -bounce);

    const drawLimb = (hx: number, hy: number, a1: number, l1: number, a2: number, l2: number, w: number, col: string, footCol?: string) => {
      const kx = hx + Math.sin(a1) * l1, ky = hy + Math.cos(a1) * l1;
      const fx = kx + Math.sin(a1 + a2) * l2, fy = ky + Math.cos(a1 + a2) * l2;
      ctx.strokeStyle = col;
      ctx.lineWidth = w;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.beginPath();
      ctx.moveTo(hx, hy);
      ctx.lineTo(kx, ky);
      ctx.lineTo(fx, fy);
      ctx.stroke();
      if (footCol) {
        ctx.fillStyle = footCol;
        ctx.beginPath();
        ctx.ellipse(fx + 5, fy, w * 0.72, w * 0.45, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    };

    const legA = Math.sin(ph) * stride;
    const legB = Math.sin(ph + Math.PI) * stride;
    const kneeA = Math.max(0.06, -Math.cos(ph) * stride * 0.85);
    const kneeB = Math.max(0.06, -Math.cos(ph + Math.PI) * stride * 0.85);
    const hipY = -78;

    // Back leg & back arm
    drawLimb(-4, hipY, legB, 38, kneeB, 38, 12, mixHex(dark, primary, 0.25), ink);
    const backArmA = act === 'wave' ? -0.35 : -legB * 0.75;
    drawLimb(-6, -132, backArmA, 30, -0.32, 26, 10, mixHex(primary, dark, 0.35), skin);

    // Flowing scarf / cape / hair ribbon behind torso
    if (o.scarf !== false && (style === 'anime' || act === 'run' || o.scarf)) {
      ctx.save();
      ctx.fillStyle = o.scarfColor ?? kit.palette.accent;
      ctx.beginPath();
      ctx.moveTo(-8, -134);
      const w1 = Math.sin(tt * 6) * 14, w2 = Math.cos(tt * 5.2) * 20;
      ctx.bezierCurveTo(-36, -138 + w1, -66, -120 + w2, -88, -110 + w1);
      ctx.bezierCurveTo(-64, -100 + w2, -34, -118 + w1, -6, -122);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }

    // Torso
    ctx.save();
    ctx.translate(0, hipY);
    ctx.rotate(lean);
    ctx.fillStyle = primary;
    ctx.beginPath();
    if (style === 'voxel' || style === 'robot') ctx.roundRect(-22, -62, 44, 64, style === 'voxel' ? 3 : 10);
    else ctx.roundRect(-20, -62, 40, 64, 16);
    ctx.fill();
    // Chest detail
    ctx.fillStyle = 'rgba(255,255,255,0.22)';
    ctx.beginPath();
    ctx.roundRect(-10, -48, 22, 10, 5);
    ctx.fill();

    // Head
    ctx.save();
    ctx.translate(2, -78 + Math.sin(ph * 0.5) * 2);
    ctx.fillStyle = skin;
    ctx.beginPath();
    if (style === 'robot' || style === 'voxel') ctx.roundRect(-20, -22, 40, 36, style === 'voxel' ? 3 : 10);
    else ctx.arc(0, -4, 21, 0, Math.PI * 2);
    ctx.fill();

    // Hair or robot antenna
    if (style === 'robot') {
      ctx.strokeStyle = ink;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(0, -22);
      ctx.lineTo(0, -33);
      ctx.stroke();
      ctx.fillStyle = kit.palette.accent;
      ctx.beginPath();
      ctx.arc(0, -35, 4.5, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.fillStyle = o.hair ?? '#181824';
      ctx.beginPath();
      ctx.arc(-2, -10, 21.5, Math.PI * 0.92, Math.PI * 2.08);
      ctx.fill();
    }

    // Blinking eyes
    const blink = Math.sin(tt * 1.7 + 0.4) > 0.96 ? 0.15 : 1;
    ctx.fillStyle = style === 'robot' ? '#38bdf8' : '#111522';
    ctx.beginPath();
    ctx.ellipse(8, -4, 2.8, 3.4 * blink, 0, 0, Math.PI * 2);
    ctx.ellipse(16, -4, 2.5, 3.2 * blink, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
    ctx.restore();

    // Front leg & front arm
    drawLimb(4, hipY, legA, 38, kneeA, 38, 12.5, dark, ink);
    const frontArmA = act === 'wave' ? -2.2 + Math.sin(tt * 9) * 0.35 : act === 'present' ? -1.15 : -legA * 0.8;
    const frontElbow = act === 'wave' ? -0.55 + Math.cos(tt * 9) * 0.25 : -0.35;
    drawLimb(6, -132, frontArmA, 30, frontElbow, 27, 10.5, primary, skin);

    ctx.restore();
  };

  const glassCard = (x: number, y: number, w: number, h: number, o: any = {}) => {
    const r = o.radius ?? 22;
    const acc = o.accent ?? kit.palette.accent;
    ctx.save();
    applyStyle(o);
    if (o.tiltX || o.tiltY || o.scale) {
      ctx.translate(x + w / 2, y + h / 2);
      const s = o.scale ?? 1;
      ctx.scale(s * (1 - Math.abs(o.tiltY ?? 0) * 0.08), s * (1 - Math.abs(o.tiltX ?? 0) * 0.08));
      if (o.rotate) ctx.rotate((o.rotate * Math.PI) / 180);
      ctx.translate(-(x + w / 2), -(y + h / 2));
    }
    ctx.shadowColor = o.glow ? acc : 'rgba(0,0,0,0.45)';
    ctx.shadowBlur = o.glow ?? 36;
    ctx.shadowOffsetY = 14;
    ctx.fillStyle = o.bg ?? 'rgba(15, 18, 28, 0.78)';
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, r);
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.shadowOffsetY = 0;

    // Top sheen & border
    const sheen = ctx.createLinearGradient(x, y, x, y + h);
    sheen.addColorStop(0, 'rgba(255,255,255,0.18)');
    sheen.addColorStop(0.4, 'rgba(255,255,255,0.03)');
    sheen.addColorStop(1, 'rgba(255,255,255,0.08)');
    ctx.strokeStyle = o.border ?? sheen;
    ctx.lineWidth = o.borderWidth ?? 1.5;
    ctx.stroke();

    const pad = Math.min(w, h) * 0.11;
    let cy = y + pad;
    if (o.tag) {
      const ts = Math.max(13, Math.round(h * 0.075));
      const tw = measure(String(o.tag).toUpperCase(), ts, 700, 'JetBrains Mono', 0.06) + ts * 1.1;
      ctx.fillStyle = mixHex(acc, '#000000', 0.72, 0.85);
      ctx.beginPath();
      ctx.roundRect(x + pad, cy, tw, ts * 1.65, ts * 0.5);
      ctx.fill();
      text(String(o.tag).toUpperCase(), x + pad + tw / 2, cy + ts * 0.84, { size: ts, weight: 700, family: 'JetBrains Mono', tracking: 0.06, color: acc });
      cy += ts * 2.25;
    }
    if (o.title) {
      const ts = o.titleSize ?? Math.max(18, Math.round(Math.min(w * 0.072, h * 0.15)));
      text(String(o.title), x + pad, cy + ts * 0.55, { size: ts, weight: 700, align: 'left', color: o.color ?? kit.palette.ink });
      cy += ts * 1.45;
    }
    if (o.value != null) {
      const vs = o.valueSize ?? Math.max(26, Math.round(Math.min(w * 0.14, h * 0.26)));
      text(String(o.value), x + pad, cy + vs * 0.55, { size: vs, weight: 800, align: 'left', color: acc, glow: 18, glowColor: acc });
      cy += vs * 1.3;
    }
    if (o.subtitle) {
      const ss = Math.max(14, Math.round(Math.min(w * 0.044, h * 0.095)));
      textBlock(String(o.subtitle), x + pad, cy, { maxW: w - pad * 2, size: ss, weight: 500, align: 'left', valign: 'top', color: 'rgba(240,242,248,0.74)' });
    }
    if (typeof o.progress === 'number') {
      const py = y + h - pad - 8;
      ctx.fillStyle = 'rgba(255,255,255,0.1)';
      ctx.beginPath();
      ctx.roundRect(x + pad, py, w - pad * 2, 8, 4);
      ctx.fill();
      ctx.fillStyle = acc;
      ctx.beginPath();
      ctx.roundRect(x + pad, py, Math.max(8, (w - pad * 2) * clamp(o.progress)), 8, 4);
      ctx.fill();
    }
    ctx.restore();
  };

  const waveform = (tt: number, x: number, y: number, w: number, h: number, o: any = {}) => {
    const count = Math.max(8, Math.min(96, o.bars ?? 36));
    const gap = w / count;
    const bw = Math.max(2, gap * 0.58);
    const col = o.color ?? kit.palette.accent;
    const e = energy(tt);
    ctx.save();
    applyStyle(o);
    ctx.fillStyle = col;
    for (let i = 0; i < count; i++) {
      const norm = 1 - Math.abs((i / (count - 1)) * 2 - 1);
      const wave = 0.25 + 0.75 * Math.abs(Math.sin(tt * 5.2 + i * 0.42) * Math.cos(tt * 3.1 - i * 0.19));
      const bh = Math.max(bw, h * clamp((0.15 + 0.85 * e) * wave * (0.35 + 0.65 * norm)));
      const bx = x + i * gap + (gap - bw) / 2;
      const by = o.mirror === false ? y + h - bh : y + (h - bh) / 2;
      ctx.beginPath();
      ctx.roundRect(bx, by, bw, bh, bw / 2);
      ctx.fill();
    }
    ctx.restore();
  };

  const chartBars = (tt: number, x: number, y: number, w: number, h: number, o: any = {}) => {
    const vals: number[] = Array.isArray(o.values) && o.values.length ? o.values : [0.42, 0.68, 0.55, 0.86, 0.96];
    const labels: string[] = Array.isArray(o.labels) ? o.labels : [];
    const start = o.start ?? 0, dur = o.dur ?? 0.8;
    const acc = o.accent ?? kit.palette.accent;
    const step = w / vals.length;
    const bw = step * 0.62;
    ctx.save();
    applyStyle(o);
    vals.forEach((v, i) => {
      const p = progress(tt, start + i * 0.08, dur, 'outExpo');
      const bh = Math.max(4, h * clamp(v) * p);
      const bx = x + i * step + (step - bw) / 2;
      const by = y + h - bh;
      ctx.fillStyle = i === vals.length - 1 ? acc : 'rgba(255,255,255,0.22)';
      ctx.beginPath();
      ctx.roundRect(bx, by, bw, bh, Math.min(10, bw * 0.25));
      ctx.fill();
      if (labels[i]) {
        text(labels[i], bx + bw / 2, y + h + 20, { size: Math.max(12, Math.round(bw * 0.24)), weight: 600, family: 'JetBrains Mono', color: 'rgba(240,242,248,0.68)' });
      }
    });
    ctx.restore();
  };

  const hudFrame = (tt: number, o: any = {}) => {
    const pad = o.margin ?? Math.round(Math.min(W, H) * 0.055);
    const len = o.corner ?? 26;
    const col = o.color ?? kit.palette.ink;
    ctx.save();
    ctx.globalAlpha = o.alpha ?? 0.42;
    ctx.strokeStyle = col;
    ctx.lineWidth = 2;
    for (const [cx, cy, sx, sy] of [
      [pad, pad, 1, 1],
      [W - pad, pad, -1, 1],
      [pad, H - pad, 1, -1],
      [W - pad, H - pad, -1, -1],
    ]) {
      ctx.beginPath();
      ctx.moveTo(cx, cy + sy * len);
      ctx.lineTo(cx, cy);
      ctx.lineTo(cx + sx * len, cy);
      ctx.stroke();
    }
    const fs = Math.max(13, Math.round(Math.min(W, H) * 0.015));
    if (o.label) text(String(o.label).toUpperCase(), pad + 10, pad + fs * 1.1, { size: fs, weight: 600, family: 'JetBrains Mono', align: 'left', tracking: 0.08, color: col });
    if (o.timecode !== false) {
      const mm = String(Math.floor(tt / 60)).padStart(2, '0');
      const ss = String(Math.floor(tt % 60)).padStart(2, '0');
      const ff = String(Math.floor((tt % 1) * (kit?.fps ?? 30))).padStart(2, '0');
      text(`${mm}:${ss}:${ff}`, W - pad - 10, pad + fs * 1.1, { size: fs, weight: 600, family: 'JetBrains Mono', align: 'right', tracking: 0.05, color: col });
    }
    ctx.restore();
  };

  // ---------- 3D perspective camera, lighting & Painter's z-sorted mesh engine ----------
  type V3 = [number, number, number];
  const vSub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const vAdd = (a: V3, b: V3): V3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  const vDot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const vCross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const vNorm = (a: V3): V3 => {
    const L = Math.hypot(a[0], a[1], a[2]) || 1;
    return [a[0] / L, a[1] / L, a[2] / L];
  };
  const rotEuler = (v: V3, rx = 0, ry = 0, rz = 0): V3 => {
    let [x, y, z] = v;
    if (rx) {
      const c = Math.cos(rx), s = Math.sin(rx);
      [y, z] = [y * c - z * s, y * s + z * c];
    }
    if (ry) {
      const c = Math.cos(ry), s = Math.sin(ry);
      [x, z] = [x * c + z * s, -x * s + z * c];
    }
    if (rz) {
      const c = Math.cos(rz), s = Math.sin(rz);
      [x, y] = [x * c - y * s, x * s + y * c];
    }
    return [x, y, z];
  };

  const cam3d = (o: any = {}) => {
    const pos: V3 = o.pos ?? [0, 1.8, 6.5];
    const target: V3 = o.target ?? [0, 0, 0];
    const upHint: V3 = o.up ?? [0, 1, 0];
    const fwd = vNorm(vSub(target, pos));
    let right = vCross(fwd, upHint);
    if (Math.hypot(right[0], right[1], right[2]) < 1e-5) right = [1, 0, 0];
    right = vNorm(right);
    const up = vNorm(vCross(right, fwd));
    const fov = clamp(o.fov ?? 52, 18, 120);
    const focal = (Math.min(W, H) * 0.5) / Math.tan((fov * Math.PI) / 360);
    const light = vNorm(o.light ?? [0.55, 0.82, 0.62]);
    return {
      pos,
      target,
      right,
      up,
      fwd,
      fov,
      focal,
      light,
      cx: o.cx ?? W / 2,
      cy: o.cy ?? H / 2,
      fog: o.fog ?? 0.04,
      fogColor: o.fogColor ?? kit?.palette?.bg ?? '#080a12',
    };
  };

  const project3d = (cam: any, x: number, y: number, z: number) => {
    const d: V3 = [x - cam.pos[0], y - cam.pos[1], z - cam.pos[2]];
    const vx = vDot(d, cam.right);
    const vy = vDot(d, cam.up);
    const vz = vDot(d, cam.fwd);
    if (vz <= 0.12) return { x: cam.cx, y: cam.cy, z: vz, scale: 0, visible: false };
    const s = cam.focal / vz;
    return { x: cam.cx + vx * s, y: cam.cy - vy * s, z: vz, scale: s, visible: true };
  };

  const grid3d = (cam: any, o: any = {}) => {
    const y = o.y ?? -1.6;
    const half = o.size ?? 14;
    const cells = Math.max(4, Math.min(40, o.cells ?? 18));
    const step = (half * 2) / cells;
    const scrollZ = ((o.scrollZ ?? 0) % step + step) % step;
    const col = o.color ?? kit.palette.accent;
    ctx.save();
    ctx.strokeStyle = col;
    ctx.lineWidth = o.width ?? 1.4;
    const segLine = (a: V3, b: V3, al: number) => {
      const p0 = project3d(cam, a[0], a[1], a[2]);
      const p1 = project3d(cam, b[0], b[1], b[2]);
      if (!p0.visible || !p1.visible) return;
      ctx.globalAlpha = clamp(al * Math.exp(-((p0.z + p1.z) * 0.5) * (o.fade ?? 0.075)));
      ctx.beginPath();
      ctx.moveTo(p0.x, p0.y);
      ctx.lineTo(p1.x, p1.y);
      ctx.stroke();
    };
    const alpha = o.alpha ?? 0.36;
    for (let i = 0; i <= cells; i++) {
      const x = -half + i * step;
      for (let s = 0; s < cells; s++) {
        const z0 = -half + s * step + scrollZ;
        const z1 = z0 + step;
        segLine([x, y, z0], [x, y, z1], alpha);
      }
      const z = -half + i * step + scrollZ;
      for (let s = 0; s < cells; s++) {
        const x0 = -half + s * step;
        segLine([x0, y, z], [x0 + step, y, z], alpha);
      }
    }
    ctx.restore();
  };

  const starfield3d = (cam: any, tt: number, o: any = {}) => {
    const count = Math.min(450, o.count ?? 180);
    const spread = o.spread ?? 14;
    const depth = o.depth ?? 22;
    const speed = o.speed ?? 3.5;
    const r = rand(o.seed ?? 73);
    const col = o.color ?? kit.palette.ink;
    ctx.save();
    ctx.fillStyle = col;
    ctx.strokeStyle = col;
    for (let i = 0; i < count; i++) {
      const sx = (r() - 0.5) * spread * 2;
      const sy = (r() - 0.5) * spread * 2;
      const baseZ = r() * depth;
      const wz = depth - (((baseZ + tt * speed) % depth + depth) % depth) - depth * 0.25;
      const p = project3d(cam, sx, sy, wz);
      if (!p.visible) continue;
      const sz = clamp((o.size ?? 0.055) * p.scale, 0.8, 12);
      const al = clamp((o.alpha ?? 0.85) * (1 - p.z / (depth * 1.15)));
      if (al <= 0.02) continue;
      ctx.globalAlpha = al;
      if (o.trails) {
        const pPrev = project3d(cam, sx, sy, wz + speed * 0.09);
        if (pPrev.visible) {
          ctx.lineWidth = Math.max(1, sz * 0.7);
          ctx.beginPath();
          ctx.moveTo(pPrev.x, pPrev.y);
          ctx.lineTo(p.x, p.y);
          ctx.stroke();
          continue;
        }
      }
      ctx.beginPath();
      ctx.arc(p.x, p.y, sz, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  };

  const world3d = (cam: any, build: (w: any) => void) => {
    const queue: { depth: number; draw: () => void }[] = [];
    const xform = (v: V3, pos: V3, rot: V3, sc: V3): V3 => {
      const scaled: V3 = [v[0] * sc[0], v[1] * sc[1], v[2] * sc[2]];
      return vAdd(rotEuler(scaled, rot[0], rot[1], rot[2]), pos);
    };
    const addMesh = (o: any) => {
      const verts: V3[] = o.verts ?? [];
      const faces: number[][] = o.faces ?? [];
      const pos: V3 = o.pos ?? [0, 0, 0];
      const rot: V3 = o.rot ?? [0, 0, 0];
      const sc: V3 = Array.isArray(o.scale) ? o.scale : [o.scale ?? 1, o.scale ?? 1, o.scale ?? 1];
      const worldV = verts.map((v) => xform(v, pos, rot, sc));
      const projV = worldV.map((v) => project3d(cam, v[0], v[1], v[2]));
      const baseRgb = parseHex(o.color ?? kit.palette.accent);
      const fogRgb = parseHex(cam.fogColor);
      const rimRgb = parseHex(o.rimColor ?? '#ffffff');
      const alpha = o.alpha ?? 1;
      const wire = !!o.wire;
      const emissive = clamp(o.emissive ?? 0.16, 0, 1);

      for (const f of faces) {
        if (f.length < 3) continue;
        let vis = true;
        let cz = 0;
        let cx = 0, cy = 0, cwz = 0;
        for (const idx of f) {
          const pv = projV[idx];
          const wv = worldV[idx];
          if (!pv || !pv.visible) {
            vis = false;
            break;
          }
          cz += pv.z;
          cx += wv[0];
          cy += wv[1];
          cwz += wv[2];
        }
        if (!vis) continue;
        cz /= f.length;
        const center: V3 = [cx / f.length, cy / f.length, cwz / f.length];
        const n = vNorm(vCross(vSub(worldV[f[1]], worldV[f[0]]), vSub(worldV[f[2]], worldV[f[0]])));
        const toCam = vNorm(vSub(cam.pos, center));
        const facing = vDot(n, toCam);
        if (!wire && !o.doubleSided && facing < -0.03) continue;
        const nEff: V3 = facing < 0 ? [-n[0], -n[1], -n[2]] : n;
        const diff = Math.max(0, vDot(nEff, cam.light));
        const halfVec = vNorm(vAdd(cam.light, toCam));
        const spec = Math.pow(Math.max(0, vDot(nEff, halfVec)), o.shininess ?? 28) * (o.specular ?? 0.35);
        const rim = Math.pow(1 - Math.max(0, vDot(nEff, toCam)), 2.4) * (o.rim ?? 0.28);
        const lit = clamp(emissive + diff * 0.82, 0, 1.35);
        let r = baseRgb[0] * lit + spec * 255 + rimRgb[0] * rim;
        let g = baseRgb[1] * lit + spec * 255 + rimRgb[1] * rim;
        let b = baseRgb[2] * lit + spec * 255 + rimRgb[2] * rim;
        const fogP = clamp(1 - Math.exp(-cz * (cam.fog ?? 0.04)), 0, 0.92);
        r = lerp(r, fogRgb[0], fogP);
        g = lerp(g, fogRgb[1], fogP);
        b = lerp(b, fogRgb[2], fogP);
        const fillCol = rgbStr(r, g, b, alpha);
        const pts = f.map((idx) => projV[idx]);
        queue.push({
          depth: cz,
          draw: () => {
            ctx.save();
            if (o.glow) {
              ctx.shadowColor = o.color ?? kit.palette.accent;
              ctx.shadowBlur = o.glow;
            }
            ctx.beginPath();
            ctx.moveTo(pts[0].x, pts[0].y);
            for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].x, pts[i].y);
            ctx.closePath();
            if (!wire) {
              ctx.fillStyle = fillCol;
              ctx.fill();
              ctx.strokeStyle = o.stroke ?? fillCol;
              ctx.lineWidth = o.strokeWidth ?? 0.65;
              ctx.lineJoin = 'round';
              ctx.stroke();
            } else {
              ctx.strokeStyle = o.stroke ?? rgbStr(baseRgb[0], baseRgb[1], baseRgb[2], alpha);
              ctx.lineWidth = o.strokeWidth ?? 1.6;
              ctx.stroke();
            }
            ctx.restore();
          },
        });
      }
    };

    const api = {
      mesh: addMesh,
      cube: (o: any = {}) => {
        const s: V3 = Array.isArray(o.size) ? [o.size[0] / 2, o.size[1] / 2, o.size[2] / 2] : [(o.size ?? 1.6) / 2, (o.size ?? 1.6) / 2, (o.size ?? 1.6) / 2];
        const verts: V3[] = [
          [-s[0], -s[1], -s[2]], [s[0], -s[1], -s[2]], [s[0], s[1], -s[2]], [-s[0], s[1], -s[2]],
          [-s[0], -s[1], s[2]], [s[0], -s[1], s[2]], [s[0], s[1], s[2]], [-s[0], s[1], s[2]],
        ];
        const faces = [
          [4, 5, 6, 7], [1, 0, 3, 2], [5, 1, 2, 6],
          [0, 4, 7, 3], [3, 7, 6, 2], [0, 1, 5, 4],
        ];
        addMesh({ ...o, verts, faces, scale: 1 });
      },
      prism: (o: any = {}) => {
        const sides = Math.max(3, Math.min(24, o.sides ?? 6));
        const rad = o.radius ?? 1.1;
        const h = (o.height ?? 2.2) / 2;
        const verts: V3[] = [];
        const faces: number[][] = [];
        if (o.pointed) {
          // Bipyramid crystal / diamond
          verts.push([0, h * 1.25, 0], [0, -h * 1.25, 0]);
          for (let i = 0; i < sides; i++) {
            const a = (i / sides) * Math.PI * 2;
            verts.push([Math.cos(a) * rad, 0, Math.sin(a) * rad]);
          }
          for (let i = 0; i < sides; i++) {
            const c = 2 + i, nx = 2 + ((i + 1) % sides);
            faces.push([0, nx, c], [1, c, nx]);
          }
        } else {
          for (let i = 0; i < sides; i++) {
            const a = (i / sides) * Math.PI * 2;
            verts.push([Math.cos(a) * rad, h, Math.sin(a) * rad]);
          }
          for (let i = 0; i < sides; i++) {
            const a = (i / sides) * Math.PI * 2;
            verts.push([Math.cos(a) * rad, -h, Math.sin(a) * rad]);
          }
          faces.push(Array.from({ length: sides }, (_, i) => sides - 1 - i));
          faces.push(Array.from({ length: sides }, (_, i) => sides + i));
          for (let i = 0; i < sides; i++) {
            const nx = (i + 1) % sides;
            faces.push([i, nx, sides + nx, sides + i]);
          }
        }
        addMesh({ ...o, verts, faces, scale: o.scale ?? 1 });
      },
      sphere: (o: any = {}) => {
        const rad = o.radius ?? 1.25;
        const lat = Math.max(6, Math.min(28, o.lat ?? 14));
        const lon = Math.max(8, Math.min(36, o.lon ?? 20));
        const verts: V3[] = [];
        const faces: number[][] = [];
        for (let i = 0; i <= lat; i++) {
          const th = (i / lat) * Math.PI;
          const sinT = Math.sin(th), cosT = Math.cos(th);
          for (let j = 0; j < lon; j++) {
            const ph = (j / lon) * Math.PI * 2;
            verts.push([rad * sinT * Math.cos(ph), rad * cosT, rad * sinT * Math.sin(ph)]);
          }
        }
        for (let i = 0; i < lat; i++) {
          for (let j = 0; j < lon; j++) {
            const nj = (j + 1) % lon;
            const a = i * lon + j, b = i * lon + nj, c = (i + 1) * lon + nj, d = (i + 1) * lon + j;
            if (i === 0) faces.push([a, c, d]);
            else if (i === lat - 1) faces.push([a, b, d]);
            else faces.push([a, b, c, d]);
          }
        }
        addMesh({ ...o, verts, faces, scale: o.scale ?? 1 });
      },
      torus: (o: any = {}) => {
        const R = o.R ?? 1.5, r = o.r ?? 0.36;
        const segs = Math.max(8, Math.min(40, o.segs ?? 24));
        const tube = Math.max(6, Math.min(24, o.tubeSegs ?? 12));
        const verts: V3[] = [];
        const faces: number[][] = [];
        for (let i = 0; i < segs; i++) {
          const u = (i / segs) * Math.PI * 2;
          const cu = Math.cos(u), su = Math.sin(u);
          for (let j = 0; j < tube; j++) {
            const v = (j / tube) * Math.PI * 2;
            const cv = Math.cos(v), sv = Math.sin(v);
            verts.push([(R + r * cv) * cu, r * sv, (R + r * cv) * su]);
          }
        }
        for (let i = 0; i < segs; i++) {
          const ni = (i + 1) % segs;
          for (let j = 0; j < tube; j++) {
            const nj = (j + 1) % tube;
            faces.push([i * tube + j, ni * tube + j, ni * tube + nj, i * tube + nj]);
          }
        }
        addMesh({ ...o, verts, faces, scale: o.scale ?? 1 });
      },
      ribbon: (o: any = {}) => {
        const pts: V3[] = Array.isArray(o.points) ? o.points : [];
        if (pts.length < 2) return;
        const halfW = (o.width ?? 0.22) * 0.5;
        const verts: V3[] = [];
        const faces: number[][] = [];
        for (let i = 0; i < pts.length; i++) {
          const p = pts[i];
          const next = pts[Math.min(pts.length - 1, i + 1)];
          const prev = pts[Math.max(0, i - 1)];
          const tang = vNorm(vSub(next, prev));
          const toC = vNorm(vSub(cam.pos, p));
          const side = vNorm(vCross(tang, toC));
          const taper = o.taper ? Math.sin((i / (pts.length - 1)) * Math.PI) : 1;
          verts.push(
            [p[0] + side[0] * halfW * taper, p[1] + side[1] * halfW * taper, p[2] + side[2] * halfW * taper],
            [p[0] - side[0] * halfW * taper, p[1] - side[1] * halfW * taper, p[2] - side[2] * halfW * taper],
          );
          if (i > 0) {
            const b = (i - 1) * 2;
            faces.push([b, b + 1, b + 3, b + 2]);
          }
        }
        addMesh({ ...o, verts, faces, doubleSided: true, emissive: o.emissive ?? 0.55 });
      },
      line: (o: any = {}) => {
        const a: V3 = o.a ?? [0, 0, 0], b: V3 = o.b ?? [0, 1, 0];
        const p0 = project3d(cam, a[0], a[1], a[2]);
        const p1 = project3d(cam, b[0], b[1], b[2]);
        if (!p0.visible || !p1.visible) return;
        queue.push({
          depth: (p0.z + p1.z) * 0.5,
          draw: () => {
            ctx.save();
            ctx.globalAlpha = o.alpha ?? 0.85;
            ctx.strokeStyle = o.color ?? kit.palette.accent;
            ctx.lineWidth = o.width ?? 2;
            if (o.glow) {
              ctx.shadowColor = ctx.strokeStyle as string;
              ctx.shadowBlur = o.glow;
            }
            ctx.beginPath();
            ctx.moveTo(p0.x, p0.y);
            ctx.lineTo(p1.x, p1.y);
            ctx.stroke();
            ctx.restore();
          },
        });
      },
      card: (o: any = {}) => {
        const hw = (o.w ?? 2.2) / 2, hh = (o.h ?? 1.35) / 2;
        const pos: V3 = o.pos ?? [0, 0, 0];
        const cp = project3d(cam, pos[0], pos[1], pos[2]);
        if (!cp.visible) return;
        const billboard = o.billboard !== false;
        let proj: any[] = [];
        let cw = 0, ch = 0, cx = cp.x, cy = cp.y;
        if (billboard) {
          cw = Math.max(48, (o.w ?? 2.2) * cp.scale);
          ch = Math.max(30, (o.h ?? 1.35) * cp.scale);
          proj = [
            { x: cx - cw / 2, y: cy - ch / 2, z: cp.z },
            { x: cx + cw / 2, y: cy - ch / 2, z: cp.z },
            { x: cx + cw / 2, y: cy + ch / 2, z: cp.z },
            { x: cx - cw / 2, y: cy + ch / 2, z: cp.z },
          ];
        } else {
          const rot: V3 = o.rot ?? [0, 0, 0];
          const corners: V3[] = [[-hw, hh, 0], [hw, hh, 0], [hw, -hh, 0], [-hw, -hh, 0]].map((c) => vAdd(rotEuler(c as V3, rot[0], rot[1], rot[2]), pos));
          proj = corners.map((c) => project3d(cam, c[0], c[1], c[2]));
          if (proj.some((p) => !p.visible)) return;
          cx = (proj[0].x + proj[2].x) * 0.5;
          cy = (proj[0].y + proj[2].y) * 0.5;
          cw = Math.hypot(proj[1].x - proj[0].x, proj[1].y - proj[0].y);
          ch = Math.hypot(proj[3].x - proj[0].x, proj[3].y - proj[0].y);
          const area = Math.abs((proj[1].x - proj[0].x) * (proj[3].y - proj[0].y) - (proj[1].y - proj[0].y) * (proj[3].x - proj[0].x));
          if (area < 900 || cw < 32 || ch < 20) return;
        }
        const cz = (proj[0].z + proj[1].z + proj[2].z + proj[3].z) * 0.25;
        queue.push({
          depth: cz,
          draw: () => {
            ctx.save();
            ctx.globalAlpha = o.alpha ?? 0.92;
            const accent = o.accent ?? kit.palette.accent;
            ctx.beginPath();
            if (billboard) {
              const rad = Math.min(18, ch * 0.18);
              const x0 = cx - cw / 2, y0 = cy - ch / 2;
              ctx.moveTo(x0 + rad, y0);
              ctx.lineTo(x0 + cw - rad, y0);
              ctx.quadraticCurveTo(x0 + cw, y0, x0 + cw, y0 + rad);
              ctx.lineTo(x0 + cw, y0 + ch - rad);
              ctx.quadraticCurveTo(x0 + cw, y0 + ch, x0 + cw - rad, y0 + ch);
              ctx.lineTo(x0 + rad, y0 + ch);
              ctx.quadraticCurveTo(x0, y0 + ch, x0, y0 + ch - rad);
              ctx.lineTo(x0, y0 + rad);
              ctx.quadraticCurveTo(x0, y0, x0 + rad, y0);
            } else {
              ctx.moveTo(proj[0].x, proj[0].y);
              for (let i = 1; i < 4; i++) ctx.lineTo(proj[i].x, proj[i].y);
            }
            ctx.closePath();
            if (o.glow) {
              ctx.shadowColor = accent;
              ctx.shadowBlur = o.glow;
            }
            ctx.fillStyle = o.color ?? 'rgba(12, 16, 30, 0.84)';
            ctx.fill();
            ctx.shadowBlur = 0;
            ctx.strokeStyle = o.border ?? accent;
            ctx.lineWidth = o.borderWidth ?? 1.8;
            ctx.stroke();
            ctx.clip();
            if (o.title) {
              const padW = cw * 0.82;
              const ts = Math.min(clamp(ch * 0.22, 9, 28), fit(String(o.title), padW, 700, 'Space Grotesk', 0.04, 28));
              const vs = o.value != null ? Math.min(clamp(ch * 0.34, 12, 40), fit(String(o.value), padW, 800, 'Space Grotesk', 0.01, 40)) : 0;
              text(String(o.title), cx, cy - (o.value != null ? ch * 0.16 : 0), { size: ts, weight: 700, color: kit.palette.ink, tracking: 0.04 });
              if (o.value != null) text(String(o.value), cx, cy + ch * 0.18, { size: vs, weight: 800, color: accent });
            }
            ctx.restore();
          },
        });
      },
    };
    build(api);
    queue.sort((a, b) => b.depth - a.depth);
    for (const item of queue) item.draw();
  };

  const orbitRings3d = (cam: any, tt: number, o: any = {}) => {
    const count = Math.max(1, Math.min(6, o.rings ?? 3));
    const baseR = o.radius ?? 2.2;
    const center: V3 = o.pos ?? [0, 0, 0];
    const col = o.color ?? kit.palette.accent;
    const segs = 56;
    ctx.save();
    for (let r = 0; r < count; r++) {
      const rad = baseR * (1 + r * 0.24);
      const rx = (o.tilt ?? 0.55) + r * 0.48 + Math.sin(tt * 0.4 + r) * 0.2;
      const ry = tt * (0.45 + r * 0.18) * (r % 2 === 0 ? 1 : -1);
      const rz = r * 0.6;
      ctx.strokeStyle = r % 2 === 0 ? col : kit.palette.ink;
      ctx.lineWidth = o.width ?? 2;
      ctx.globalAlpha = (o.alpha ?? 0.65) * (1 - r * 0.14);
      ctx.beginPath();
      let started = false;
      for (let s = 0; s <= segs; s++) {
        const a = (s / segs) * Math.PI * 2;
        const pt = vAdd(rotEuler([Math.cos(a) * rad, 0, Math.sin(a) * rad], rx, ry, rz), center);
        const p = project3d(cam, pt[0], pt[1], pt[2]);
        if (!p.visible) {
          started = false;
          continue;
        }
        if (!started) {
          ctx.moveTo(p.x, p.y);
          started = true;
        } else ctx.lineTo(p.x, p.y);
      }
      ctx.stroke();
      // Orbiting energy node on each ring
      const na = tt * (1.2 + r * 0.35) + r * 2.1;
      const npt = vAdd(rotEuler([Math.cos(na) * rad, 0, Math.sin(na) * rad], rx, ry, rz), center);
      const np = project3d(cam, npt[0], npt[1], npt[2]);
      if (np.visible) {
        ctx.save();
        ctx.globalAlpha = 0.95;
        ctx.fillStyle = col;
        ctx.shadowColor = col;
        ctx.shadowBlur = 18;
        ctx.beginPath();
        ctx.arc(np.x, np.y, clamp(0.08 * np.scale, 3, 11), 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    }
    ctx.restore();
  };

  // ---------- footage ----------
  const drawClip = (i: number, local: number, o: any = {}) => {
    const v = videos.length ? videos[((i % videos.length) + videos.length) % videos.length] : null;
    if (!v || !v.videoWidth) return false;
    const idx = videos.indexOf(v);
    const d = v.duration || 1;
    const want = ((o.from ?? 0) + Math.max(0, local) * (o.speed ?? 1)) % d;
    wants[idx] = want;
    const x = o.x ?? 0, y = o.y ?? 0, w = o.w ?? W, h = o.h ?? H;
    const vr = v.videoWidth / v.videoHeight, r = w / h;
    const cover = (o.fit ?? 'cover') === 'cover';
    let dw = w, dh = h;
    if (cover ? vr > r : vr < r) dw = h * vr;
    else dh = w / vr;
    const z = o.scale ?? 1;
    ctx.save();
    applyStyle(o);
    if (o.filter) ctx.filter = o.filter;
    ctx.beginPath();
    ctx.rect(x, y, w, h);
    ctx.clip();
    ctx.translate(x + w / 2 + (o.dx ?? 0), y + h / 2 + (o.dy ?? 0));
    if (o.rotate) ctx.rotate((o.rotate * Math.PI) / 180);
    ctx.scale(z, z);
    ctx.drawImage(v, -dw / 2, -dh / 2, dw, dh);
    ctx.restore();
    return true;
  };
  const imageIndex = (ref: any) => {
    if (typeof ref === 'number') return images.length ? ((Math.floor(ref) % images.length) + images.length) % images.length : -1;
    if (ref === 'logo') return images.findIndex((im) => im.kind === 'logo');
    return images.findIndex((im) => im.name === ref || im.kind === ref);
  };
  const drawImage = (ref: any, o: any = {}) => {
    const im = images[imageIndex(ref)];
    if (!im) return null;
    const ir = im.w / im.h;
    let x = o.x, y = o.y, w = o.w, h = o.h;
    if (w == null && h == null) w = W * 0.5;
    if (w == null) w = h * ir;
    if (h == null) h = w / ir;
    if (x == null) x = (W - w) / 2;
    if (y == null) y = (H - h) / 2;
    const fitMode = o.fit ?? 'contain';
    let dw = w, dh = h;
    if (fitMode !== 'fill') {
      const r = w / h;
      if (fitMode === 'cover' ? ir > r : ir < r) dw = h * ir;
      else dh = w / ir;
    }
    const z = o.scale ?? 1;
    ctx.save();
    applyStyle(o);
    if (o.filter) ctx.filter = o.filter;
    if (o.shadow) {
      ctx.shadowColor = o.shadowColor ?? 'rgba(0,0,0,0.45)';
      ctx.shadowBlur = o.shadow;
      ctx.shadowOffsetY = o.shadow * 0.35;
    }
    ctx.translate(x + w / 2 + (o.dx ?? 0), y + h / 2 + (o.dy ?? 0));
    if (o.rotate) ctx.rotate((o.rotate * Math.PI) / 180);
    ctx.scale(z, z);
    const bw = fitMode === 'cover' ? w : dw, bh = fitMode === 'cover' ? h : dh;
    if (o.radius || fitMode === 'cover') {
      if (o.shadow) {
        ctx.fillStyle = o.frame ?? kit.palette.bg;
        ctx.beginPath();
        ctx.roundRect(-bw / 2, -bh / 2, bw, bh, o.radius ?? 0);
        ctx.fill();
        ctx.shadowBlur = 0;
        ctx.shadowOffsetY = 0;
      }
      ctx.beginPath();
      ctx.roundRect(-bw / 2, -bh / 2, bw, bh, o.radius ?? 0);
      ctx.clip();
    }
    ctx.drawImage(im.el, -dw / 2, -dh / 2, dw, dh);
    ctx.restore();
    return { x: x + (w - bw) / 2, y: y + (h - bh) / 2, w: bw, h: bh };
  };
  const syncVideos = () => {
    videos.forEach((v, i) => {
      const want = wants[i];
      if (want == null) {
        if (!v.paused) v.pause();
        return;
      }
      const drift = Math.abs(v.currentTime - want);
      if (playing) {
        if (v.paused) void v.play().catch(() => undefined);
        if (drift > 0.25) v.currentTime = want;
      } else {
        if (!v.paused) v.pause();
        if (drift > 0.03 && !v.seeking) v.currentTime = want;
      }
    });
  };

  // ---------- frame loop ----------
  const frame = () => {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'source-over';
    ctx.filter = 'none';
    ctx.shadowBlur = 0;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.setTransform(S, 0, 0, S, 0, 0);
    if (!scene || failed) {
      ctx.fillStyle = '#0b0b0d';
      ctx.fillRect(0, 0, W, H);
      return;
    }
    wants = videos.map(() => null as unknown as number);
    kit.t = t;
    try {
      ctx.save();
      scene.render(kit, t, state);
      ctx.restore();
      if (!okSent) {
        okSent = true;
        post({ type: 'ok' });
      }
    } catch (e) {
      fail(e);
    }
    if (!busy) syncVideos();
  };
  const resize = (max: number) => {
    S = max / Math.max(W, H);
    canvas.width = Math.round(W * S);
    canvas.height = Math.round(H * S);
  };
  const seekTo = (v: HTMLVideoElement, want: number) =>
    new Promise<void>((resolve) => {
      if (!v.duration || (Math.abs(v.currentTime - want) < 0.002 && !v.seeking && v.readyState >= 2)) return resolve();
      const done = () => {
        v.removeEventListener('seeked', done);
        clearTimeout(timer);
        resolve();
      };
      const timer = setTimeout(done, 4000);
      v.addEventListener('seeked', done);
      if (!v.paused) v.pause();
      v.currentTime = want;
    });
  const renderExact = async (tt: number) => {
    await Promise.all([imagesReady, fontsReady]);
    await Promise.all(videos.map((v) => (v.readyState >= 1 ? null : new Promise((r) => v.addEventListener('loadeddata', r, { once: true })))));
    t = tt;
    frame();
    await Promise.all(videos.map((v, i) => (wants[i] == null ? null : seekTo(v, wants[i]))));
    t = tt;
    frame();
    return createImageBitmap(canvas);
  };
  const loop = () => {
    if (!busy) frame();
    if (capture && !busy) createImageBitmap(canvas).then((bmp) => post({ type: 'bitmap', bmp, t }, [bmp]), () => undefined);
    requestAnimationFrame(loop);
  };
  const lineOf = (e: any) => {
    const m = String(e?.stack ?? '').match(/<anonymous>:(\d+):\d+|Function:(\d+):\d+|eval[^:]*:(\d+):\d+/);
    const n = m ? Number(m[1] ?? m[2] ?? m[3]) - 2 : 0;
    return n > 0 ? n : undefined;
  };
  const fail = (e: any) => {
    failed = String(e?.message ?? e);
    post({ type: 'error', message: failed, line: lineOf(e) });
  };

  window.addEventListener('message', (e) => {
    if (e.source !== window.parent) return;
    const m = e.data ?? {};
    if (m.type === 't') {
      t = Number(m.t) || 0;
      playing = !!m.playing;
    } else if (m.type === 'capture') capture = !!m.on;
    else if (m.type === 'export') {
      busy = !!m.on;
      playing = false;
      resize(busy ? Math.max(W, H) : previewRes);
    } else if (m.type === 'render') {
      busy = true;
      renderExact(Number(m.t) || 0).then(
        (bmp) => post({ type: 'frame', id: m.id, bmp, error: failed || undefined }, [bmp]),
        (e) => post({ type: 'frame', id: m.id, error: String(e?.message ?? e) }),
      );
    } else if (m.type === 'snap') {
      const times: number[] = Array.isArray(m.times) ? m.times.slice(0, 12).map(Number).filter((x: number) => Number.isFinite(x)) : [];
      const keep = t;
      const wasBusy = busy;
      const sc = document.createElement('canvas');
      sc.width = Math.min(640, Number(m.w) || 384);
      sc.height = Math.round((sc.width * canvas.height) / canvas.width);
      const c2 = sc.getContext('2d') as CanvasRenderingContext2D;
      const frames: { t: number; url: string }[] = [];
      busy = true;
      (async () => {
        for (const tt of times) {
          if (videos.length) (await renderExact(tt)).close();
          else {
            t = tt;
            frame();
          }
          if (failed) break;
          c2.drawImage(canvas, 0, 0, sc.width, sc.height);
          frames.push({ t: tt, url: sc.toDataURL('image/jpeg', 0.72) });
        }
      })().then(
        () => undefined,
        (err) => fail(err),
      ).finally(() => {
        busy = wasBusy;
        t = keep;
        post({ type: 'snaps', id: m.id, frames, error: failed || undefined });
      });
    } else if (m.type === 'load') {
      const c = m.comp ?? {};
      W = c.W ?? 1080;
      H = c.H ?? 1920;
      previewRes = c.res ?? 1280;
      resize(busy ? Math.max(W, H) : previewRes);
      document.documentElement.style.setProperty('--ar', `${W} / ${H}`);
      beats = Array.isArray(m.audio?.beats) ? m.audio.beats.filter((x: unknown) => typeof x === 'number') : [];
      energyEnv = Array.isArray(m.audio?.energy) ? m.audio.energy : [];
      audioDur = Number(m.audio?.duration) || 0;
      bpm = Number(m.audio?.bpm) || Number(c.bpm) || 120;
      if (Array.isArray(m.clips)) {
        videos.forEach((v) => URL.revokeObjectURL(v.src));
        videos = (m.clips as Blob[]).map((b) => {
          const v = document.createElement('video');
          v.muted = true;
          v.playsInline = true;
          v.preload = 'auto';
          v.src = URL.createObjectURL(b);
          v.addEventListener('loadedmetadata', () => post({ type: 'clips', durations: videos.map((x) => x.duration || 0) }));
          return v;
        });
      }
      if (Array.isArray(m.images)) {
        images.forEach((im) => URL.revokeObjectURL(im.el.src));
        const list = (m.images as { name: string; kind: string; blob: Blob }[]).filter((x) => x && x.blob instanceof Blob);
        images = list.map((x) => {
          const el = new Image();
          el.src = URL.createObjectURL(x.blob);
          return { name: String(x.name ?? ''), kind: String(x.kind ?? 'image'), el, w: 1, h: 1 };
        });
        imagesReady = Promise.all(
          images.map((im) =>
            im.el.decode().then(
              () => {
                im.w = im.el.naturalWidth || 512;
                im.h = im.el.naturalHeight || 512;
              },
              () => undefined,
            ),
          ),
        ).then(() => post({ type: 'images', sizes: images.map((im) => [im.w, im.h]) }));
      }
      if (m.brand !== undefined) brand = m.brand && typeof m.brand === 'object' ? m.brand : null;
      const fams = Array.isArray(m.fonts) ? (m.fonts as unknown[]).filter((f): f is string => typeof f === 'string' && /^[A-Za-z0-9 ]{2,40}$/.test(f)).slice(0, 4) : [];
      if (Array.isArray(m.fonts) && fams.join('|') !== fontKey) {
        fontKey = fams.join('|');
        const id = 'brand-fonts';
        document.getElementById(id)?.remove();
        if (fams.length) {
          const link = document.createElement('link');
          link.id = id;
          link.rel = 'stylesheet';
          link.href = 'https://fonts.googleapis.com/css2?' + fams.map((f) => 'family=' + f.replace(/ /g, '+') + (SINGLE_WEIGHT.test(f) ? '' : ':wght@400;500;600;700;800')).join('&') + '&display=swap';
          const loaded = new Promise((r) => {
            link.onload = r;
            link.onerror = r;
            setTimeout(r, 5000);
          });
          document.head.appendChild(link);
          fontsReady = loaded.then(() => Promise.all(fams.map((f) => document.fonts.load(`700 40px "${f}"`).catch(() => undefined)))).then(() => document.fonts.ready);
        }
      }
      kit = {
        W, H, fps: c.fps ?? 30, duration: c.duration ?? 10, palette: c.palette ?? { bg: '#08080a', ink: '#f2f0eb', accent: '#4c8dff' }, title: c.title ?? '', subtitle: c.subtitle ?? '',
        ctx, clamp, lerp, map, ease, bezier, spring, noise, rand, progress,
        bpm, beats: beatList(), beat, pulse, energy, cut,
        get clips() { return videos.map((v) => ({ duration: v.duration || 0, width: v.videoWidth, height: v.videoHeight })); },
        drawClip,
        get images() { return images.map((im) => ({ name: im.name, kind: im.kind, width: im.w, height: im.h })); },
        get logo() { const i = images.findIndex((im) => im.kind === 'logo'); return i >= 0 ? i : null; },
        get brand() { return brand; },
        drawImage, font, measure, fit, text, textBlock, letters, words, bg, gradient, camera, shake,
        layers, sky, mountains, cityline, character2d, glassCard, waveform, chartBars, hudFrame,
        cam3d, project3d, world3d, grid3d, starfield3d, orbitRings3d,
        katana, speedLines, aura, particles, flash, glitch, chromatic, grade, grain, vignette, letterbox, wipe, lightLeak,
      };
      failed = '';
      okSent = false;
      try {
        const helpers = { clamp, lerp, map, ease, bezier, spring, noise, rand, progress };
        const make = new Function('k', ...Object.keys(helpers), `return (function () { ${String(m.code ?? '')}\nreturn { setup: typeof setup === 'function' ? setup : null, render: typeof render === 'function' ? render : null }; })();`);
        const out = make(kit, ...Object.values(helpers));
        if (!out.render) throw new Error('The script must define function render(k, t, s).');
        scene = out;
        state = out.setup ? out.setup(kit) ?? {} : {};
      } catch (err) {
        scene = null;
        fail(err);
      }
    }
  });

  setInterval(() => post({ type: 'alive' }), 1000);
  post({ type: 'ready' });
  requestAnimationFrame(loop);
}
