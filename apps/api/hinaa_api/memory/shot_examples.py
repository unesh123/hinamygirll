"""Persistent SQLite Shot Example Library (Golden Motion Vault) with scenario retrieval.

High-scoring verified motion-code shots (QA >= 8.5) are saved here and retrieved
as concrete few-shot references for future generations, compounding quality over time.

Note: Every seeded template is verified against the real `HFX` runtime API
(`HFX.spring(t, opts).x`, `HFX.kineticText`, `HFX.filmGrain`, `HFX.pop.*`) —
never hallucinated helpers or object-as-number spring bugs!
"""

from __future__ import annotations

import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from ..config import DATA_DIR

_LOCK = threading.Lock()
_SEED_VERSION = "v2_golden_8"
_SEEDED_VERSIONS: set[str] = set()

_SEED_EXAMPLES: list[dict[str, Any]] = [
    {
        "title": "High-Contrast Color-Inversion Commercial Ad (9:16)",
        "prompt": "vertical kinetic typography advertisement college brand launch promo reel fast hook obsidian crimson bone white cobalt",
        "aspect": "9:16",
        "duration": 15.0,
        "script_lang": "latin",
        "anim_type": "color-invert-slam",
        "energy": "high",
        "qa_score": 9.4,
        "tags": "ad advertisement commercial promo college brand launch kinetic typography 9:16 vertical fast hook color flip crimson cobalt white swiss after effects",
        "code": """function render(k, t, s) {
  const c = k.ctx, fx = window.HFX, bpm = 128, b = 60 / bpm;
  const beatIdx = Math.floor(t / b), beatAge = t - beatIdx * b;
  const hit = Math.exp(-10 * beatAge);
  const D = '"Arial Black", "Impact", "Segoe UI Black", sans-serif';
  const B = '"Segoe UI", "Liberation Sans", "Inter", sans-serif';
  const ease = (x) => 1 - Math.pow(1 - Math.max(0, Math.min(1, x)), 4);
  const spr = (dt) => fx ? fx.spring(Math.max(0, dt), { stiffness: 260, damping: 14, mass: 0.65, from: 0, to: 1 }).x : ease(dt / 0.25);

  c.save();
  c.scale(k.W / 720, k.H / 1280);

  const drawText = (txt, x, y, size, maxW, col, opts = {}) => {
    c.save();
    c.font = `${opts.body ? 800 : 900} ${size}px ${opts.body ? B : D}`;
    const w = Math.max(1, c.measureText(txt).width);
    const sx = Math.min(opts.stretch || 1, maxW / w);
    c.translate(x, y);
    c.scale(sx * (opts.sc || 1), opts.sc || 1);
    c.textAlign = opts.align || 'center';
    c.textBaseline = 'middle';
    if (opts.stroke) { c.lineWidth = opts.stroke; c.strokeStyle = col; c.strokeText(txt, 0, 0); }
    else { c.fillStyle = col; c.fillText(txt, 0, 0); }
    c.restore();
  };

  if (t < 2.34) {
    // Act 1: Obsidian hook + glowing diagonal crimson blade + marquee
    c.fillStyle = '#050914'; c.fillRect(0, 0, 720, 1280);
    c.save(); c.translate(360, 640); c.rotate(-0.22);
    c.fillStyle = '#E11D48'; c.shadowColor = '#E11D48'; c.shadowBlur = 40;
    c.fillRect(140 - beatAge * 25, -900, 78, 1800); c.restore();
    const p1 = spr(t), p2 = spr(t - b);
    drawText('FIRST', 360, 520 + (1 - p1) * 70, 168, 600, '#F4F1EA', { sc: 1 + hit * 0.03 });
    drawText('IT', 360, 690 + (1 - p2) * 70, 168, 340, '#F4F1EA', { sc: 1 + hit * 0.03 });
    drawText(k.subtitle || 'BUILT TO LEAD', 360, 990, 24, 580, '#F4F1EA', { body: true });
  } else if (t < 5.15) {
    // Act 2: Swiss bone-white editorial invert + crimson highlight bar
    c.fillStyle = '#F4F1EA'; c.fillRect(0, 0, 720, 1280);
    c.strokeStyle = 'rgba(7,11,24,0.08)'; c.lineWidth = 1;
    for (let x = 0; x <= 720; x += 60) { c.beginPath(); c.moveTo(x, 0); c.lineTo(x, 1280); c.stroke(); }
    for (let y = 0; y <= 1280; y += 60) { c.beginPath(); c.moveTo(0, y); c.lineTo(720, y); c.stroke(); }
    const p = spr(t - 2.34);
    drawText("NEPAL'S", 360, 480 + (1 - p) * 50, 132, 600, '#070B18');
    c.fillStyle = '#E11D48'; c.fillRect(66, 560, 588 * ease((t - 2.34) / 0.25), 146);
    drawText('FIRST IT', 360, 635, 118, 560, '#FFFFFF');
    drawText('COLLEGE', 360, 790, 132, 600, '#070B18');
  } else if (t < 9.37) {
    // Act 3: Full-bleed color-block rapid cuts + ghost index numerals
    const idx = Math.min(3, Math.floor((t - 5.15) / 1.055));
    const palettes = [
      ['#E11D48', '#FFFFFF', 'rgba(255,255,255,0.22)', '01', 'B.Sc. (Hons)', 'INFO TECH'],
      ['#070E24', '#F4F1EA', '#38BDF8', '02', 'CLOUD', 'ENGINEERING'],
      ['#F4F1EA', '#070B18', '#E11D48', '03', 'INTERNET', 'OF THINGS'],
      ['#060B18', '#F4F1EA', '#22D3EE', '04', 'COMPUTER', 'SCIENCE'],
    ];
    const [bg, fg, hi, num, a, bb] = palettes[idx];
    const lt = (t - 5.15) - idx * 1.055, p = spr(lt);
    c.fillStyle = bg; c.fillRect(0, 0, 720, 1280);
    drawText(num, 360, 430, 390, 640, hi, { stroke: idx % 2 === 1 ? 3 : 0 });
    drawText(a, 360, 650 + (1 - p) * 50, 118, 590, fg);
    drawText(bb, 360, 780 + (1 - p) * 65, 118, 590, fg);
  } else {
    // Act 4: Glowing crimson climax lockup + solid CTA button
    c.fillStyle = '#050914'; c.fillRect(0, 0, 720, 1280);
    const rg = c.createRadialGradient(360, 600, 30, 360, 600, 520);
    rg.addColorStop(0, 'rgba(225,29,72,0.52)'); rg.addColorStop(1, 'rgba(5,9,20,0)');
    c.fillStyle = rg; c.fillRect(0, 0, 720, 1280);
    const p = spr(t - 9.37);
    drawText('EVOLVE', 360, 520 + (1 - p) * 45, 154, 610, '#F4F1EA', { sc: 1 + hit * 0.025 });
    drawText('WITH LBEF', 360, 680 + (1 - p) * 55, 124, 600, '#F4F1EA');
    c.fillStyle = '#E11D48'; c.fillRect(190, 815, 340, 76);
    drawText('lbef.org ↗', 360, 853, 36, 300, '#FFFFFF', { body: true });
  }
  c.restore();
  if (fx && fx.filmGrain) fx.filmGrain(c, t, { fps: 24, fine: 0.05, coarse: 0.02 });
}""",
    },
    {
        "title": "Nepali Pop-Art Collage & Devanagari Sticker Reel (9:16)",
        "prompt": "colorful Nepali pop art collage music video reel Devanagari lyric मेरी कान्छी sunburst halftone Dhaka tapestry scalloped badge sticker",
        "aspect": "9:16",
        "duration": 14.8,
        "script_lang": "devanagari",
        "anim_type": "pop-art-collage",
        "energy": "high",
        "qa_score": 9.3,
        "tags": "nepali hindi devanagari pop art collage sunburst halftone dhaka border sticker میری kanchi music video lyric 9:16 colorful bright 60fps",
        "code": """function render(k, t, s) {
  const c = k.ctx, fx = window.HFX;
  const hit = Math.exp(-12 * ((t * 129.2 / 60) % 1) * (60 / 129.2));
  const sq = fx ? fx.pop.squashPop((t * 129.2 / 60) % 1 * (60 / 129.2), 280, 14) : { sx: 1, sy: 1, pos: 1 };
  c.save();
  c.scale(k.W / 540, k.H / 960);
  if (t < 4.9) {
    c.fillStyle = '#ece3af'; c.fillRect(0, 0, 540, 960);
    if (fx) {
      fx.pop.halftone(c, { x: 0, y: 0, w: 220, h: 260, step: 18, maxR: 6, color: 'rgba(229,9,69,0.55)', radial: true });
      fx.pop.heartStamp(c, { cx: 270, cy: 520, size: 220 + hit * 12, fill: '#f9b91e', border: '#ffffff', rot: -0.08 });
      fx.pop.stickerText(c, 'my', { x: 270, y: 515, font: '900 170px "Arial Black", "Syne", sans-serif', fill: '#e50945', stroke: '#ffffff', outer: '#1a0820', outlineW: 20, scale: 0.96 + hit * 0.06 });
    }
  } else if (t < 9.8) {
    if (fx) {
      fx.pop.sunburst(c, { cx: 270, cy: 480, rays: 24, colorA: '#ff2f7d', colorB: '#e50945', rot: t * 0.14, R: 900 });
      fx.pop.dhakaBorder(c, { y: 0, h: 66, W: 540, phase: t * 22 });
      fx.pop.dhakaBorder(c, { y: 894, h: 66, W: 540, phase: -t * 22 });
      fx.pop.echoSlamText(c, 'मेरी', (t - 4.9) % 1.8, { x: 270, y: 560, font: '900 178px "Noto Sans Devanagari", "Nirmala UI", sans-serif', fill: '#e50945', outlineW: 22, burstR: 150 });
    }
  } else {
    if (fx) {
      fx.pop.sunburst(c, { cx: 270, cy: 540, rays: 24, colorA: '#00a86b', colorB: '#067d52', rot: t * 0.22, R: 900 });
      fx.pop.halftone(c, { x: 0, y: 0, w: 540, h: 960, step: 22, maxR: 6, color: 'rgba(0,68,46,0.45)', radial: true });
      fx.pop.stickerText(c, 'मेरी', { x: 270, y: 245, font: '900 184px "Noto Sans Devanagari", "Nirmala UI", sans-serif', fill: '#ffffff', stroke: '#1a0820', outer: '#1a0820', outlineW: 16, extrude: 12, shadowX: 12, shadowY: 14, scale: 0.94 + sq.pos * 0.06 });
      fx.pop.scallopMedallion(c, { cx: 270, cy: 615, r: 175 + hit * 8, lobes: 20, outerColor: '#f9b91e', innerColor: '#0d1b8a', rot: t * 0.08 });
      fx.pop.halftone(c, { x: 110, y: 455, w: 320, h: 320, step: 16, maxR: 4.5, color: '#1f56ff', radial: false });
    }
  }
  c.restore();
}""",
    },
    {
        "title": "Devanagari Beat-Synced Lyric Reveal (9:16 HFX)",
        "prompt": "vertical Nepali Hindi song kinetic typography lyric reveal cinematic warm halation glow grain cluster rise",
        "aspect": "9:16",
        "duration": 8.0,
        "script_lang": "devanagari",
        "anim_type": "cluster-rise",
        "energy": "high",
        "qa_score": 9.1,
        "tags": "devanagari nepali hindi lyric kinetic typography 9:16 vertical hfx spring halation cinematic",
        "code": """function render(k, t, s) {
  const { W, H } = k, ctx = k.ctx, fx = window.HFX;
  const bgGrad = ctx.createLinearGradient(0, 0, W * 0.4, H);
  bgGrad.addColorStop(0, '#0D1021');
  bgGrad.addColorStop(0.55, '#1D1433');
  bgGrad.addColorStop(1, '#2D1426');
  ctx.fillStyle = bgGrad;
  ctx.fillRect(0, 0, W, H);
  const pulse = fx ? fx.beatPulse(t, 92, 0.22) : 0;
  ctx.save();
  const halo = ctx.createRadialGradient(W * 0.5, H * 0.42, 40, W * 0.5, H * 0.42, W * 0.65);
  halo.addColorStop(0, `rgba(255,122,89,${0.26 + pulse * 0.2})`);
  halo.addColorStop(1, 'rgba(255,122,89,0)');
  ctx.fillStyle = halo;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();
  if (fx) {
    fx.lightCone(ctx, t, { x: W * 0.5, y: 0, angle: Math.PI / 2, spread: 0.42, length: H * 0.9, color: [255, 216, 168], intensity: 0.2 });
    fx.kineticText(ctx, t, {
      id: 'hero', role: 'headline', text: k.title || 'बादलपारि उज्यालो',
      x: W * 0.5, y: H * 0.45, maxWidth: W * 0.8,
      font: '900 84px "Noto Sans Devanagari", "Nirmala UI", sans-serif',
      color: '#FFF7ED', stroke: { width: 6, color: 'rgba(13,16,33,0.72)' },
      unit: 'cluster', start: 0.15, dur: 0.55, stagger: 0.08, align: 'center',
    });
    fx.halation(ctx, { threshold: 0.72, strength: 0.26, tint: [255, 158, 122] });
    fx.filmGrain(ctx, t, { fps: 24, fine: 0.05, coarse: 0.02 });
    fx.vignette(ctx, { amount: 0.32 });
  }
}""",
    },
    {
        "title": "Editorial Swiss Brand Launch Film (16:9)",
        "prompt": "landscape 16:9 editorial launch film kinetic typography high contrast headline accent sweep minimal apple stripe style",
        "aspect": "16:9",
        "duration": 10.0,
        "script_lang": "latin",
        "anim_type": "word-rise",
        "energy": "medium",
        "qa_score": 9.0,
        "tags": "english editorial launch film title typography 16:9 landscape kinetic hfx contrast minimal apple stripe keynote",
        "code": """function render(k, t, s) {
  const { W, H } = k, ctx = k.ctx, fx = window.HFX;
  ctx.fillStyle = '#090A0F'; ctx.fillRect(0, 0, W, H);
  const p = fx ? fx.spring(Math.max(0, t - 0.1), { stiffness: 190, damping: 18 }).x : Math.min(1, t);
  const g = ctx.createRadialGradient(W * 0.78, H * 0.25, 20, W * 0.78, H * 0.25, W * 0.6);
  g.addColorStop(0, 'rgba(255,90,54,0.22)'); g.addColorStop(1, 'rgba(9,10,15,0)');
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  ctx.fillStyle = k.palette.accent || '#FF5A36';
  ctx.fillRect(W * 0.09, H * 0.32, Math.max(10, W * 0.14 * Math.min(1, p)), 7);
  if (fx) {
    fx.kineticText(ctx, t, {
      id: 'main', role: 'headline', text: k.title || 'Built in motion.',
      x: W * 0.09, y: H * 0.48, maxWidth: W * 0.82,
      font: '900 108px "Arial Black", "Inter", sans-serif',
      color: '#F5F3EE', unit: 'word', start: 0.18, dur: 0.55, stagger: 0.09, align: 'left',
    });
    fx.kineticText(ctx, t, {
      id: 'sub', role: 'caption', text: k.subtitle || 'Precision engineering for modern teams.',
      x: W * 0.09, y: H * 0.66, maxWidth: W * 0.68,
      font: '600 34px "Segoe UI", "Inter", sans-serif',
      color: 'rgba(245,243,238,0.72)', unit: 'line', start: 0.55, dur: 0.6, align: 'left',
    });
    fx.filmGrain(ctx, t, { fps: 24, fine: 0.04, coarse: 0.02 });
    fx.vignette(ctx, { amount: 0.25 });
  }
}""",
    },
    {
        "title": "3D Orbital Core & Telemetry Showcase (16:9)",
        "prompt": "3D futuristic tech product showcase crystal core orbiting torus rings perspective grid dark cyan",
        "aspect": "16:9",
        "duration": 10.0,
        "script_lang": "latin",
        "anim_type": "3d-orbit",
        "energy": "medium",
        "qa_score": 9.1,
        "tags": "3d tech core product showcase futuristic architecture orbital grid cyan dark 16:9",
        "code": """function render(k, t, s) {
  const hit = k.pulse(t, 0.24);
  k.sky(t, { preset: 'cyber', sun: false, stars: 0.85, clouds: 0.1 });
  const a = t * 0.45, dist = 6.2 - Math.sin(t * 0.4) * 0.5;
  const cam = k.cam3d({ pos: [Math.sin(a) * dist, 1.45, Math.cos(a) * dist], target: [0, 0.1, 0], fov: 50, fog: 0.04, fogColor: '#060914' });
  k.starfield3d(cam, t, { count: 160, speed: 3.0, spread: 14, trails: true, color: '#93c5fd' });
  k.grid3d(cam, { y: -2.0, size: 14, cells: 18, scrollZ: t * 2.1, color: '#38bdf8', alpha: 0.3 });
  k.world3d(cam, (w) => {
    w.prism({ pos: [0, Math.sin(t * 1.6) * 0.14, 0], rot: [0.15, t * 0.85, 0], radius: 1.0 + hit * 0.1, height: 2.3, sides: 6, pointed: true, color: '#38bdf8', emissive: 0.28 + hit * 0.2, glow: 20 });
    w.torus({ pos: [0, 0, 0], rot: [0.9 + t * 0.5, t * 0.35, 0.25], R: 1.85, r: 0.1, segs: 26, tubeSegs: 10, color: '#f43f5e', emissive: 0.3 });
  });
  k.orbitRings3d(cam, t, { rings: 2, radius: 2.3, color: '#38bdf8', alpha: 0.45 });
  k.text(k.title || 'NEXT-GEN CORE', k.W * 0.5, k.H * 0.14, { size: 54, weight: 900, family: 'Arial Black', color: '#f8fafc', align: 'center' });
  k.vignette(0.28);
}""",
    },
    {
        "title": "SaaS Product Metrics & Glass UI Promo (16:9)",
        "prompt": "saas dashboard startup app metrics bar chart growth glassmorphism UI motion graphics promo",
        "aspect": "16:9",
        "duration": 10.0,
        "script_lang": "latin",
        "anim_type": "ui-motion",
        "energy": "medium",
        "qa_score": 8.9,
        "tags": "saas dashboard startup app metrics chart ui glass card motion graphics 16:9 analytics promo",
        "code": """function render(k, t, s) {
  const { W, H } = k, fx = window.HFX;
  k.bg('#070b14');
  k.glassCard(W * 0.08, H * 0.16, W * 0.38, H * 0.66, {
    tag: 'LIVE REVENUE', title: 'Monthly Growth', value: '+148%',
    subtitle: 'Verified Q4 throughput', progress: Math.min(1, t / 3.2),
    accent: '#38bdf8', glow: 18,
  });
  k.chartBars(t, W * 0.51, H * 0.22, W * 0.41, H * 0.52, {
    values: [28, 42, 55, 71, 89, 100], labels: ['M1', 'M2', 'M3', 'M4', 'M5', 'M6'],
    start: 0.25, dur: 0.9, accent: '#22c55e',
  });
  k.waveform(t, W * 0.51, H * 0.78, W * 0.41, H * 0.09, { bars: 36, color: '#38bdf8', mirror: true, alpha: 0.7 });
  if (fx && fx.filmGrain) fx.filmGrain(k.ctx, t, { fps: 24, fine: 0.035, coarse: 0.015 });
}""",
    },
    {
        "title": "Bass-Drop Kinetic Slam & Whip-Pan Bumper (9:16)",
        "prompt": "high energy streetwear music drop bumper whip pan zoom through echo slam chromatic ticks vertical tiktok reel",
        "aspect": "9:16",
        "duration": 8.0,
        "script_lang": "latin",
        "anim_type": "whip-slam",
        "energy": "high",
        "qa_score": 9.2,
        "tags": "streetwear hype music drop bass bumper whip pan zoom through echo slam tiktok reel shorts 9:16",
        "code": """function render(k, t, s) {
  const c = k.ctx, fx = window.HFX;
  if (!fx) { k.bg('#08080c'); return; }
  fx.sequence(c, t, [
    {
      id: 's1', start: 0, end: 2.6, out: { type: 'whipPan', durSec: 0.24, direction: 'left' },
      draw: (g, tl) => {
        g.fillStyle = '#09090b'; g.fillRect(0, 0, k.W, k.H);
        fx.pop.echoSlamText(g, 'DROP', tl, { x: k.W / 2, y: k.H / 2, font: '900 180px "Arial Black", sans-serif', fill: '#facc15', outlineW: 16, burstR: 150 });
      },
    },
    {
      id: 's2', start: 2.6, end: 5.2, out: { type: 'zoomThrough', durSec: 0.26, depth: 2.2 },
      draw: (g, tl) => {
        g.fillStyle = '#e11d48'; g.fillRect(0, 0, k.W, k.H);
        fx.pop.echoSlamText(g, 'NOW', tl, { x: k.W / 2, y: k.H / 2, font: '900 190px "Arial Black", sans-serif', fill: '#ffffff', outlineW: 18, burstR: 160 });
      },
    },
    {
      id: 's3', start: 5.2, end: 8.0,
      draw: (g, tl) => {
        g.fillStyle = '#f8fafc'; g.fillRect(0, 0, k.W, k.H);
        fx.pop.stickerText(g, k.title || 'LIVE 60FPS', { x: k.W / 2, y: k.H / 2, font: '900 104px "Arial Black", sans-serif', fill: '#09090b', stroke: '#ffffff', outer: '#e11d48', extrude: 8, shadowX: 8, shadowY: 10 });
      },
    },
  ]);
  fx.filmGrain(c, t, { fps: 24, fine: 0.05, coarse: 0.02 });
}""",
    },
    {
        "title": "Minimalist Keynote Quote Card (1:1)",
        "prompt": "square 1:1 minimalist quote card keynote clean dark typography subtle glow calm breathing wipe reveal",
        "aspect": "1:1",
        "duration": 8.0,
        "script_lang": "latin",
        "anim_type": "editorial-wipe",
        "energy": "low",
        "qa_score": 8.9,
        "tags": "square 1:1 quote card minimalist keynote instagram clean typography wipe editorial",
        "code": """function render(k, t, s) {
  const { W, H } = k, c = k.ctx, fx = window.HFX;
  c.fillStyle = '#0c0d12'; c.fillRect(0, 0, W, H);
  const glow = c.createRadialGradient(W * 0.5, H * 0.5, 40, W * 0.5, H * 0.5, W * 0.65);
  glow.addColorStop(0, 'rgba(56,189,248,0.16)'); glow.addColorStop(1, 'rgba(12,13,18,0)');
  c.fillStyle = glow; c.fillRect(0, 0, W, H);
  c.strokeStyle = 'rgba(248,250,252,0.18)'; c.lineWidth = 2;
  c.strokeRect(W * 0.09, H * 0.09, W * 0.82, H * 0.82);
  if (fx) {
    fx.kineticText(c, t, {
      id: 'q', role: 'headline', text: k.title || 'Simplicity scales.',
      x: W * 0.5, y: H * 0.48, maxWidth: W * 0.72,
      font: '900 84px "Arial Black", "Inter", sans-serif',
      color: '#f8fafc', unit: 'wipe', start: 0.2, dur: 0.85, align: 'center',
    });
    fx.filmGrain(c, t, { fps: 24, fine: 0.04, coarse: 0.015 });
  }
}""",
    },
]


