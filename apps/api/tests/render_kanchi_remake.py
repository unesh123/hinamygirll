"""Render a real 14.80s 1080x1920 100%-code Nepali Pop-Art remake of kanchi-mayalu-her.mp4.

Uses:
  - HINA's own headless_mp4.py + HFX.pop (pure Canvas 2D, ZERO image gen!)
  - The EXACT extracted reference song (audio.wav, 48kHz stereo, loudnorm -14 LUFS)
  - The 28 REAL librosa-measured beat timestamps (129.2 BPM)
  - Produces a real verified bt709 yuv420p +faststart MP4 AND side-by-side REF | RENDER contact sheet!
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hinaa_api.media.ref_compare import build_ref_compare
from hinaa_api.media.ship import moov_before_mdat
from hinaa_api.motion_code_mode.headless_mp4 import render_script_to_mp4_sync

REF_MP4 = Path(r"C:\Users\unesh\.gemini\antigravity\brain\9679e9c0-134e-472e-b43a-9b447ab8bd27\.user_uploaded\media_1798657062704_f7375ad5.mp4")
REF_AUDIO = Path(r"C:\Users\unesh\.gemini\antigravity\brain\9679e9c0-134e-472e-b43a-9b447ab8bd27\scratch\kanchi_ingest\kanchi-mayalu-her\audio.wav")
OUT_DIR = Path(r"C:\Users\unesh\.gemini\antigravity\brain\9679e9c0-134e-472e-b43a-9b447ab8bd27\scratch\kanchi_remake")
OUT_MP4 = OUT_DIR / "kanchi_mayalu_hina_remake.mp4"
OUT_SHEET = OUT_DIR / "kanchi_ref_vs_remake_sheet.png"

BEATS = [
    0.209, 0.743, 1.254, 1.695, 2.136, 2.624, 3.088, 3.506, 3.924, 4.412,
    4.899, 5.364, 5.805, 6.269, 6.734, 7.198, 7.663, 8.104, 8.568, 9.033,
    9.474, 9.938, 10.403, 10.844, 11.308, 11.749, 12.214, 12.678, 13.142, 13.606, 14.07, 14.53,
]

KANCHI_JS = r"""
const BEATS = [
  0.209, 0.743, 1.254, 1.695, 2.136, 2.624, 3.088, 3.506, 3.924, 4.412,
  4.899, 5.364, 5.805, 6.269, 6.734, 7.198, 7.663, 8.104, 8.568, 9.033,
  9.474, 9.938, 10.403, 10.844, 11.308, 11.749, 12.214, 12.678, 13.142, 13.606, 14.07, 14.53
];

function realBeatPulse(t) {
  let best = 0;
  for (let i = 0; i < BEATS.length; i++) {
    const dt = t - BEATS[i];
    if (dt >= 0 && dt < 0.48) {
      const p = Math.exp(-8.5 * dt);
      if (p > best) best = p;
    }
  }
  return best;
}

function drawHimalayas(ctx, W, H, t) {
  // Dramatic twilight mountain range
  const sky = ctx.createLinearGradient(0, 0, 0, H * 0.65);
  sky.addColorStop(0, '#1D3557');
  sky.addColorStop(0.55, '#457B9D');
  sky.addColorStop(1, '#F4A261');
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, W, H);

  const peaks = [
    { pts: [[0, 1260], [180, 920], [360, 1080], [560, 760], [790, 1040], [960, 880], [1080, 1120]], fill: '#E9F2FA' },
    { pts: [[0, 1380], [220, 1120], [440, 1260], [660, 1060], [880, 1210], [1080, 1140]], fill: '#2B4C7E' },
    { pts: [[0, 1520], [280, 1340], [580, 1460], [850, 1310], [1080, 1430]], fill: '#1B5E4A' },
  ];
  for (const pk of peaks) {
    ctx.beginPath();
    ctx.moveTo(0, H);
    for (const [x, y] of pk.pts) ctx.lineTo(x + Math.sin(t * 0.5) * 6, y);
    ctx.lineTo(W, H);
    ctx.closePath();
    ctx.fillStyle = pk.fill;
    ctx.fill();
  }
  // Pagoda temple silhouette
  ctx.save();
  ctx.translate(W * 0.80, H * 0.66);
  ctx.fillStyle = '#3B1829';
  for (let lv = 0; lv < 3; lv++) {
    const w = 130 - lv * 26, y = -lv * 52;
    ctx.beginPath();
    ctx.moveTo(-w, y); ctx.lineTo(-w * 0.65, y - 28); ctx.lineTo(w * 0.65, y - 28); ctx.lineTo(w, y);
    ctx.closePath(); ctx.fill();
    ctx.fillRect(-w * 0.42, y, w * 0.84, 30);
  }
  ctx.fillStyle = '#FDC42A';
  ctx.fillRect(-6, -196, 12, 42);
  ctx.restore();
}

