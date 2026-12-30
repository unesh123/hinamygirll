import { HINA_FX_SOURCE } from '@/motion/code/hinaFx';
import { hinaRuntime } from '@/motion/code/runtime';

const FONTS =
  'https://fonts.googleapis.com/css2?family=Anton&family=Bebas+Neue&family=Inter:wght@300..800&family=JetBrains+Mono:wght@400;600&family=Noto+Sans+Devanagari:wght@400;600;700;800;900&family=Playfair+Display:ital,wght@0,500..900;1,500..900&family=Space+Grotesk:wght@300..700&family=Syne:wght@500..800&display=swap';

export const CODE_FONTS = ['Space Grotesk', 'Inter', 'Noto Sans Devanagari', 'Anton', 'Bebas Neue', 'Playfair Display', 'Syne', 'JetBrains Mono'];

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
<script>${HINA_FX_SOURCE}</script>
<script>(${hinaRuntime.toString()})();</script></body></html>`;
}

export const STARTER_CODE = `// HINA 3D Core & Volumetric Motion Engine — render(k, t, s) is pure in t (seconds).
function setup(k) {
  const helixA = [];
  const helixB = [];
  for (let i = 0; i <= 36; i++) {
    const p = i / 36;
    const a = p * Math.PI * 4;
    const y = (p - 0.5) * 3.8;
    helixA.push([Math.cos(a) * 1.95, y, Math.sin(a) * 1.95]);
    helixB.push([Math.cos(a + Math.PI) * 1.95, y, Math.sin(a + Math.PI) * 1.95]);
  }
  return { title: (k.title || 'HINA CORE').toUpperCase(), helixA, helixB };
}

function render(k, t, s) {
  const hit = k.pulse(t, 0.24);
  k.sky(t, { preset: 'cyber', sun: false, stars: 0.9, clouds: 0.15 });

  const angle = t * 0.42;
  const dist = 6.6 - Math.sin(t * 0.35) * 0.7 - hit * 0.22;
  const cam = k.cam3d({
    pos: [Math.sin(angle) * dist, 1.55 + Math.sin(t * 0.5) * 0.65, Math.cos(angle) * dist],
    target: [0, 0.1, 0],
    fov: 50,
    fog: 0.038,
    fogColor: '#070914',
  });

  k.starfield3d(cam, t, { count: 180, speed: 3.2, spread: 14, trails: true, color: '#93c5fd' });
  k.grid3d(cam, { y: -2.05, size: 14, cells: 18, scrollZ: t * 2.4, color: k.palette.accent, alpha: 0.34 });

  k.world3d(cam, (w) => {
    // Central pointed 3D crystal core
    w.prism({
      pos: [0, Math.sin(t * 1.8) * 0.16, 0],
      rot: [Math.sin(t * 0.7) * 0.25, t * 0.95, Math.cos(t * 0.5) * 0.2],
      radius: 1.05 + hit * 0.12,
      height: 2.35,
      sides: 6,
      pointed: true,
      color: k.palette.accent,
      emissive: 0.28 + hit * 0.25,
      glow: 22,
    });
    // Gyroscopic 3D torus ring
    w.torus({
      pos: [0, 0, 0],
      rot: [0.85 + t * 0.55, t * 0.4, 0.3],
      R: 1.85,
      r: 0.11,
      segs: 28,
      tubeSegs: 10,
      color: '#38bdf8',
      emissive: 0.32,
    });
    // Orbiting voxel satellites
    for (let i = 0; i < 4; i++) {
      const a = t * 0.9 + (i * Math.PI) / 2;
      w.cube({
        pos: [Math.cos(a) * 2.85, Math.sin(t * 1.6 + i) * 0.55, Math.sin(a) * 2.85],
        rot: [t * 1.2 + i, t * 0.8, i],
        size: 0.44,
        color: i % 2 === 0 ? '#f8fafc' : k.palette.accent,
        emissive: 0.25,
      });
    }
    // 3D floating telemetry glass cards (billboarded inside safe vertical margins)
    w.card({
      pos: [-1.55, 1.35 + Math.sin(t * 1.3) * 0.12, 0.45],
      w: 1.75,
      h: 0.92,
      title: 'DEPTH ENGINE',
      value: '60 FPS',
      accent: '#38bdf8',
      glow: 14,
    });
    w.card({
      pos: [1.55, -1.05 + Math.cos(t * 1.3) * 0.12, 0.45],
      w: 1.75,
      h: 0.92,
      title: 'Z-SORT MESH',
      value: 'ACTIVE',
      accent: k.palette.accent,
      glow: 14,
    });
  });

  k.orbitRings3d(cam, t, { rings: 3, radius: 2.35, color: k.palette.accent, alpha: 0.55 });

  // Clean safe-margin typography & live audio spectrum
  const intro = k.progress(t, 0.1, 0.8, 'outExpo');
  k.text(s.title, k.W / 2, k.H * 0.16, {
    size: k.fit(s.title, k.W * 0.78, 800, 'Space Grotesk', 0.04, 108),
    weight: 800,
    tracking: 0.04,
    alpha: intro,
    glow: 24,
    glowColor: k.palette.accent,
  });
  k.waveform(t, k.W * 0.24, k.H * 0.83, k.W * 0.52, 46, { bars: 32, color: k.palette.accent, alpha: 0.85 });
  k.hudFrame(t, { label: 'HINA 3D STUDIO', alpha: 0.42 });

  k.chromatic(1.2 + hit * 4);
  k.grade({ contrast: 1.08, saturate: 1.1 });
  k.vignette(0.48);
  k.grain(0.2, t);
}
`;

export const STARTER_SCENES: { id: string; label: string; code: string }[] = [
  { id: '3d-core', label: '3D Core', code: STARTER_CODE },
  {
    id: '2d-world',
    label: '2.5D World',
    code: `// HINA 2.5D Multi-Plane Parallax & Articulated Character Engine