def _db_path() -> Path:
    return DATA_DIR / "shot_examples.db"


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS shot_examples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            prompt TEXT NOT NULL,
            aspect TEXT NOT NULL DEFAULT '9:16',
            duration REAL NOT NULL DEFAULT 10.0,
            script_lang TEXT NOT NULL DEFAULT 'mixed',
            anim_type TEXT NOT NULL DEFAULT 'kinetic',
            energy TEXT NOT NULL DEFAULT 'medium',
            qa_score REAL NOT NULL,
            tags TEXT NOT NULL DEFAULT '',
            code TEXT NOT NULL,
            created_at REAL NOT NULL,
            UNIQUE(title, code)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS shot_examples_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def _ensure_seeded(conn: sqlite3.Connection) -> None:
    if _SEED_VERSION in _SEEDED_VERSIONS:
        return
    row = conn.execute(
        "SELECT value FROM shot_examples_meta WHERE key = 'seed_version'"
    ).fetchone()
    if row and row["value"] == _SEED_VERSION:
        _SEEDED_VERSIONS.add(_SEED_VERSION)
        return

    # Remove legacy poisoned v1 seeds that referenced nonexistent `fx.drawKineticText` / `fx.grain`.
    conn.execute("DELETE FROM shot_examples WHERE code LIKE '%drawKineticText%' OR code LIKE '%fx.grain(%'")
    now = time.time()
    for ex in _SEED_EXAMPLES:
        conn.execute(
            "DELETE FROM shot_examples WHERE title = ?",
            (ex["title"],),
        )
        conn.execute(
            """
            INSERT INTO shot_examples
                (title, prompt, aspect, duration, script_lang, anim_type, energy, qa_score, tags, code, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ex["title"],
                ex["prompt"],
                ex["aspect"],
                ex["duration"],
                ex["script_lang"],
                ex["anim_type"],
                ex["energy"],
                ex["qa_score"],
                ex["tags"],
                ex["code"],
                now,
            ),
        )
    conn.execute(
        "INSERT OR REPLACE INTO shot_examples_meta (key, value) VALUES ('seed_version', ?)",
        (_SEED_VERSION,),
    )
    conn.commit()
    _SEEDED_VERSIONS.add(_SEED_VERSION)


def _detect_script_lang(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "devanagari"
    return "latin"


def save_shot_example(
    *,
    title: str,
    prompt: str,
    code: str,
    qa_score: float,
    aspect: str = "9:16",
    duration: float = 10.0,
    anim_type: str = "kinetic",
    energy: str = "medium",
    tags: str = "",
) -> dict[str, Any] | None:
    """Persist a verified high-scoring shot (qa_score >= 8.5)."""
    if qa_score < 8.5 or not code.strip() or "render" not in code:
        return None
    if len(code) > 40000:
        return None
    script_lang = _detect_script_lang(f"{title} {prompt} {code[:2000]}")
    auto_tags = f"{script_lang} {aspect} {anim_type} {energy} {tags}".strip().lower()
    with _LOCK:
        try:
            conn = _connect()
            try:
                _ensure_seeded(conn)
                cur = conn.execute(
                    """
                    INSERT OR REPLACE INTO shot_examples
                        (title, prompt, aspect, duration, script_lang, anim_type, energy, qa_score, tags, code, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        (title or "Untitled Shot")[:120],
                        (prompt or "")[:2000],
                        (aspect or "9:16")[:16],
                        float(duration or 10.0),
                        script_lang,
                        (anim_type or "kinetic")[:40],
                        (energy or "medium")[:24],
                        round(float(qa_score), 2),
                        auto_tags[:500],
                        code,
                        time.time(),
                    ),
                )
                conn.commit()
                return {"id": cur.lastrowid, "title": title[:120], "qaScore": round(float(qa_score), 2), "scriptLang": script_lang}
            finally:
                conn.close()
        except Exception:
            return None


