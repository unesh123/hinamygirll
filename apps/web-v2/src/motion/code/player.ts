import { hinaRuntime } from '@/motion/code/runtime';

const FONTS =
  'https://fonts.googleapis.com/css2?family=Anton&family=Bebas+Neue&family=Inter:wght@300..800&family=JetBrains+Mono:wght@400;600&family=Playfair+Display:ital,wght@0,500..900;1,500..900&family=Space+Grotesk:wght@300..700&family=Syne:wght@500..800&display=swap';

export const CODE_FONTS = ['Space Grotesk', 'Inter', 'Anton', 'Bebas Neue', 'Playfair Display', 'Syne', 'JetBrains Mono'];

// Scripts can draw, but never reach the network, storage, or the app around them.
const CSP = [
  "default-src 'none'",
  "script-src 'unsafe-inline' 'unsafe-eval'",
  "style-src 'unsafe-inline' https://fonts.googleapis.com",
  'font-src https://fonts.gstatic.com',
  'img-src blob: data:',
  'media-src blob:',
].join('; ');

export function playerDoc() {
  return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${CSP}">
<link rel="stylesheet" href="${FONTS}">
<style>html,body{margin:0;height:100%;background:transparent;overflow:hidden}body{display:flex;align-items:center;justify-content:center}
canvas{display:block;max-width:100%;max-height:100%;aspect-ratio:var(--ar,9/16);height:100%;object-fit:contain}</style></head>
<body><canvas id="c" width="720" height="1280"></canvas>
<svg width="0" height="0" style="position:absolute"><filter id="r"><feColorMatrix type="matrix" values="1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0"/></filter><filter id="b"><feColorMatrix type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0"/></filter></svg>
<script>(${hinaRuntime.toString()})();</script></body></html>`;
}

export const STARTER_CODE = `// HINA Code mode: render(k, t, s) draws one frame at time t (seconds).
// Coordinates are k.W x k.H. Upload music for real beats, or footage for beat-cut edits.
function setup(k) {
  return { words: (k.title || 'HINA').toUpperCase() };
}

function render(k, t, s) {
  const hit = k.pulse(t, 0.25);
  k.bg(k.gradient([k.palette.bg, '#11131a'], 90));

  if (k.clips.length) {
    const c = k.cut(t, k.clips.length, 2);
    k.drawClip(c.index, c.local, { scale: 1.06 + hit * 0.06 - c.progress * 0.04 });
    k.flash(Math.max(0, 1 - c.local / 0.12) * 0.5);
  }

  k.speedLines(t, { intensity: 0.35 + hit * 0.8, alpha: 0.35 });
  const sh = k.shake(t, 14 * hit);
  k.camera({ zoom: 1 + hit * 0.04, x: sh.x, y: sh.y }, () => {
    k.katana(s.words, t, { start: 0.25, angle: -16, glowColor: k.palette.accent });
    k.words(k.subtitle || 'INTELLIGENCE IN MOTION', t, { start: 1.1, stagger: 0.07, size: 46, weight: 500, y: k.H * 0.62, style: 'blur', tracking: 0.25, color: k.palette.accent });
  });

  k.particles(t, { count: 80, size: 3, alpha: 0.5, glow: 10 });
  k.chromatic(2 + hit * 8);
  k.grade({ contrast: 1.1, saturate: 1.08 });
  k.vignette(0.55);
  k.grain(0.28, t);
}
`;