function drawFloatingPetals(ctx, W, H, t, count) {
  const colors = ['#FDC42A', '#FF6B00', '#E11D48', '#FF99C8'];
  for (let i = 0; i < count; i++) {
    const seed = HFX.hash1(i * 19.3);
    const x = (seed * W + Math.sin(t * 1.6 + i) * 58 + W) % W;
    const y = ((HFX.hash1(i * 7.1) * H + t * (140 + seed * 110)) % (H + 120)) - 60;
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(t * (1.2 + seed * 2) + i);
    ctx.fillStyle = colors[i % colors.length];
    ctx.globalAlpha = 0.82;
    ctx.beginPath();
    ctx.ellipse(0, 0, 14 + seed * 10, 7 + seed * 5, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }
}

function render(k, t) {
  const { W, H, ctx } = k;
  const pop = HFX.pop;
  const beat = realBeatPulse(t);
  const blink = (t % 3.1) > 2.97;
  const tilt = Math.sin(t * 3.8) * 0.055;
  const devaFont = (sz) => `900 ${sz}px "Noto Sans Devanagari", "Nirmala UI", "Mangal", sans-serif`;
  const latFont = (sz) => `900 ${sz}px "Inter", "Arial Black", sans-serif`;

  const shots = [
    // SHOT 0: 0.00 - 1.55s — "ए कान्छी!" speech bubble on yellow sunburst
    {
      start: 0.0, end: 1.55,
      out: { type: 'whipPan', durSec: 0.22 },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.55, rays: 22, colorA: '#FFD028', colorB: '#FF9E00', rot: lt * 0.45 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 38, maxR: 10, color: 'rgba(206,14,59,0.16)', radial: true });
        pop.marigoldFlower(g, { cx: 110, cy: 1320, r: 95, color: '#CE0E3B', rot: lt * 0.5 });
        pop.marigoldFlower(g, { cx: 970, cy: 290, r: 82, color: '#FF6B00', rot: -lt * 0.6 });
        const bPop = HFX.springMotion(lt - 0.06, 220, 13);
        g.save();
        g.translate(W * 0.5, H * 0.30);
        g.scale(0.65 + 0.35 * Math.min(1.18, bPop.pos) + beat * 0.04, 0.65 + 0.35 * Math.min(1.18, bPop.pos) + beat * 0.04);
        pop.speechBubble(g, { cx: 0, cy: 0, w: 690, h: 360, fill: '#E11D48', border: '#FFFFFF', rot: -0.045 });
        pop.stickerText(g, 'ए', { x: -210, y: -78, font: devaFont(118), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 16, rot: -0.05 });
        pop.stickerText(g, 'कान्छी!', { x: 18, y: 52, font: devaFont(156), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 18, rot: -0.04 });
        g.restore();
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.78, scale: 1.52, beat, tilt, blink });
        drawFloatingPetals(g, W, H, t, 14);
        pop.dhakaBorder(g, { y: 0, h: 52, W });
        pop.dhakaBorder(g, { y: H - 52, h: 52, W });
      },
    },
    // SHOT 1: 1.55 - 2.90s — "want to my" golden heart stamp + purple diamond
    {
      start: 1.55, end: 2.90,
      out: { type: 'zoomThrough', durSec: 0.24, flash: 0.35, flashColor: '#FFF3B0' },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.52, rays: 18, colorA: '#FFF3D1', colorB: '#FDC42A', rot: -lt * 0.5 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 11, color: 'rgba(134,49,137,0.18)', radial: true });
        // Spinning purple diamond "to"
        const sp = HFX.springMotion(lt, 240, 14);
        g.save();
        g.translate(W * 0.24, H * 0.28);
        g.rotate(0.68 + lt * 0.22);
        const ds = 185 * (0.7 + 0.3 * Math.min(1.1, sp.pos));
        g.fillStyle = '#FFFFFF'; g.beginPath(); g.roundRect(-ds/2 - 14, -ds/2 - 14, ds + 28, ds + 28, 28); g.fill();
        g.fillStyle = '#7C3AED'; g.beginPath(); g.roundRect(-ds/2, -ds/2, ds, ds, 22); g.fill();
        g.rotate(-0.68 - lt * 0.22);
        pop.stickerText(g, 'to', { x: 0, y: 4, font: latFont(86), fill: '#FFFFFF', stroke: '#3B0764', outer: '#1C1427', outlineW: 12 });
        g.restore();
        // Blue cloud badge "want"
        g.save(); g.translate(W * 0.72, H * 0.22); g.rotate(0.08);
        pop.stickerText(g, 'want', { x: 0, y: 0, font: latFont(122), fill: '#FFFFFF', stroke: '#1D4ED8', outer: '#0F172A', outlineW: 26, scale: 1 + beat * 0.08 });
        g.restore();
        // Hero Golden Heart Stamp with "my"
        const hp = HFX.springMotion(lt - 0.16, 200, 11);
        const hs = 365 * (0.65 + 0.35 * Math.min(1.18, hp.pos)) * (1 + beat * 0.06);
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.49, scale: 1.02, beat, tilt: -tilt, blink, crown: false });
        pop.heartStamp(g, { cx: W * 0.5, cy: H * 0.76, size: hs, fill: '#FDC42A', border: '#FFFFFF', rot: -0.04 + beat * 0.04 });
        pop.stickerText(g, 'my', { x: W * 0.5, y: H * 0.73, font: latFont(148), fill: '#CE0E3B', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 22, scale: 1 + beat * 0.08 });
        drawFloatingPetals(g, W, H, t, 12);
      },
    },
    // SHOT 2: 2.90 - 4.23s — "DARLING / LOVE" Himalayas + Floral Crown
    {
      start: 2.90, end: 4.23,
      out: { type: 'whipPan', durSec: 0.20 },
      draw: (g, lt) => {
        drawHimalayas(g, W, H, t);
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 42, maxR: 8, color: 'rgba(255,255,255,0.10)', radial: true });
        const second = lt > 0.66;
        // Big floral halo behind girl
        for (let i = 0; i < 8; i++) {
          const a = (i / 8) * Math.PI * 2 + t * 0.35;
          pop.marigoldFlower(g, { cx: W * 0.5 + Math.cos(a) * 285, cy: H * 0.40 + Math.sin(a) * 220, r: 78 + beat * 12, color: i % 2 ? '#CE0E3B' : '#FF8C00', rot: a });
        }
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.45, scale: 1.38, beat, tilt, blink, crown: true });
        // Sticker Banner
        const label = second ? 'LOVE' : 'DARLING';
        const bgCol = second ? '#1B4DFF' : '#7C3AED';
        g.save();
        g.translate(W * 0.5, H * 0.77);
        g.rotate(second ? -0.02 : 0.025);
        g.scale(1 + beat * 0.07, 1 + beat * 0.07);
        g.fillStyle = '#FFFFFF'; g.beginPath(); g.roundRect(-410, -118, 820, 236, 44); g.fill();
        g.fillStyle = bgCol; g.beginPath(); g.roundRect(-392, -100, 784, 200, 34); g.fill();
        pop.stickerText(g, label, { x: 0, y: 6, font: latFont(second ? 168 : 138), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 16 });
        g.restore();
        pop.dhakaBorder(g, { y: 0, h: 48, W });
        pop.dhakaBorder(g, { y: H - 48, h: 48, W });
      },
    },
    // SHOT 3: 4.23 - 5.80s — Cream paper halftone burst + Dhaka + "are"
    {
      start: 4.23, end: 5.80,
      out: { type: 'flash', durSec: 0.16, flashColor: '#FFD028' },
      draw: (g, lt) => {
        g.fillStyle = '#F2ECE0'; g.fillRect(0, 0, W, H);
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 30, maxR: 13, color: 'rgba(206,14,59,0.28)', radial: true });
        // Explosive comic speed rays
        g.save(); g.translate(W * 0.5, H * 0.48);
        for (let i = 0; i < 24; i++) {
          const a = (i / 24) * Math.PI * 2 + lt * 0.3;
          g.strokeStyle = i % 2 ? '#1C1427' : '#CE0E3B';
          g.lineWidth = i % 3 === 0 ? 12 : 6;
          g.beginPath(); g.moveTo(Math.cos(a) * 280, Math.sin(a) * 280); g.lineTo(Math.cos(a) * (760 + beat * 90), Math.sin(a) * (760 + beat * 90)); g.stroke();
        }
        g.restore();
        // Echo stack behind main word
        const p = HFX.springMotion(lt, 240, 12);
        const s = 0.8 + 0.25 * Math.min(1.15, p.pos) + beat * 0.09;
        for (let e = 3; e >= 1; e--) {
          g.save(); g.translate(W * 0.5, H * 0.48 + e * 68);
          g.font = latFont(210); g.textAlign = 'center'; g.textBaseline = 'middle';
          g.lineWidth = 8; g.strokeStyle = e % 2 ? '#1B4DFF' : '#CE0E3B';
          g.globalAlpha = 0.35 - e * 0.06;
          g.strokeText('ARE', 0, 0);
          g.restore();
        }
        pop.stickerText(g, 'are', { x: W * 0.5, y: H * 0.48, font: latFont(240), fill: '#1B4DFF', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 32, scale: s, rot: -0.04 });
        pop.dhakaBorder(g, { y: 0, h: 66, W });
        pop.dhakaBorder(g, { y: H - 66, h: 66, W });
      },
    },
    // SHOT 4: 5.80 - 7.58s — Golden sunburst + repeating grid + "कान्छी माया"
    {
      start: 5.80, end: 7.58,
      out: { type: 'whipPan', durSec: 0.22 },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.65, rays: 24, colorA: '#FFD028', colorB: '#F59E0B', rot: lt * 0.55 });
        // Stacked hollow blue wireframe wall (matching frame 8-9!)
        g.save();
        g.fillStyle = '#1B4DFF'; g.fillRect(0, 0, W, H * 0.34);
        pop.halftone(g, { x: 0, y: 0, w: W, h: H * 0.34, step: 24, maxR: 8, color: 'rgba(255,255,255,0.22)' });
        g.font = devaFont(156); g.textAlign = 'center'; g.textBaseline = 'middle';
        g.lineWidth = 5; g.strokeStyle = 'rgba(255,255,255,0.55)';
        for (let row = 0; row < 3; row++) {
          g.strokeText('कान्छी', W * 0.5 + ((row % 2 ? -1 : 1) * lt * 70), 95 + row * 125);
        }
        g.restore();
        const showMaya = lt > 0.72;
        pop.dhakaBorder(g, { y: H * 0.33, h: 50, W });
        pop.stickerText(g, 'कान्छी', {
          x: W * 0.5, y: H * 0.53, font: devaFont(198),
          fill: '#CE0E3B', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 30,
          scale: 1 + beat * 0.09, rot: -0.025,
        });
        if (showMaya) {
          const mp = HFX.springMotion(lt - 0.72, 230, 11);
          pop.stickerText(g, 'माया', {
            x: W * 0.5, y: H * 0.72, font: devaFont(212),
            fill: '#1C1427', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 28,
            scale: 0.5 + 0.55 * Math.min(1.18, mp.pos) + beat * 0.08, rot: 0.03,
          });
        }
        drawFloatingPetals(g, W, H, t, 18);
        pop.dhakaBorder(g, { y: H - 56, h: 56, W });
      },
    },
    // SHOT 5: 7.58 - 9.20s — Crimson Dhaka sunburst + yellow banner "नेपालीमा!"
    {
      start: 7.58, end: 9.20,
      out: { type: 'maskWipe', durSec: 0.24, angleDeg: -14, edgeColor: '#FDC42A', edgeWidth: 20 },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.45, rays: 20, colorA: '#B91C1C', colorB: '#501A30', rot: -lt * 0.35 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 10, color: 'rgba(253,196,42,0.18)', radial: true });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.42, scale: 1.48, beat, tilt, blink, crown: false });
        // Angled bright yellow Dhaka banner
        const bp = HFX.springMotion(lt - 0.08, 220, 12);
        g.save();
        g.translate(W * 0.5, H * 0.73);
        g.rotate(-0.08);
        g.scale(0.6 + 0.42 * Math.min(1.15, bp.pos) + beat * 0.06, 0.6 + 0.42 * Math.min(1.15, bp.pos) + beat * 0.06);
        g.fillStyle = '#1C1427'; g.fillRect(-470, -104, 960, 232);
        g.fillStyle = '#FDC42A'; g.fillRect(-480, -116, 960, 232);
        g.strokeStyle = '#CE0E3B'; g.lineWidth = 14; g.strokeRect(-480, -116, 960, 232);
        pop.stickerText(g, 'नेपालीमा!', { x: 0, y: 6, font: devaFont(156), fill: '#CE0E3B', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 16 });
        g.restore();
        pop.dhakaBorder(g, { y: 0, h: 58, W });
        pop.dhakaBorder(g, { y: H - 58, h: 58, W });
      },
    },
    // SHOT 6: 9.20 - 10.65s — Split-panel "हुन्छु / मेरी" (matching frame 11!)
    {
      start: 9.20, end: 10.65,
      out: { type: 'whipPan', durSec: 0.22 },
      draw: (g, lt) => {
        // Left electric blue halftone + stacked yellow "हुन्छु"
        g.fillStyle = '#1B4DFF'; g.fillRect(0, 0, W * 0.44, H);
        pop.halftone(g, { x: 0, y: 0, w: W * 0.44, h: H, step: 26, maxR: 8, color: 'rgba(255,255,255,0.22)' });
        g.save();
        for (let r = 0; r < 6; r++) {
          const yy = 220 + r * 265 + ((lt * 120) % 265) - 100;
          pop.stickerText(g, 'हुन्छु', { x: W * 0.22, y: yy, font: devaFont(118), fill: '#FDC42A', stroke: '#1C1427', outer: '#1C1427', outlineW: 16, rot: -0.06 });
        }
        g.restore();
        // Right hot-pink concentric hearts
        g.fillStyle = '#E8367A'; g.fillRect(W * 0.44, 0, W * 0.56, H);
        for (let c = 4; c >= 1; c--) {
          pop.heartStamp(g, { cx: W * 0.72, cy: H * 0.48, size: 150 * c + beat * 28, fill: c % 2 ? '#FF75A0' : '#BE185D', border: 'rgba(255,255,255,0.3)' });
        }
        pop.nepaliGirlAvatar(g, { cx: W * 0.72, cy: H * 0.46, scale: 1.15, beat, tilt: -tilt, blink, crown: false });
        pop.stickerText(g, 'मेरी', { x: W * 0.70, y: H * 0.74, font: devaFont(196), fill: '#CE0E3B', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 30, scale: 1 + beat * 0.08 });
        pop.dhakaBorder(g, { y: 0, h: 52, W });
        pop.dhakaBorder(g, { y: H - 52, h: 52, W });
      },
    },
    // SHOT 7: 10.65 - 12.50s — Floral Heart "प्यारी तिमीलाई माया"
    {
      start: 10.65, end: 12.50,
      out: { type: 'zoomThrough', durSec: 0.22, flash: 0.30, flashColor: '#FFFFFF' },
      draw: (g, lt) => {
        drawHimalayas(g, W, H, t);
        // Giant golden heart background
        pop.heartStamp(g, { cx: W * 0.5, cy: H * 0.68, size: 460 + beat * 24, fill: '#FDC42A', border: '#FFFFFF', rot: 0.02 });
        for (let i = 0; i < 6; i++) {
          const a = (i / 6) * Math.PI * 2 + lt * 0.4;
          pop.marigoldFlower(g, { cx: W * 0.5 + Math.cos(a) * 380, cy: H * 0.30 + Math.sin(a) * 180, r: 74, color: i % 2 ? '#FF6B00' : '#CE0E3B', rot: a });
        }
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.34, scale: 1.25, beat, tilt, blink, crown: true });
        const step = lt < 0.55 ? 0 : (lt < 1.15 ? 1 : 2);
        pop.stickerText(g, 'प्यारी', { x: W * 0.5, y: H * 0.58, font: devaFont(170), fill: '#CE0E3B', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 26, scale: 1 + beat * 0.07 });
        if (step >= 1) {
          pop.stickerText(g, 'तिमीलाई', { x: W * 0.5, y: H * 0.72, font: devaFont(156), fill: '#501A30', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 24, scale: 1 + beat * 0.07 });
        }
        if (step >= 2) {
          pop.stickerText(g, 'माया', { x: W * 0.5, y: H * 0.85, font: devaFont(188), fill: '#1B4DFF', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 28, scale: 1 + beat * 0.1 });
        }
        drawFloatingPetals(g, W, H, t, 18);
      },
    },
    // SHOT 8: 12.50 - 13.70s — Scalloped Medallion "मेरी" (crimson -> orange beat flip!)
    {
      start: 12.50, end: 13.70,
      out: { type: 'flash', durSec: 0.16, flashColor: '#FDC42A' },
      draw: (g, lt) => {
        const flip = lt > 0.60;
        pop.sunburst(g, {
          cx: W * 0.5, cy: H * 0.63, rays: 24,
          colorA: flip ? '#FF6B00' : '#E11D48',
          colorB: flip ? '#D9480F' : '#9F1239',
          rot: lt * 0.6,
        });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 9, color: 'rgba(255,255,255,0.16)', radial: true });
        pop.scallopMedallion(g, { cx: W * 0.5, cy: H * 0.64, r: 345 + beat * 18, lobes: 18, outerColor: '#FDC42A', innerColor: '#1B4DFF', rot: lt * 0.28 });
        pop.halftone(g, { x: W * 0.22, y: H * 0.44, w: W * 0.56, h: H * 0.40, step: 24, maxR: 7, color: 'rgba(255,255,255,0.22)' });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.65, scale: 1.24, beat, tilt: flip ? tilt : -tilt, blink, crown: false });
        pop.stickerText(g, 'मेरी', { x: W * 0.5, y: H * 0.24, font: devaFont(238), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 32, scale: 1 + beat * 0.10 });
        pop.dhakaBorder(g, { y: 0, h: 48, W });
      },
    },
    // SHOT 9: 13.70 - 14.80s — Grand Finale Sunburst "कान्छी माया"
    {
      start: 13.70, end: 14.80,
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.60, rays: 24, colorA: '#FDC42A', colorB: '#CE0E3B', rot: lt * 0.65 });
        pop.marigoldFlower(g, { cx: 140, cy: 170, r: 108, color: '#FF8C00', rot: lt * 0.7 });
        pop.marigoldFlower(g, { cx: 940, cy: 170, r: 108, color: '#FF8C00', rot: -lt * 0.7 });
        pop.scallopMedallion(g, { cx: W * 0.5, cy: H * 0.60, r: 350 + beat * 20, lobes: 18, outerColor: '#FDC42A', innerColor: '#501A30', rot: -lt * 0.35 });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.61, scale: 1.28, beat, tilt, blink: false, crown: true });
        pop.stickerText(g, 'कान्छी', { x: W * 0.5, y: H * 0.24, font: devaFont(212), fill: '#CE0E3B', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 32, scale: 1 + beat * 0.10 });
        pop.stickerText(g, 'माया', { x: W * 0.5, y: H * 0.87, font: devaFont(216), fill: '#1B4DFF', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 32, scale: 1 + beat * 0.10 });
        drawFloatingPetals(g, W, H, t, 26);
        pop.dhakaBorder(g, { y: H - 52, h: 52, W });
      },
    },
  ];

  HFX.sequence(ctx, t, shots);
  HFX.filmGrain(ctx, t, { amount: 0.025 });
}
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    receipt = render_script_to_mp4_sync(
        code=KANCHI_JS,
        out_path=OUT_MP4,
        width=1080,
        height=1920,
        fps=30,
        duration=14.8,
        title="कान्छी माया",
        subtitle="100% code Pop-Art remake synced to original 129.2 BPM song",
        palette={"bg": "#FDC42A", "ink": "#FFFFFF", "accent": "#CE0E3B"},
        bpm=129.2,
        audio_path=REF_AUDIO,
        beats_override=BEATS,
    )
    receipt["moov_before_mdat"] = moov_before_mdat(str(OUT_MP4))
    cmp_res = build_ref_compare(REF_MP4, OUT_MP4, out_sheet_png=OUT_SHEET, num_pairs=6)
    print(json.dumps({
        "STATUS": "KANCHI_REMAKE_OK",
        "receipt": receipt,
        "compare": {
            "sheetPng": cmp_res["sheetPng"],
            "avgSimilarity": cmp_res["avgSimilarity"],
            "deadFrames": cmp_res["deadFrames"],
        },
    }, indent=2))


if __name__ == "__main__":
    main()