def retrieve_shot_examples(
    query: str,
    *,
    aspect: str | None = None,
    k: int = 2,
) -> list[dict[str, Any]]:
    """Rank saved shots by keyword overlap, Devanagari/Latin match, aspect, and QA score."""
    if k <= 0:
        return []
    q = (query or "").lower()
    q_tokens = set(re.findall(r"[a-z0-9\u0900-\u097f]{2,}", q))
    want_devanagari = _detect_script_lang(query or "") == "devanagari" or any(
        w in q for w in ("nepali", "hindi", "devanagari", "lok geet", "lyric", "song", "kanchi", "dhaka")
    )
    want_pop = any(w in q for w in ("pop", "collage", "sticker", "sunburst", "halftone", "dhaka", "colorful", "bright"))
    with _LOCK:
        try:
            conn = _connect()
            try:
                _ensure_seeded(conn)
                rows = conn.execute(
                    "SELECT id, title, prompt, aspect, duration, script_lang, anim_type, energy, qa_score, tags, code FROM shot_examples ORDER BY qa_score DESC, created_at DESC LIMIT 80"
                ).fetchall()
            finally:
                conn.close()
        except Exception:
            return []

    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        item = dict(r)
        hay = f"{item['title']} {item['prompt']} {item['tags']} {item['anim_type']}".lower()
        tokens = set(re.findall(r"[a-z0-9\u0900-\u097f]{2,}", hay))
        overlap = len(q_tokens & tokens)
        score = float(item["qa_score"]) + overlap * 0.9
        if aspect and item["aspect"] == aspect:
            score += 1.4
        if want_devanagari and item["script_lang"] == "devanagari":
            score += 2.2
        if want_pop and "pop-art" in item["anim_type"]:
            score += 2.0
        scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:k]]


def format_examples_block(query: str, *, aspect: str | None = None, k: int = 2) -> str:
    hits = retrieve_shot_examples(query, aspect=aspect, k=k)
    if not hits:
        return ""
    blocks = [
        "\n\nGOLDEN VERIFIED SHOT EXAMPLES (study real HFX APIs — note `HFX.spring(t, opts).x` returns an object! — pacing, contrast & layout, then write fresh original code for this brief):"
    ]
    for i, ex in enumerate(hits, 1):
        blocks.append(
            f"### Example {i}: {ex['title']} ({ex['aspect']}, {ex['duration']:.0f}s, QA {ex['qa_score']}/10)\n"
            f"```js\n{str(ex['code'])[:4600]}\n```"
        )
    return "\n".join(blocks)


def list_shot_examples(limit: int = 30) -> list[dict[str, Any]]:
    with _LOCK:
        try:
            conn = _connect()
            try:
                _ensure_seeded(conn)
                rows = conn.execute(
                    "SELECT id, title, prompt, aspect, duration, script_lang, anim_type, energy, qa_score, tags, created_at FROM shot_examples ORDER BY qa_score DESC, created_at DESC LIMIT ?",
                    (max(1, min(100, int(limit))),),
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()
        except Exception:
            return []
