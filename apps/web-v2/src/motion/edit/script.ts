import type { EditTimeline } from '@/motion/edit/timeline';

// The editor's renderer, kept as plain Motion Code so "Edit in Motion" opens a script the user can read and tweak.
const RENDERER = String.raw`
const SRC = EDIT.sources.map((s) => s.assetId);
const GRADE = {
  cold: 'contrast(1.18) saturate(0.82) brightness(0.96) hue-rotate(-6deg)',
  warm: 'contrast(1.12) saturate(1.15) sepia(0.12)',
  mono: 'grayscale(1) contrast(1.35)',
  neutral: 'contrast(1.1) saturate(1.05)',
};

function shotAt(t) {
  for (let i = EDIT.shots.length - 1; i >= 0; i--) if (t >= EDIT.shots[i].start) return EDIT.shots[i];
  return EDIT.shots[0];
}
function since(t, list) {
  let best = 99;
  for (const b of list) if (b <= t + 1e-6 && t - b < best) best = t - b;
  return best;
}
const ACCENTS = EDIT.accents.map((i) => EDIT.beats[i]);

function wrap(k, str, size, maxW) {
  const words = str.split(' ');
  if (words.length < 2 || k.measure(str, size, 400, EDIT.style.font, 0.02) <= maxW) return [str];
  let best = [str], bestW = Infinity;
  for (let i = 1; i < words.length; i++) {
    const a = words.slice(0, i).join(' '), b = words.slice(i).join(' ');
    const w = Math.max(k.measure(a, size, 400, EDIT.style.font, 0.02), k.measure(b, size, 400, EDIT.style.font, 0.02));
    if (w < bestW) { bestW = w; best = [a, b]; }
  }
  return best;
}
function layout(k, str, maxSize) {
  const maxW = k.W * 0.84;
  let size = maxSize, ls = wrap(k, str, size, maxW);
  const widest = () => Math.max(...ls.map((l) => k.measure(l, size, 400, EDIT.style.font, 0.02)));
  for (let i = 0; i < 60 && widest() > maxW; i++) { size *= 0.95; ls = wrap(k, str, size, maxW); }
  return { size, ls };
}

function title(k, item, t) {
  const local = t - item.start;
  const reveal = item.kind === 'reveal';
  const L = layout(k, item.text, reveal ? 250 : item.kind === 'hook' ? 220 : 170);
  const y0 = reveal ? k.H * 0.5 : item.kind === 'hook' ? k.H * 0.42 : k.H * 0.7;
  const inP = k.ease.snap(k.clamp(local / 0.2));
  const out = reveal ? 1 : k.clamp((item.end - t) / 0.1);
  const scale = reveal ? 0.7 + 0.3 * Math.min(1.05, k.spring(local, { stiffness: 260, damping: 16 })) : 0.86 + 0.14 * inP;
  const c = k.ctx;
  c.save();
  c.globalAlpha = k.clamp(local / 0.05) * out;
  c.translate(k.W / 2, y0 + (1 - inP) * (reveal ? 0 : 40));
  c.scale(scale, scale);
  c.shadowColor = 'rgba(0,0,0,0.8)';
  c.shadowBlur = L.size * 0.3;
  c.shadowOffsetY = L.size * 0.05;
  L.ls.forEach((ln, i) => {
    const y = (i - (L.ls.length - 1) / 2) * L.size * 1.02;
    k.text(ln, 0, y, { size: L.size, weight: 400, family: EDIT.style.font, tracking: 0.02, color: reveal ? EDIT.style.accent : EDIT.style.ink, glow: reveal ? 40 * Math.exp(-local / 0.6) : 0 });
  });
  c.restore();
}

function setup(k) {
  return {};
}

function render(k, t, s) {
  k.bg('#000');
  const shot = shotAt(t);
  const local = t - shot.start;
  const len = Math.max(0.2, shot.end - shot.start);
  const hit = Math.exp(-local / 0.16);
  const acc = since(t, ACCENTS);
  const kick = shot.fx === 'zoom' || shot.reveal ? 0.12 * hit : 0.03 * hit;
  const sh = shot.fx === 'shake' ? k.shake(t, 28 * hit, 16) : { x: 0, y: 0 };
  const push = 1 + 0.05 * (local / len) + kick + 0.025 * Math.exp(-acc / 0.12);
  const ok = k.drawClip(SRC.indexOf(shot.source), local, { from: shot.in, speed: shot.speed, scale: push, dx: sh.x, dy: sh.y, filter: GRADE[EDIT.style.grade] || GRADE.neutral });
  if (!ok) k.bg('#0b0b0d');
  k.vignette(0.55);
  if (shot.fx === 'flash' || shot.reveal) k.flash(0.85 * Math.exp(-local / 0.08));
  if (acc < 0.1) k.chromatic(10 * (1 - acc / 0.1));
  for (const item of EDIT.texts) if (t >= item.start && t < item.end + 1e-6) title(k, item, t);
  k.grain(0.16, t);
}
`;

/** The Motion Code script for a timeline: the edit itself as data, then the fixed renderer that plays it. */
export function timelineCode(tl: EditTimeline) {
  return `// HINA edit: change shots, trims or words in EDIT and the preview updates.\nconst EDIT = ${JSON.stringify(tl, null, 1)};\n${RENDERER}`;
}