function setup(k) {
  return { headline: k.title || 'DAWN EXPEDITION' };
}

function render(k, t, s) {
  const camX = t * 135;
  k.sky(t, { preset: 'dawn', sunX: k.W * 0.62, sunY: k.H * 0.36, rays: true, clouds: 0.5 });

  k.layers({ x: Math.sin(t * 0.6) * 18, y: 0, zoom: 1 + Math.sin(t * 0.35) * 0.03 }, [
    {
      z: 0.35,
      draw: () => k.mountains(t, { camX: camX * 0.45, layers: 3, baseY: k.H * 0.72, height: k.H * 0.3, farColor: '#4a3b6b', nearColor: '#231f3d' }),
    },
    {
      z: 0.75,
      draw: () => k.mountains(t, { camX: camX * 0.85, layers: 2, baseY: k.H * 0.82, height: k.H * 0.18, farColor: '#1d2238', nearColor: '#0c1020' }),
    },
    {
      z: 1.0,
      draw: () => {
        const floorY = k.H * 0.81;
        k.ctx.fillStyle = '#090c18';
        k.ctx.fillRect(-120, floorY, k.W + 240, k.H - floorY + 120);
        k.character2d(k.W * 0.44, floorY + 8, Math.min(k.W, k.H) / 760, {
          t,
          action: 'run',
          style: 'anime',
          scarf: true,
          color: '#f97316',
          scarfColor: '#38bdf8',
        });
      },
    },
    {
      z: 1.32,
      alpha: 0.72,
      draw: () => k.particles(t, { count: 48, size: 4.5, speed: 50, color: '#ffdca8', glow: 12 }),
    },
  ]);

  k.textBlock(s.headline, k.W / 2, k.H * 0.16, {
    size: Math.round(Math.min(k.W, k.H) * 0.068),
    weight: 800,
    tracking: 0.03,
    plate: 'rgba(10,12,22,0.52)',
  });
  k.vignette(0.4);
  k.grain(0.18, t);
}
`,
  },
  {
    id: 'glass-ui',
    label: 'Glass UI',
    code: `// HINA Editorial Glass UI & Data Motion Showcase
function setup(k) {
  return { title: k.title || 'SYSTEM VELOCITY' };
}

function render(k, t, s) {
  k.sky(t, { preset: 'studio', sun: false, stars: 0.25, clouds: 0 });
  const enter = k.spring(t - 0.1, { stiffness: 180, damping: 15 });
  const cardW = Math.min(k.W * 0.82, 720);
  const cardX = (k.W - cardW) / 2;

  k.text(s.title, k.W / 2, k.H * 0.15, {
    size: k.fit(s.title, k.W * 0.8, 800, 'Space Grotesk', 0.02, 86),
    weight: 800,
    alpha: k.progress(t, 0, 0.6),
  });

  k.glassCard(cardX, k.H * 0.24 + (1 - enter) * 60, cardW, k.H * 0.25, {
    tag: 'REALTIME THROUGHPUT',
    title: 'Multi-Plane Frame Engine',
    value: (94 + Math.sin(t * 2) * 4.8).toFixed(1) + '%',
    progress: k.clamp(0.35 + t * 0.12, 0, 0.94),
    accent: k.palette.accent,
    alpha: k.clamp(enter),
  });

  k.glassCard(cardX, k.H * 0.53 + (1 - enter) * 90, cardW, k.H * 0.28, {
    tag: 'LATENCY DISTRIBUTION',
    title: 'Render Pipeline Telemetry',
    accent: '#38bdf8',
    alpha: k.clamp(k.progress(t, 0.2, 0.7)),
  });
  k.chartBars(t, cardX + cardW * 0.08, k.H * 0.64, cardW * 0.84, k.H * 0.12, {
    values: [0.38, 0.56, 0.71, 0.84, 0.96],
    labels: ['S1', 'S2', 'S3', 'S4', 'NOW'],
    start: 0.3,
    accent: '#38bdf8',
  });

  k.hudFrame(t, { label: 'UI MOTION SPEC', alpha: 0.35 });
  k.vignette(0.42);
  k.grain(0.16, t);
}
`,
  },
];
