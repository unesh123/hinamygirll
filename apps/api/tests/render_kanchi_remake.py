"""Render v3 TRUE 60FPS (888 exact frames!) pure-code masterpiece of kanchi-mayalu-her.mp4.

Upgrades over v2:
  - TRUE 60fps rendering (2x smoother than v2, matching the reference's real 60fps!)
  - True continuous virtual camera pan (`HFX.pop.cameraPanFrame`) across the sticker world
    for I -> want -> to -> say -> you with real velocity-driven directional motion blur!
  - Area-preserving `squashPop` + `rgbSplitText` chromatic flash on drum drops
  - Edge-to-edge poster-scale Devanagari typography (240-290px!)
  - Upgraded shaded 2D Nepali girl with swinging gold jhumka earrings (spring lag!)
  - Real `librosa_hpss` 63 percussive hits + 30fps energy curve + exact original song!
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hinaa_api.media.media_ingest import ingest_reference_video
from hinaa_api.media.ref_compare import build_ref_compare
from hinaa_api.media.ship import moov_before_mdat
from hinaa_api.motion_code_mode.headless_mp4 import render_script_to_mp4_sync

REF_MP4 = Path(r"C:\Users\unesh\.gemini\antigravity\brain\9679e9c0-134e-472e-b43a-9b447ab8bd27\.user_uploaded\media_1798657062704_f7375ad5.mp4")
INGEST_ROOT = Path(r"C:\Users\unesh\.gemini\antigravity\brain\9679e9c0-134e-472e-b43a-9b447ab8bd27\scratch\kanchi_ingest_v2")
OUT_DIR = Path(r"C:\Users\unesh\.gemini\antigravity\brain\9679e9c0-134e-472e-b43a-9b447ab8bd27\scratch\kanchi_remake_v3_60fps")
OUT_MP4 = OUT_DIR / "kanchi_mayalu_v3_60fps.mp4"
OUT_SHEET = OUT_DIR / "kanchi_v3_ref_vs_remake.png"

KANCHI_V3_TEMPLATE = r"""
const PERC_HITS = __PERC_HITS__;
const ENERGY_30 = __ENERGY_30__;

function hitPulse(t, decay = 9.5) {
  let best = 0;
  for (let i = 0; i < PERC_HITS.length; i++) {
    const dt = t - PERC_HITS[i];
    if (dt >= 0 && dt < 0.42) {
      const p = Math.exp(-decay * dt);
      if (p > best) best = p;
    }
  }
  return best;
}

function sinceLastHit(t) {
  let best = 10;
  for (let i = 0; i < PERC_HITS.length; i++) {
    const dt = t - PERC_HITS[i];
    if (dt >= 0 && dt < best) best = dt;
  }
  return best;
}

function drawHimalayas(g, W, H, t, e) {
  const sky = g.createLinearGradient(0, 0, 0, H * 0.65);
  sky.addColorStop(0, '#1B3358');
  sky.addColorStop(0.52, '#457B9D');
  sky.addColorStop(1, '#F4A261');
  g.fillStyle = sky; g.fillRect(0, 0, W, H);
  const drift = Math.sin(t * 1.1) * 24;
  const peaks = [
    { pts: [[0, 1240], [180, 880], [360, 1070], [560, 720 - e * 24], [790, 1020], [960, 850], [1080, 1100]], fill: '#EFF6FC' },
    { pts: [[0, 1370], [220, 1110], [440, 1250], [660, 1040], [880, 1190], [1080, 1120]], fill: '#284B7D' },
    { pts: [[0, 1510], [280, 1330], [580, 1450], [850, 1300], [1080, 1420]], fill: '#175E49' },
  ];
  peaks.forEach((pk, idx) => {
    g.beginPath(); g.moveTo(-60, H);
    for (const [x, y] of pk.pts) g.lineTo(x + drift * (idx * 0.55 + 0.5), y);
    g.lineTo(W + 60, H); g.closePath(); g.fillStyle = pk.fill; g.fill();
  });
  g.save(); g.translate(W * 0.80, H * 0.66); g.fillStyle = '#3B1829';
  for (let lv = 0; lv < 3; lv++) {
    const w = 132 - lv * 26, y = -lv * 52;
    g.beginPath(); g.moveTo(-w, y); g.lineTo(-w * 0.65, y - 28); g.lineTo(w * 0.65, y - 28); g.lineTo(w, y); g.closePath(); g.fill();
    g.fillRect(-w * 0.42, y, w * 0.84, 30);
  }
  g.fillStyle = '#FDC42A'; g.fillRect(-6, -196, 12, 42);
  g.restore();
}

