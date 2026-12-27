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
  const fam = (f?: string) => (f ? `"${f}", ${FONT}` : FONT);
  const font = (size: number, weight = 700, family?: string) => {
    ctx.font = `${weight} ${size}px ${fam(family)}`;
  };
  const measure = (str: string, size: number, weight = 700, family?: string, tracking = 0) => {
    font(size, weight, family);
    return ctx.measureText(str).width + tracking * size * Math.max(0, [...str].length - 1);
  };
  const fit = (str: string, maxW: number, weight = 700, family?: string, tracking = 0, maxSize = 400) => {
    const w = measure(str, 100, weight, family, tracking);
    return Math.min(maxSize, (maxW / Math.max(1, w)) * 100);
  };
  const glyphs = (str: string, x: number, size: number, weight: number, family: string | undefined, tracking: number, align: string) => {
    font(size, weight, family);
    const chars = [...str];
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
        drawImage, font, measure, fit, text, letters, words, bg, gradient, camera, shake,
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