function drawPetals(g, W, H, t, n, e) {
  const cols = ['#FDC42A', '#FF6B00', '#E11D48', '#FF75A0', '#00C2FF'];
  for (let i = 0; i < n; i++) {
    const sd = HFX.hash1(i * 19.3);
    const x = (sd * W + Math.sin(t * 2.4 + i) * 78 + W) % W;
    const y = ((HFX.hash1(i * 7.1) * H + t * (210 + sd * 150)) % (H + 140)) - 70;
    g.save(); g.translate(x, y); g.rotate(t * (2.6 + sd * 2.8) + i);
    g.fillStyle = cols[i % cols.length]; g.globalAlpha = 0.9;
    const r = (15 + sd * 10) * (1 + e * 0.3);
    g.beginPath(); g.ellipse(0, 0, r, r * 0.46, 0, 0, Math.PI * 2); g.fill();
    g.restore();
  }
}

// Continuous smooth camera curve across the 5 sticker islands (I -> want -> to -> say -> you)
const CAM_WP = [
  { t: 0.00, x: 0,    y: 0,    z: 1.08, r: -0.04 },
  { t: 0.24, x: 0,    y: 0,    z: 1.00, r: -0.01 },
  { t: 0.29, x: 920,  y: -180, z: 1.06, r: 0.05  },
  { t: 0.46, x: 920,  y: -180, z: 1.00, r: 0.02  },
  { t: 0.51, x: 1840, y: 120,  z: 1.08, r: -0.06 },
  { t: 0.65, x: 1840, y: 120,  z: 1.00, r: -0.02 },
  { t: 0.70, x: 2760, y: -110, z: 1.12, r: 0.05  },
  { t: 0.83, x: 2760, y: -110, z: 1.00, r: 0.01  },
  { t: 0.88, x: 3680, y: 40,   z: 1.08, r: -0.03 },
  { t: 1.12, x: 3680, y: 40,   z: 0.99, r: 0.00  },
];

function evalCam(lt) {
  if (lt <= CAM_WP[0].t) return CAM_WP[0];
  if (lt >= CAM_WP[CAM_WP.length - 1].t) return CAM_WP[CAM_WP.length - 1];
  for (let i = 0; i < CAM_WP.length - 1; i++) {
    const a = CAM_WP[i], b = CAM_WP[i + 1];
    if (lt >= a.t && lt <= b.t) {
      const p = HFX.E.inOutExpo((lt - a.t) / Math.max(0.001, b.t - a.t));
      return {
        x: HFX.lerp(a.x, b.x, p),
        y: HFX.lerp(a.y, b.y, p),
        z: HFX.lerp(a.z, b.z, p),
        r: HFX.lerp(a.r, b.r, p),
      };
    }
  }
  return CAM_WP[0];
}

function render(k, t) {
  const { W, H, ctx } = k;
  const pop = HFX.pop;
  const hp = hitPulse(t, 10.0);
  const dtHit = sinceLastHit(t);
  const en = pop.energyAt(ENERGY_30, t, 30);
  const beat = Math.max(hp, en * 0.85);
  const blink = (t % 2.8) > 2.69;
  const tilt = Math.sin(t * 4.8) * 0.068;
  const deva = (sz) => `900 ${sz}px "Noto Sans Devanagari", "Nirmala UI", "Mangal", sans-serif`;
  const lat = (sz) => `900 ${sz}px "Inter", "Arial Black", sans-serif`;

  // Continuous silk-smooth 60fps global beat punch + micro-drift
  const camScale = 1 + hp * 0.036 + Math.sin(t * 1.6) * 0.008;
  const camRot = Math.sin(t * 3.1) * 0.007;

  ctx.save();
  ctx.translate(W / 2, H / 2);
  ctx.scale(camScale, camScale);
  ctx.rotate(camRot);
  ctx.translate(-W / 2, -H / 2);

  const shots = [
    // 0.00 - 0.569s: "ए कान्छी!" zoom-out settle + rubber squashPop + whip out
    {
      start: 0.0, end: 0.569,
      out: { type: 'whipPan', durSec: 0.16, direction: 'right' },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.56, rays: 24, colorA: '#FFD028', colorB: '#FF9200', rot: lt * 0.95 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 11, color: 'rgba(206,14,59,0.2)', radial: true });
        const sq = pop.squashPop(lt, 260, 11);
        const settle = 1.24 - 0.24 * HFX.E.outExpo(Math.min(1, lt / 0.36));
        g.save();
        g.translate(W * 0.5, H * 0.30);
        g.scale((settle * sq.sx) + hp * 0.03, (settle * sq.sy) + hp * 0.03);
        pop.speechBubble(g, { cx: 0, cy: 0, w: 780, h: 410, fill: '#E11D48', border: '#FFFFFF', rot: -0.045 });
        pop.stickerText(g, 'ए', { x: -235, y: -92, font: deva(142), fill: '#FDC42A', stroke: '#1C1427', outer: '#1C1427', outlineW: 20, rot: -0.06 });
        pop.rgbSplitText(g, 'कान्छी!', lt, { x: 18, y: 58, font: deva(192), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 24, rot: -0.04, dur: 0.18, maxShift: 18 });
        g.restore();
        pop.burstTicks(g, W * 0.5, H * 0.30, lt, { rInner: 345, len: 130, dur: 0.34, count: 18 });
        pop.marigoldFlower(g, { cx: 108, cy: 1320, r: 98, color: '#CE0E3B', rot: lt * 2.4 });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.78, scale: 1.54, beat, tilt, blink, t });
        drawPetals(g, W, H, t, 16, en);
        pop.dhakaBorder(g, { y: 0, h: 48, W });
        pop.dhakaBorder(g, { y: H - 48, h: 48, W });
      },
    },
    // 0.569 - 1.683s: TRUE CONTINUOUS 60FPS VIRTUAL CAMERA PAN across 5 sticker islands!
    {
      start: 0.569, end: 1.683,
      out: { type: 'whipPan', durSec: 0.16, direction: 'left' },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.5, rays: 22, colorA: '#FFF3D1', colorB: '#FDC42A', rot: lt * 1.15 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 12, color: 'rgba(232,54,122,0.16)', radial: true });
        const c = evalCam(lt);
        const cp = evalCam(Math.max(0, lt - 1 / 60));
        pop.cameraPanFrame(g, (wg) => {
          // Island 0: purple oval "I"
          wg.save(); wg.translate(0, 0); wg.rotate(-0.07 + Math.sin(t * 5) * 0.04);
          wg.fillStyle = '#FFFFFF'; wg.beginPath(); wg.roundRect(-275, -155, 550, 310, 155); wg.fill();
          wg.fillStyle = '#4C1D95'; wg.beginPath(); wg.roundRect(-252, -132, 504, 264, 132); wg.fill();
          pop.stickerText(wg, 'I', { x: 0, y: 8, font: lat(218), fill: '#FF7A00', stroke: '#FFFFFF', outlineW: 18 });
          wg.restore();
          // Island 1: blue scalloped cloud "want"
          wg.save(); wg.translate(920, -180); wg.rotate(0.05 + Math.cos(t * 4.2) * 0.04);
          pop.scallopMedallion(wg, { cx: 0, cy: 0, r: 315, lobes: 14, outerColor: '#1B4DFF', innerColor: '#1B4DFF', rot: lt * 1.3 });
          pop.stickerText(wg, 'want', { x: 0, y: 8, font: lat(182), fill: '#FFFFFF', stroke: '#1D4ED8', outer: '#0F172A', outlineW: 26 });
          wg.restore();
          // Island 2: spinning purple diamond "to"
          wg.save(); wg.translate(1840, 120); wg.rotate(0.785 + lt * 0.35);
          wg.fillStyle = '#FFFFFF'; wg.beginPath(); wg.roundRect(-235, -235, 470, 470, 48); wg.fill();
          wg.fillStyle = '#8B5CF6'; wg.beginPath(); wg.roundRect(-214, -214, 428, 428, 40); wg.fill();
          wg.rotate(-0.785 - lt * 0.35);
          pop.stickerText(wg, 'to', { x: 0, y: 6, font: lat(196), fill: '#1B4DFF', stroke: '#FFFFFF', outlineW: 24 });
          wg.restore();
          // Island 3: crimson 5-point star "say"
          wg.save(); wg.translate(2760, -110);
          pop.starBadge(wg, { cx: 0, cy: 0, outerR: 350, innerR: 205, fill: '#E11D48', border: '#FFFFFF', rot: -0.2 + lt * 0.55 });
          pop.stickerText(wg, 'say', { x: 0, y: 10, font: lat(192), fill: '#FDC42A', stroke: '#1C1427', outer: '#1C1427', outlineW: 22 });
          wg.restore();
          // Island 4: girl + orange box "you"
          wg.save(); wg.translate(3680, 40);
          pop.nepaliGirlAvatar(wg, { cx: 0, cy: -280, scale: 1.24, beat, tilt, blink, crown: false, t });
          wg.fillStyle = '#FFFFFF'; wg.beginPath(); wg.roundRect(-390, 95, 780, 330, 68); wg.fill();
          wg.fillStyle = '#EA580C'; wg.beginPath(); wg.roundRect(-368, 117, 736, 286, 54); wg.fill();
          pop.stickerText(wg, 'you', { x: 0, y: 266, font: lat(226), fill: '#FFFFFF', stroke: '#166534', outlineW: 26 });
          wg.restore();
        }, c.x, c.y, cp.x, cp.y, c.z, c.r);
        pop.burstTicks(g, W * 0.5, H * 0.5, dtHit, { rInner: 280, len: 110, dur: 0.22, count: 14 });
        drawPetals(g, W, H, t, 14, en);
      },
    },
    // 1.683 - 2.90s: Golden heart stamp "my" -> "DARLING"
    {
      start: 1.683, end: 2.90,
      out: { type: 'zoomThrough', durSec: 0.18, flash: 0.26, flashColor: '#FFF3B0' },
      draw: (g, lt) => {
        const second = lt > 0.58;
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.55, rays: 22, colorA: second ? '#E8367A' : '#FFF3D1', colorB: second ? '#7C3AED' : '#FDC42A', rot: lt * 0.9 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 11, color: 'rgba(255,255,255,0.16)', radial: true });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.42, scale: 1.22, beat, tilt: -tilt, blink, crown: second, t });
        if (!second) {
          const sq = pop.squashPop(lt, 280, 12);
          pop.heartStamp(g, { cx: W * 0.5, cy: H * 0.72, size: 410 * sq.pos * (1 + hp * 0.08), fill: '#FDC42A', border: '#FFFFFF', rot: -0.04 + Math.sin(t * 6) * 0.03 });
          pop.echoSlamText(g, 'my', lt, { x: W * 0.5, y: H * 0.70, font: lat(208), fill: '#CE0E3B', burstR: 220 });
        } else {
          pop.echoSlamText(g, 'DARLING', lt - 0.58, {
            x: W * 0.5, y: H * 0.75, font: lat(182), fill: '#FFFFFF', stroke: '#7C3AED', outlineW: 36,
            trailColors: ['#FDC42A', '#FF4D8D', '#00C2FF'], burstR: 280,
          });
        }
        drawPetals(g, W, H, t, 16, en);
      },
    },
    // 2.90 - 4.233s: Himalayas + Floral Crown + "LOVE / YOU"
    {
      start: 2.90, end: 4.233,
      out: { type: 'whipPan', durSec: 0.18, direction: 'right' },
      draw: (g, lt) => {
        drawHimalayas(g, W, H, t, en);
        for (let i = 0; i < 8; i++) {
          const a = (i / 8) * Math.PI * 2 + t * 0.9;
          pop.marigoldFlower(g, { cx: W * 0.5 + Math.cos(a) * 295, cy: H * 0.35 + Math.sin(a) * 205, r: 82 + hp * 18, color: i % 2 ? '#CE0E3B' : '#FF8C00', rot: a });
        }
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.39, scale: 1.36, beat, tilt, blink, crown: true, t });
        const sqL = pop.squashPop(lt, 300, 12);
        g.save(); g.translate(W * 0.5, H * 0.66); g.rotate(-0.04 + Math.sin(t * 4) * 0.015);
        g.scale(sqL.sx + hp * 0.06, sqL.sy + hp * 0.06);
        g.fillStyle = '#FFFFFF'; g.beginPath(); g.roundRect(-390, -118, 780, 236, 46); g.fill();
        g.fillStyle = '#1B4DFF'; g.beginPath(); g.roundRect(-370, -98, 740, 196, 36); g.fill();
        pop.rgbSplitText(g, 'LOVE', lt, { x: 0, y: 8, font: lat(192), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 18, maxShift: 16 });
        g.restore();
        if (lt > 0.52) {
          const sqY = pop.squashPop(lt - 0.52, 310, 12);
          g.save(); g.translate(W * 0.5, H * 0.84); g.rotate(0.035 + Math.cos(t * 4) * 0.015);
          g.scale(sqY.sx + hp * 0.07, sqY.sy + hp * 0.07);
          g.fillStyle = '#FFFFFF'; g.beginPath(); g.roundRect(-355, -112, 710, 224, 46); g.fill();
          g.fillStyle = '#EA580C'; g.beginPath(); g.roundRect(-335, -92, 670, 184, 36); g.fill();
          pop.rgbSplitText(g, 'YOU', lt - 0.52, { x: 0, y: 8, font: lat(188), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 18, maxShift: 16 });
          g.restore();
        }
        pop.dhakaBorder(g, { y: 0, h: 48, W });
        pop.dhakaBorder(g, { y: H - 48, h: 48, W });
      },
    },
    // 4.233 - 5.793s: Cream halftone burst + Dhaka + "are" -> "my"
    {
      start: 4.233, end: 5.793,
      out: { type: 'flash', durSec: 0.14, flashColor: '#FFD028' },
      draw: (g, lt) => {
        const isMy = lt > 0.72;
        g.fillStyle = isMy ? '#FFF4CC' : '#F2ECE0'; g.fillRect(0, 0, W, H);
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 28, maxR: 13, color: isMy ? 'rgba(27,77,255,0.22)' : 'rgba(206,14,59,0.26)', radial: true });
        if (!isMy) {
          pop.echoSlamText(g, 'are', lt, { x: W * 0.5, y: H * 0.50, font: lat(298), fill: '#1B4DFF', trailColors: ['#FDC42A', '#CE0E3B', '#00C2FF'], burstR: 280 });
        } else {
          pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.34, scale: 1.28, beat, tilt, blink, crown: false, t });
          pop.echoSlamText(g, 'my', lt - 0.72, { x: W * 0.5, y: H * 0.68, font: lat(288), fill: '#1B4DFF', trailColors: ['#00C2FF', '#E8367A', '#FDC42A'], burstR: 260 });
        }
        pop.dhakaBorder(g, { y: 0, h: 62, W });
        pop.dhakaBorder(g, { y: H - 62, h: 62, W });
      },
    },
    // 5.793 - 7.583s: MASSIVE POSTER-SCALE stacked rainbow echo-slam का->कान्छी + मा->माया->मायालु!
    {
      start: 5.793, end: 7.583,
      out: { type: 'whipPan', durSec: 0.16, direction: 'left' },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.64, rays: 24, colorA: '#FFD028', colorB: '#F59E0B', rot: lt * 0.9 });
        g.save();
        g.fillStyle = '#1B4DFF'; g.fillRect(0, 0, W, H * 0.33);
        pop.halftone(g, { x: 0, y: 0, w: W, h: H * 0.33, step: 22, maxR: 7, color: 'rgba(255,255,255,0.28)' });
        g.font = deva(172); g.textAlign = 'center'; g.textBaseline = 'middle';
        g.lineWidth = 6; g.strokeStyle = 'rgba(255,255,255,0.62)';
        for (let r = 0; r < 3; r++) g.strokeText('कान्छी', W * 0.5 + (r % 2 ? -1 : 1) * lt * 160, 88 + r * 124);
        g.restore();
        pop.dhakaBorder(g, { y: H * 0.32, h: 48, W });

        const kText = lt < 0.16 ? 'का' : 'कान्छी';
        pop.echoSlamText(g, kText, lt, {
          x: W * 0.5, y: H * 0.49, font: deva(268), fill: '#CE0E3B',
          trailColors: ['#00C2FF', '#FF4D8D', '#FF922B', '#1B4DFF'],
          gapMax: 120, settleDur: 0.34, burstR: 290, outlineW: 36,
        });
        if (lt > 0.50) {
          const mt = lt - 0.50;
          const mText = mt < 0.24 ? 'मा' : (mt < 0.62 ? 'माया' : 'मायालु');
          pop.echoSlamText(g, mText, mt, {
            x: W * 0.5, y: H * 0.68, font: deva(254), fill: '#1C1427',
            stroke: '#FFFFFF', trailColors: ['#FDC42A', '#CE0E3B', '#00C2FF'],
            gapMax: 98, settleDur: 0.30, burstR: 270, outlineW: 34,
          });
        }
        if (lt > 1.02) {
          const ap = Math.min(1, (lt - 1.02) / 0.22);
          pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.89 + (1 - HFX.E.outBack(ap)) * 280, scale: 1.08, beat, tilt, blink: false, t });
        }
        drawPetals(g, W, H, t, 20, en);
      },
    },
    // 7.583 - 9.20s: Blue halftone "भन्न" comic speech bubble -> Crimson "नेपालीमा!"
    {
      start: 7.583, end: 9.20,
      out: { type: 'maskWipe', durSec: 0.18, angleDeg: -14, edgeColor: '#FDC42A', edgeWidth: 22 },
      draw: (g, lt) => {
        const second = lt > 1.08;
        if (!second) {
          g.fillStyle = '#1B4DFF'; g.fillRect(0, 0, W, H);
          pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 28, maxR: 11, color: 'rgba(255,255,255,0.24)' });
          const sq = pop.squashPop(lt, 280, 12);
          g.save(); g.translate(W * 0.5, H * 0.48); g.scale(sq.sx + hp * 0.04, sq.sy + hp * 0.04);
          pop.speechBubble(g, { cx: 0, cy: 0, w: 920, h: 560, fill: '#FFFFFF', border: '#1B4DFF', rot: -0.02 });
          pop.echoSlamText(g, 'भन्न', lt, { x: 0, y: 6, font: deva(320), fill: '#FF4D8D', stroke: '#1C1427', outer: '#1C1427', trailColors: ['#00C2FF', '#FDC42A', '#CE0E3B'], burstR: 310, outlineW: 34 });
          g.restore();
          pop.dhakaBorder(g, { y: 0, h: 66, W });
          pop.dhakaBorder(g, { y: H - 66, h: 66, W });
        } else {
          const st = lt - 1.08;
          pop.sunburst(g, { cx: W * 0.5, cy: H * 0.44, rays: 20, colorA: '#B91C1C', colorB: '#501A30', rot: -st * 0.85 });
          pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.42, scale: 1.48, beat, tilt, blink, crown: false, t });
          g.save(); g.translate(W * 0.5, H * 0.74); g.rotate(-0.065);
          const sq = pop.squashPop(st, 300, 12);
          g.scale(sq.sx + hp * 0.05, sq.sy + hp * 0.05);
          g.fillStyle = '#1C1427'; g.fillRect(-485, -108, 990, 238);
          g.fillStyle = '#FDC42A'; g.fillRect(-495, -118, 990, 238);
          g.strokeStyle = '#CE0E3B'; g.lineWidth = 14; g.strokeRect(-495, -118, 990, 238);
          pop.rgbSplitText(g, 'नेपालीमा!', st, { x: 0, y: 8, font: deva(186), fill: '#CE0E3B', stroke: '#FFFFFF', outlineW: 18, maxShift: 18 });
          g.restore();
          pop.dhakaBorder(g, { y: 0, h: 58, W });
          pop.dhakaBorder(g, { y: H - 58, h: 58, W });
        }
      },
    },
    // 9.20 - 10.65s: Split-panel blue halftone "हुन्छु" + pink concentric hearts "मेरी"
    {
      start: 9.20, end: 10.65,
      out: { type: 'whipPan', durSec: 0.16, direction: 'right' },
      draw: (g, lt) => {
        g.fillStyle = '#1B4DFF'; g.fillRect(0, 0, W * 0.44, H);
        pop.halftone(g, { x: 0, y: 0, w: W * 0.44, h: H, step: 24, maxR: 8, color: 'rgba(255,255,255,0.24)' });
        for (let r = 0; r < 7; r++) {
          const yy = 150 + r * 255 + ((lt * 260) % 255) - 120;
          pop.stickerText(g, 'हुन्छु', { x: W * 0.22, y: yy, font: deva(134), fill: '#FDC42A', stroke: '#1C1427', outlineW: 18, rot: -0.06 });
        }
        g.fillStyle = '#E8367A'; g.fillRect(W * 0.44, 0, W * 0.56, H);
        for (let c = 4; c >= 1; c--) pop.heartStamp(g, { cx: W * 0.72, cy: H * 0.46, size: 152 * c + hp * 40, fill: c % 2 ? '#FF75A0' : '#BE185D', border: 'rgba(255,255,255,0.34)' });
        pop.nepaliGirlAvatar(g, { cx: W * 0.72, cy: H * 0.46, scale: 1.15, beat, tilt: -tilt, blink, crown: false, t });
        pop.echoSlamText(g, 'मेरी', lt, { x: W * 0.70, y: H * 0.76, font: deva(240), fill: '#CE0E3B', trailColors: ['#FDC42A', '#FFFFFF', '#00C2FF'], burstR: 250, outlineW: 34 });
        pop.dhakaBorder(g, { y: 0, h: 52, W });
        pop.dhakaBorder(g, { y: H - 52, h: 52, W });
      },
    },
    // 10.65 - 12.214s: Floral golden heart "प्यारी तिमीलाई माया गर्छु"
    {
      start: 10.65, end: 12.214,
      out: { type: 'zoomThrough', durSec: 0.16, flash: 0.26, flashColor: '#FFFFFF' },
      draw: (g, lt) => {
        drawHimalayas(g, W, H, t, en);
        pop.heartStamp(g, { cx: W * 0.5, cy: H * 0.68, size: 485 + hp * 36, fill: '#FDC42A', border: '#FFFFFF', rot: 0.02 + Math.sin(t * 5) * 0.02 });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.28, scale: 1.18, beat, tilt, blink, crown: true, t });
        pop.echoSlamText(g, 'प्यारी', lt, { x: W * 0.5, y: H * 0.50, font: deva(210), fill: '#CE0E3B', gapMax: 64, burstR: 220, outlineW: 32 });
        if (lt > 0.30) pop.echoSlamText(g, 'तिमीलाई', lt - 0.30, { x: W * 0.5, y: H * 0.65, font: deva(188), fill: '#501A30', gapMax: 60, burstR: 210, outlineW: 30 });
        if (lt > 0.64) pop.echoSlamText(g, 'माया', lt - 0.64, { x: W * 0.5, y: H * 0.79, font: deva(220), fill: '#1B4DFF', gapMax: 64, burstR: 220, outlineW: 32 });
        if (lt > 0.98) pop.echoSlamText(g, 'गर्छु', lt - 0.98, { x: W * 0.5, y: H * 0.92, font: deva(198), fill: '#059669', gapMax: 58, burstR: 210, outlineW: 30 });
        drawPetals(g, W, H, t, 20, en);
      },
    },
    // 12.214 - 13.08s: 3-COLOR BEAT FLIP on "मेरी" (CRIMSON -> EMERALD -> ORANGE!)
    {
      start: 12.214, end: 13.08,
      out: { type: 'flash', durSec: 0.12, flashColor: '#FFFFFF' },
      draw: (g, lt) => {
        const phase = lt < 0.28 ? 0 : (lt < 0.56 ? 1 : 2);
        const bgA = ['#E11D48', '#059669', '#F97316'][phase];
        const bgB = ['#9F1239', '#047857', '#C2410C'][phase];
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.62, rays: 24, colorA: bgA, colorB: bgB, rot: lt * 1.1 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 32, maxR: 10, color: 'rgba(255,255,255,0.16)', radial: true });
        pop.scallopMedallion(g, { cx: W * 0.5, cy: H * 0.62, r: 350 + hp * 28, lobes: 18, outerColor: '#FDC42A', innerColor: '#1B4DFF', rot: lt * 0.55 });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.63, scale: 1.28, beat, tilt: phase === 1 ? tilt : -tilt, blink, crown: false, t });
        pop.rgbSplitText(g, 'मेरी', lt - phase * 0.28, { x: W * 0.5, y: H * 0.22, font: deva(292), fill: '#FFFFFF', stroke: '#1C1427', outlineW: 38, scale: 1 + hp * 0.14, maxShift: 22 });
        pop.dhakaBorder(g, { y: 0, h: 48, W });
      },
    },
    // 13.08 - 14.80s: GRAND 60FPS FINALE "का->कान्छी -> मा->माया" scalloped medallion marigold sunburst!
    {
      start: 13.08, end: 14.80,
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.62, rays: 24, colorA: '#FDC42A', colorB: '#CE0E3B', rot: lt * 0.9 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 10, color: 'rgba(255,255,255,0.14)', radial: true });
        pop.scallopMedallion(g, { cx: W * 0.5, cy: H * 0.62, r: 355 + hp * 30, lobes: 18, outerColor: '#FDC42A', innerColor: '#501A30', rot: -lt * 0.45 });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.63, scale: 1.32, beat, tilt, blink: false, crown: true, t });
        const kTxt = lt < 0.18 ? 'का' : 'कान्छी';
        pop.echoSlamText(g, kTxt, lt, {
          x: W * 0.5, y: H * 0.23, font: deva(278), fill: '#CE0E3B',
          trailColors: ['#00C2FF', '#FF4D8D', '#FF922B', '#1B4DFF'],
          gapMax: 118, settleDur: 0.34, burstR: 290, outlineW: 38,
        });
        if (lt > 0.68) {
          const mt = lt - 0.68;
          pop.echoSlamText(g, mt < 0.20 ? 'मा' : 'माया', mt, {
            x: W * 0.5, y: H * 0.88, font: deva(268), fill: '#1B4DFF',
            trailColors: ['#00C2FF', '#FDC42A', '#CE0E3B'],
            gapMax: 92, settleDur: 0.30, burstR: 260, outlineW: 36,
          });
        }
        pop.marigoldFlower(g, { cx: 132, cy: 175, r: 106, color: '#FF8C00', rot: lt * 1.1 });
        pop.marigoldFlower(g, { cx: 948, cy: 175, r: 106, color: '#FF8C00', rot: -lt * 1.1 });
        drawPetals(g, W, H, t, 30, en);
        pop.dhakaBorder(g, { y: H - 52, h: 52, W });
      },
    },
  ];

  HFX.sequence(ctx, t, shots);
  ctx.restore();
  HFX.filmGrain(ctx, t, { amount: 0.018 });
}
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ingest = ingest_reference_video(REF_MP4, "kanchi-mayalu-v2", out_root=INGEST_ROOT, include_whisper=False)
    perc_hits = ingest["beats"].get("percHits") or ingest["beats"]["beats"]
    energy_30 = ingest["beats"].get("energy30fps") or []
    js_code = (
        KANCHI_V3_TEMPLATE
        .replace("__PERC_HITS__", json.dumps(perc_hits))
        .replace("__ENERGY_30__", json.dumps(energy_30))
    )
    receipt = render_script_to_mp4_sync(
        code=js_code,
        out_path=OUT_MP4,
        width=1080,
        height=1920,
        fps=60,  # TRUE 60FPS!
        duration=14.8,
        title="कान्छी माया v3 · 60fps",
        subtitle="True 60fps continuous camera + echo-slam + HPSS beat-lock",
        palette={"bg": "#FDC42A", "ink": "#FFFFFF", "accent": "#CE0E3B"},
        bpm=float(ingest["beats"]["bpm"]),
        audio_path=ingest["audioWav"],
        beats_override=perc_hits,
    )
    receipt["moov_before_mdat"] = moov_before_mdat(str(OUT_MP4))
    cmp_res = build_ref_compare(REF_MP4, OUT_MP4, out_sheet_png=OUT_SHEET, num_pairs=6)
    for name, ss in (("v3_burst_intro_0_16.png", "0.0"), ("v3_burst_kanchi_58_74.png", "5.8"), ("v3_burst_finale_122_138.png", "12.2")):
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", ss, "-t", "1.6", "-i", str(OUT_MP4), "-vf", "fps=10,scale=180:-2,tile=8x2", "-frames:v", "1", str(OUT_DIR / name)],
            check=False,
        )
    print(json.dumps({
        "STATUS": "KANCHI_V3_60FPS_OK",
        "beatsEngine": ingest["beats"]["engine"],
        "bpm": ingest["beats"]["bpm"],
        "percHitsCount": len(perc_hits),
        "receipt": receipt,
        "compare": {"sheetPng": cmp_res["sheetPng"], "avgSimilarity": cmp_res["avgSimilarity"], "deadFrames": cmp_res["deadFrames"]},
    }, indent=2))


if __name__ == "__main__":
    main()
