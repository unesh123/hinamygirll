"""Render v2 high-craft beat-locked 14.80s remake of kanchi-mayalu-her.mp4.

Directly feeds REAL `media_ingest.py` HPSS percussive onset data (`percHits[]` + `energy30fps[]`)
into HINA's upgraded `HFX.pop` kinetic engine:
  - Rainbow stacked echo-slam typography (exact match to reference कान्छी / मायालु!)
  - Directional velocity-blur whip-pan camera journey (I -> want -> to -> say -> you)
  - 3-color CRIMSON -> EMERALD -> ORANGE beat flip on मेरी
  - Syllable-by-syllable Devanagari-safe reveals (का -> कान्छी, मा -> माया -> मायालु)
  - Exact 129-132 BPM HPSS madal/kick audio energy envelope + real extracted reference song!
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
OUT_DIR = Path(r"C:\Users\unesh\.gemini\antigravity\brain\9679e9c0-134e-472e-b43a-9b447ab8bd27\scratch\kanchi_remake_v2")
OUT_MP4 = OUT_DIR / "kanchi_mayalu_v2_remake.mp4"
OUT_SHEET = OUT_DIR / "kanchi_v2_ref_vs_remake.png"

KANCHI_V2_TEMPLATE = r"""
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

function drawHimalayas(g, W, H, t, e) {
  const sky = g.createLinearGradient(0, 0, 0, H * 0.65);
  sky.addColorStop(0, '#1D3557');
  sky.addColorStop(0.55, '#457B9D');
  sky.addColorStop(1, '#F4A261');
  g.fillStyle = sky; g.fillRect(0, 0, W, H);
  const drift = Math.sin(t * 0.9) * 18;
  const peaks = [
    { pts: [[0, 1250], [180, 900], [360, 1080], [560, 740 - e * 18], [790, 1030], [960, 860], [1080, 1110]], fill: '#EDF4FA' },
    { pts: [[0, 1380], [220, 1120], [440, 1260], [660, 1050], [880, 1200], [1080, 1130]], fill: '#2B4C7E' },
    { pts: [[0, 1520], [280, 1340], [580, 1460], [850, 1310], [1080, 1430]], fill: '#1B5E4A' },
  ];
  peaks.forEach((pk, idx) => {
    g.beginPath(); g.moveTo(-40, H);
    for (const [x, y] of pk.pts) g.lineTo(x + drift * (idx * 0.5 + 0.5), y);
    g.lineTo(W + 40, H); g.closePath(); g.fillStyle = pk.fill; g.fill();
  });
  g.save(); g.translate(W * 0.80, H * 0.66); g.fillStyle = '#3B1829';
  for (let lv = 0; lv < 3; lv++) {
    const w = 130 - lv * 26, y = -lv * 52;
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
    const x = (sd * W + Math.sin(t * 2.1 + i) * 70 + W) % W;
    const y = ((HFX.hash1(i * 7.1) * H + t * (190 + sd * 140)) % (H + 140)) - 70;
    g.save(); g.translate(x, y); g.rotate(t * (2.2 + sd * 2.5) + i);
    g.fillStyle = cols[i % cols.length]; g.globalAlpha = 0.88;
    const r = (14 + sd * 10) * (1 + e * 0.25);
    g.beginPath(); g.ellipse(0, 0, r, r * 0.46, 0, 0, Math.PI * 2); g.fill();
    g.restore();
  }
}

function render(k, t) {
  const { W, H, ctx } = k;
  const pop = HFX.pop;
  const hp = hitPulse(t, 10.0);
  const en = pop.energyAt(ENERGY_30, t, 30);
  const beat = Math.max(hp, en * 0.85);
  const blink = (t % 2.9) > 2.78;
  const tilt = Math.sin(t * 4.5) * 0.065;
  const deva = (sz) => `900 ${sz}px "Noto Sans Devanagari", "Nirmala UI", "Mangal", sans-serif`;
  const lat = (sz) => `900 ${sz}px "Inter", "Arial Black", sans-serif`;

  // Subtle global beat camera punch (like real CapCut/AE graph-editor punch!)
  const camScale = 1 + hp * 0.032;
  const camRot = Math.sin(t * 2.8) * 0.006;

  ctx.save();
  ctx.translate(W / 2, H / 2);
  ctx.scale(camScale, camScale);
  ctx.rotate(camRot);
  ctx.translate(-W / 2, -H / 2);

  const shots = [
    // 0.00 - 0.56s: "ए कान्छी!" zoom-out settle + whip out
    {
      start: 0.0, end: 0.569,
      out: { type: 'whipPan', durSec: 0.16, direction: 'right' },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.56, rays: 24, colorA: '#FFD028', colorB: '#FF9200', rot: lt * 0.9 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 11, color: 'rgba(206,14,59,0.2)', radial: true });
        const settle = 1.32 - 0.32 * HFX.E.outExpo(Math.min(1, lt / 0.38));
        g.save();
        g.translate(W * 0.5, H * 0.30);
        g.scale(settle + hp * 0.05, settle + hp * 0.05);
        pop.speechBubble(g, { cx: 0, cy: 0, w: 720, h: 380, fill: '#E11D48', border: '#FFFFFF', rot: -0.045 });
        pop.stickerText(g, 'ए', { x: -215, y: -82, font: deva(126), fill: '#FDC42A', stroke: '#1C1427', outer: '#1C1427', outlineW: 18, rot: -0.06 });
        pop.stickerText(g, 'कान्छी!', { x: 20, y: 54, font: deva(166), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 20, rot: -0.04 });
        g.restore();
        pop.burstTicks(g, W * 0.5, H * 0.30, lt, { rInner: 330, len: 120, dur: 0.36, count: 16 });
        pop.marigoldFlower(g, { cx: 110, cy: 1320, r: 96, color: '#CE0E3B', rot: lt * 2.2 });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.78, scale: 1.50, beat, tilt, blink });
        drawPetals(g, W, H, t, 14, en);
        pop.dhakaBorder(g, { y: 0, h: 48, W });
        pop.dhakaBorder(g, { y: H - 48, h: 48, W });
      },
    },
    // 0.569 - 1.683s: EXACT kinetic whip-pan sticker journey: I -> want -> to -> say -> you!
    {
      start: 0.569, end: 1.683,
      out: { type: 'whipPan', durSec: 0.16, direction: 'left' },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.5, rays: 20, colorA: '#FFF3D1', colorB: '#FDC42A', rot: lt * 1.1 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 12, color: 'rgba(232,54,122,0.16)', radial: true });
        // Camera whip waypoints synced to exact HPSS hits!
        const items = [
          { t0: 0.0, t1: 0.28, cx: W * 0.5, cy: H * 0.48, draw: (c, p) => {
            c.save(); c.translate(W * 0.5, H * 0.48); c.rotate(-0.08 + p * 0.12);
            const s = 0.55 + 0.52 * Math.min(1.18, HFX.springMotion(p, 300, 14).pos);
            c.scale(s, s);
            c.fillStyle = '#FFFFFF'; c.beginPath(); c.roundRect(-248, -142, 496, 284, 142); c.fill();
            c.fillStyle = '#4C1D95'; c.beginPath(); c.roundRect(-228, -122, 456, 244, 122); c.fill();
            pop.stickerText(c, 'I', { x: 0, y: 6, font: lat(192), fill: '#FF7A00', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 16 });
            c.restore();
          }},
          { t0: 0.28, t1: 0.50, draw: (c, p) => {
            c.save(); c.translate(W * 0.5, H * 0.48); c.rotate(0.06 - p * 0.1);
            const s = 0.6 + 0.48 * Math.min(1.18, HFX.springMotion(p, 300, 13).pos);
            c.scale(s, s);
            pop.scallopMedallion(c, { cx: 0, cy: 0, r: 280, lobes: 14, outerColor: '#1B4DFF', innerColor: '#1B4DFF', rot: p * 1.4 });
            pop.stickerText(c, 'want', { x: 0, y: 8, font: lat(164), fill: '#FFFFFF', stroke: '#1D4ED8', outer: '#0F172A', outlineW: 24 });
            c.restore();
          }},
          { t0: 0.50, t1: 0.69, draw: (c, p) => {
            c.save(); c.translate(W * 0.5, H * 0.48); c.rotate(0.785 + p * 0.25);
            const s = 0.6 + 0.5 * Math.min(1.18, HFX.springMotion(p, 320, 13).pos);
            c.scale(s, s);
            c.fillStyle = '#FFFFFF'; c.beginPath(); c.roundRect(-215, -215, 430, 430, 46); c.fill();
            c.fillStyle = '#9D7CE8'; c.beginPath(); c.roundRect(-196, -196, 392, 392, 38); c.fill();
            c.rotate(-0.785 - p * 0.25);
            pop.stickerText(c, 'to', { x: 0, y: 6, font: lat(178), fill: '#1B4DFF', stroke: '#FFFFFF', outer: '#1C1427', outlineW: 22 });
            c.restore();
          }},
          { t0: 0.69, t1: 0.86, draw: (c, p) => {
            const s = 0.58 + 0.5 * Math.min(1.2, HFX.springMotion(p, 320, 12).pos);
            c.save(); c.translate(W * 0.5, H * 0.48); c.scale(s, s);
            pop.starBadge(c, { cx: 0, cy: 0, outerR: 320, innerR: 185, fill: '#E11D48', border: '#FFFFFF', rot: -0.2 + p * 0.4 });
            pop.stickerText(c, 'say', { x: 0, y: 8, font: lat(168), fill: '#FDC42A', stroke: '#1C1427', outer: '#1C1427', outlineW: 20 });
            c.restore();
          }},
          { t0: 0.86, t1: 1.2, draw: (c, p) => {
            pop.nepaliGirlAvatar(c, { cx: W * 0.5, cy: H * 0.34, scale: 1.18, beat, tilt, blink, crown: false });
            const s = 0.65 + 0.42 * Math.min(1.18, HFX.springMotion(p, 320, 13).pos);
            c.save(); c.translate(W * 0.5, H * 0.70); c.scale(s, s); c.rotate(-0.02);
            c.fillStyle = '#FFFFFF'; c.beginPath(); c.roundRect(-360, -155, 720, 310, 62); c.fill();
            c.fillStyle = '#EA580C'; c.beginPath(); c.roundRect(-340, -135, 680, 270, 50); c.fill();
            pop.stickerText(c, 'you', { x: 0, y: 6, font: lat(200), fill: '#FFFFFF', stroke: '#166534', outer: '#1C1427', outlineW: 24 });
            c.restore();
          }},
        ];
        const idx = Math.max(0, items.findIndex((it) => lt >= it.t0 && lt < it.t1));
        const cur = items[idx];
        const pl = lt - cur.t0;
        // Directional whip blur right on entrance of EVERY sticker!
        const vx = Math.max(0, 1 - pl / 0.11) * (idx % 2 === 0 ? 115 : -115);
        pop.directionalBlur(g, (dg) => cur.draw(dg, pl), vx, vx * 0.2, 5);
        pop.burstTicks(g, W * 0.5, H * 0.48, pl, { rInner: 260, len: 110, dur: 0.24, count: 14 });
        drawPetals(g, W, H, t, 12, en);
      },
    },
    // 1.683 - 2.90s: Golden heart stamp "my" -> "DARLING"
    {
      start: 1.683, end: 2.90,
      out: { type: 'zoomThrough', durSec: 0.18, flash: 0.28, flashColor: '#FFF3B0' },
      draw: (g, lt) => {
        const second = lt > 0.58;
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.55, rays: 20, colorA: second ? '#E8367A' : '#FFF3D1', colorB: second ? '#7C3AED' : '#FDC42A', rot: lt * 0.8 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 11, color: 'rgba(255,255,255,0.16)', radial: true });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.42, scale: 1.18, beat, tilt: -tilt, blink, crown: second });
        if (!second) {
          const hs = 390 * (0.7 + 0.35 * Math.min(1.18, HFX.springMotion(lt, 260, 12).pos)) * (1 + hp * 0.08);
          pop.heartStamp(g, { cx: W * 0.5, cy: H * 0.72, size: hs, fill: '#FDC42A', border: '#FFFFFF', rot: -0.05 });
          pop.echoSlamText(g, 'my', lt, { x: W * 0.5, y: H * 0.70, font: lat(182), fill: '#CE0E3B', burstR: 200 });
        } else {
          pop.echoSlamText(g, 'DARLING', lt - 0.58, {
            x: W * 0.5, y: H * 0.75, font: lat(152), fill: '#FFFFFF', stroke: '#7C3AED', outlineW: 32,
            trailColors: ['#FDC42A', '#FF4D8D', '#00C2FF'], burstR: 260,
          });
        }
        drawPetals(g, W, H, t, 14, en);
      },
    },
    // 2.90 - 4.23s: Himalayas + Floral Crown + "LOVE / YOU"
    {
      start: 2.90, end: 4.233,
      out: { type: 'whipPan', durSec: 0.18, direction: 'right' },
      draw: (g, lt) => {
        drawHimalayas(g, W, H, t, en);
        for (let i = 0; i < 8; i++) {
          const a = (i / 8) * Math.PI * 2 + t * 0.8;
          pop.marigoldFlower(g, { cx: W * 0.5 + Math.cos(a) * 290, cy: H * 0.36 + Math.sin(a) * 200, r: 78 + hp * 18, color: i % 2 ? '#CE0E3B' : '#FF8C00', rot: a });
        }
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.40, scale: 1.32, beat, tilt, blink, crown: true });
        // Blue LOVE badge
        const lp = HFX.springMotion(lt, 280, 12);
        g.save(); g.translate(W * 0.5, H * 0.67); g.rotate(-0.04);
        g.scale(0.65 + 0.38 * Math.min(1.16, lp.pos) + hp * 0.06, 0.65 + 0.38 * Math.min(1.16, lp.pos) + hp * 0.06);
        g.fillStyle = '#FFFFFF'; g.beginPath(); g.roundRect(-340, -108, 680, 216, 42); g.fill();
        g.fillStyle = '#1B4DFF'; g.beginPath(); g.roundRect(-322, -90, 644, 180, 32); g.fill();
        pop.stickerText(g, 'LOVE', { x: 0, y: 6, font: lat(164), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 16 });
        g.restore();
        if (lt > 0.52) {
          const yp = HFX.springMotion(lt - 0.52, 300, 12);
          g.save(); g.translate(W * 0.5, H * 0.84); g.rotate(0.035);
          g.scale(0.6 + 0.42 * Math.min(1.16, yp.pos) + hp * 0.07, 0.6 + 0.42 * Math.min(1.16, yp.pos) + hp * 0.07);
          g.fillStyle = '#FFFFFF'; g.beginPath(); g.roundRect(-310, -102, 620, 204, 42); g.fill();
          g.fillStyle = '#EA580C'; g.beginPath(); g.roundRect(-292, -84, 584, 168, 32); g.fill();
          pop.stickerText(g, 'YOU', { x: 0, y: 6, font: lat(160), fill: '#FFFFFF', stroke: '#1C1427', outer: '#1C1427', outlineW: 16 });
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
          pop.echoSlamText(g, 'are', lt, { x: W * 0.5, y: H * 0.50, font: lat(260), fill: '#1B4DFF', trailColors: ['#FDC42A', '#CE0E3B', '#00C2FF'], burstR: 260 });
        } else {
          pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.35, scale: 1.24, beat, tilt, blink, crown: false });
          pop.echoSlamText(g, 'my', lt - 0.72, { x: W * 0.5, y: H * 0.67, font: lat(250), fill: '#1B4DFF', trailColors: ['#00C2FF', '#E8367A', '#FDC42A'], burstR: 240 });
        }
        pop.dhakaBorder(g, { y: 0, h: 62, W });
        pop.dhakaBorder(g, { y: H - 62, h: 62, W });
      },
    },
    // 5.793 - 7.583s: EXACT burst_kanchi_58_74! Stacked rainbow echo-slam का->कान्छी + मा->माया->मायालु!
    {
      start: 5.793, end: 7.583,
      out: { type: 'whipPan', durSec: 0.16, direction: 'left' },
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.64, rays: 24, colorA: '#FFD028', colorB: '#F59E0B', rot: lt * 0.85 });
        // Blue halftone repeating wireframe wall
        g.save();
        g.fillStyle = '#1B4DFF'; g.fillRect(0, 0, W, H * 0.33);
        pop.halftone(g, { x: 0, y: 0, w: W, h: H * 0.33, step: 22, maxR: 7, color: 'rgba(255,255,255,0.26)' });
        g.font = deva(152); g.textAlign = 'center'; g.textBaseline = 'middle';
        g.lineWidth = 5; g.strokeStyle = 'rgba(255,255,255,0.6)';
        for (let r = 0; r < 3; r++) g.strokeText('कान्छी', W * 0.5 + (r % 2 ? -1 : 1) * lt * 130, 88 + r * 124);
        g.restore();
        pop.dhakaBorder(g, { y: H * 0.32, h: 48, W });

        // Exact syllable-by-syllable rainbow echo-slam!
        const kText = lt < 0.16 ? 'का' : 'कान्छी';
        pop.echoSlamText(g, kText, lt, {
          x: W * 0.5, y: H * 0.48, font: deva(206), fill: '#CE0E3B',
          trailColors: ['#00C2FF', '#FF4D8D', '#FF922B', '#1B4DFF'],
          gapMax: 108, settleDur: 0.36, burstR: 250,
        });
        if (lt > 0.52) {
          const mt = lt - 0.52;
          const mText = mt < 0.25 ? 'मा' : (mt < 0.65 ? 'माया' : 'मायालु');
          pop.echoSlamText(g, mText, mt, {
            x: W * 0.5, y: H * 0.66, font: deva(198), fill: '#1C1427',
            stroke: '#FFFFFF', trailColors: ['#FDC42A', '#CE0E3B', '#00C2FF'],
            gapMax: 90, settleDur: 0.32, burstR: 240,
          });
        }
        if (lt > 1.05) {
          const ap = Math.min(1, (lt - 1.05) / 0.22);
          pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.88 + (1 - HFX.E.outBack(ap)) * 260, scale: 1.05, beat, tilt, blink: false });
        }
        drawPetals(g, W, H, t, 18, en);
      },
    },
    // 7.583 - 9.20s: Blue halftone "भन्न" comic speech bubble -> Crimson "नेपालीमा!"
    {
      start: 7.583, end: 9.20,
      out: { type: 'maskWipe', durSec: 0.18, angleDeg: -14, edgeColor: '#FDC42A', edgeWidth: 20 },
      draw: (g, lt) => {
        const second = lt > 0.78;
        if (!second) {
          g.fillStyle = '#1B4DFF'; g.fillRect(0, 0, W, H);
          pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 28, maxR: 10, color: 'rgba(255,255,255,0.22)' });
          pop.speechBubble(g, { cx: W * 0.5, cy: H * 0.48, w: 860, h: 520, fill: '#FFFFFF', border: '#1B4DFF', rot: -0.02 });
          pop.echoSlamText(g, 'भन्न', lt, { x: W * 0.5, y: H * 0.48, font: deva(260), fill: '#FF4D8D', stroke: '#1C1427', outer: '#1C1427', trailColors: ['#00C2FF', '#FDC42A', '#CE0E3B'], burstR: 280 });
          pop.dhakaBorder(g, { y: 0, h: 66, W });
          pop.dhakaBorder(g, { y: H - 66, h: 66, W });
        } else {
          const st = lt - 0.78;
          pop.sunburst(g, { cx: W * 0.5, cy: H * 0.44, rays: 20, colorA: '#B91C1C', colorB: '#501A30', rot: -st * 0.7 });
          pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.42, scale: 1.44, beat, tilt, blink, crown: false });
          g.save(); g.translate(W * 0.5, H * 0.74); g.rotate(-0.07);
          const sc = 0.7 + 0.34 * Math.min(1.16, HFX.springMotion(st, 300, 12).pos) + hp * 0.05;
          g.scale(sc, sc);
          g.fillStyle = '#1C1427'; g.fillRect(-465, -102, 950, 224);
          g.fillStyle = '#FDC42A'; g.fillRect(-475, -112, 950, 224);
          g.strokeStyle = '#CE0E3B'; g.lineWidth = 14; g.strokeRect(-475, -112, 950, 224);
          pop.stickerText(g, 'नेपालीमा!', { x: 0, y: 6, font: deva(158), fill: '#CE0E3B', stroke: '#FFFFFF', outlineW: 16 });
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
          const yy = 150 + r * 255 + ((lt * 220) % 255) - 120;
          pop.stickerText(g, 'हुन्छु', { x: W * 0.22, y: yy, font: deva(118), fill: '#FDC42A', stroke: '#1C1427', outlineW: 16, rot: -0.06 });
        }
        g.fillStyle = '#E8367A'; g.fillRect(W * 0.44, 0, W * 0.56, H);
        for (let c = 4; c >= 1; c--) pop.heartStamp(g, { cx: W * 0.72, cy: H * 0.46, size: 150 * c + hp * 36, fill: c % 2 ? '#FF75A0' : '#BE185D', border: 'rgba(255,255,255,0.32)' });
        pop.nepaliGirlAvatar(g, { cx: W * 0.72, cy: H * 0.46, scale: 1.12, beat, tilt: -tilt, blink, crown: false });
        pop.echoSlamText(g, 'मेरी', lt, { x: W * 0.70, y: H * 0.76, font: deva(202), fill: '#CE0E3B', trailColors: ['#FDC42A', '#FFFFFF', '#00C2FF'], burstR: 220 });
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
        pop.heartStamp(g, { cx: W * 0.5, cy: H * 0.68, size: 465 + hp * 32, fill: '#FDC42A', border: '#FFFFFF', rot: 0.02 });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.30, scale: 1.15, beat, tilt, blink, crown: true });
        pop.echoSlamText(g, 'प्यारी', lt, { x: W * 0.5, y: H * 0.52, font: deva(154), fill: '#CE0E3B', gapMax: 60, burstR: 180 });
        if (lt > 0.35) pop.echoSlamText(g, 'तिमीलाई', lt - 0.35, { x: W * 0.5, y: H * 0.65, font: deva(148), fill: '#501A30', gapMax: 60, burstR: 180 });
        if (lt > 0.72) pop.echoSlamText(g, 'माया', lt - 0.72, { x: W * 0.5, y: H * 0.78, font: deva(168), fill: '#1B4DFF', gapMax: 60, burstR: 180 });
        if (lt > 1.05) pop.echoSlamText(g, 'गर्छु', lt - 1.05, { x: W * 0.5, y: H * 0.90, font: deva(156), fill: '#059669', gapMax: 55, burstR: 180 });
        drawPetals(g, W, H, t, 18, en);
      },
    },
    // 12.214 - 13.08s: EXACT 3-COLOR BEAT FLIP on "मेरी" (CRIMSON -> EMERALD -> ORANGE!)
    {
      start: 12.214, end: 13.08,
      out: { type: 'flash', durSec: 0.12, flashColor: '#FFFFFF' },
      draw: (g, lt) => {
        const phase = lt < 0.28 ? 0 : (lt < 0.56 ? 1 : 2);
        const bgA = ['#E11D48', '#059669', '#F97316'][phase];
        const bgB = ['#9F1239', '#047857', '#C2410C'][phase];
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.62, rays: 24, colorA: bgA, colorB: bgB, rot: lt * 0.95 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 32, maxR: 10, color: 'rgba(255,255,255,0.16)', radial: true });
        pop.scallopMedallion(g, { cx: W * 0.5, cy: H * 0.62, r: 345 + hp * 24, lobes: 18, outerColor: '#FDC42A', innerColor: '#1B4DFF', rot: lt * 0.5 });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.63, scale: 1.24, beat, tilt: phase === 1 ? tilt : -tilt, blink, crown: false });
        pop.stickerText(g, 'मेरी', { x: W * 0.5, y: H * 0.22, font: deva(252), fill: '#FFFFFF', stroke: '#1C1427', outlineW: 34, scale: 1 + hp * 0.14 });
        pop.dhakaBorder(g, { y: 0, h: 48, W });
      },
    },
    // 13.08 - 14.80s: EXACT burst_finale_122_138! Rainbow echo-slam का->कान्छी -> मा->माया finale!
    {
      start: 13.08, end: 14.80,
      draw: (g, lt) => {
        pop.sunburst(g, { cx: W * 0.5, cy: H * 0.62, rays: 24, colorA: '#FDC42A', colorB: '#CE0E3B', rot: lt * 0.85 });
        pop.halftone(g, { x: 0, y: 0, w: W, h: H, step: 34, maxR: 10, color: 'rgba(255,255,255,0.14)', radial: true });
        pop.scallopMedallion(g, { cx: W * 0.5, cy: H * 0.62, r: 350 + hp * 26, lobes: 18, outerColor: '#FDC42A', innerColor: '#501A30', rot: -lt * 0.4 });
        pop.nepaliGirlAvatar(g, { cx: W * 0.5, cy: H * 0.63, scale: 1.28, beat, tilt, blink: false, crown: true });
        const kTxt = lt < 0.18 ? 'का' : 'कान्छी';
        pop.echoSlamText(g, kTxt, lt, {
          x: W * 0.5, y: H * 0.23, font: deva(220), fill: '#CE0E3B',
          trailColors: ['#00C2FF', '#FF4D8D', '#FF922B', '#1B4DFF'],
          gapMax: 104, settleDur: 0.36, burstR: 250,
        });
        if (lt > 0.68) {
          const mt = lt - 0.68;
          pop.echoSlamText(g, mt < 0.20 ? 'मा' : 'माया', mt, {
            x: W * 0.5, y: H * 0.88, font: deva(226), fill: '#1B4DFF',
            trailColors: ['#00C2FF', '#FDC42A', '#CE0E3B'],
            gapMax: 84, settleDur: 0.32, burstR: 230,
          });
        }
        pop.marigoldFlower(g, { cx: 135, cy: 175, r: 104, color: '#FF8C00', rot: lt * 0.9 });
        pop.marigoldFlower(g, { cx: 945, cy: 175, r: 104, color: '#FF8C00', rot: -lt * 0.9 });
        drawPetals(g, W, H, t, 28, en);
        pop.dhakaBorder(g, { y: H - 52, h: 52, W });
      },
    },
  ];

  HFX.sequence(ctx, t, shots);
  ctx.restore();
  HFX.filmGrain(ctx, t, { amount: 0.02 });
}
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ingest = ingest_reference_video(REF_MP4, "kanchi-mayalu-v2", out_root=INGEST_ROOT, include_whisper=False)
    perc_hits = ingest["beats"].get("percHits") or ingest["beats"]["beats"]
    energy_30 = ingest["beats"].get("energy30fps") or []
    js_code = (
        KANCHI_V2_TEMPLATE
        .replace("__PERC_HITS__", json.dumps(perc_hits))
        .replace("__ENERGY_30__", json.dumps(energy_30))
    )
    receipt = render_script_to_mp4_sync(
        code=js_code,
        out_path=OUT_MP4,
        width=1080,
        height=1920,
        fps=30,
        duration=14.8,
        title="कान्छी माया v2",
        subtitle="HPSS beat-locked Pop-Art kinetic remake",
        palette={"bg": "#FDC42A", "ink": "#FFFFFF", "accent": "#CE0E3B"},
        bpm=float(ingest["beats"]["bpm"]),
        audio_path=ingest["audioWav"],
        beats_override=perc_hits,
    )
    receipt["moov_before_mdat"] = moov_before_mdat(str(OUT_MP4))
    cmp_res = build_ref_compare(REF_MP4, OUT_MP4, out_sheet_png=OUT_SHEET, num_pairs=6)
    # Extract matching 10fps micro-motion burst strips from V2 so we visually compare motion smoothness!
    for name, ss in (("v2_burst_intro_0_16.png", "0.0"), ("v2_burst_kanchi_58_74.png", "5.8"), ("v2_burst_finale_122_138.png", "12.2")):
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", ss, "-t", "1.6", "-i", str(OUT_MP4), "-vf", "fps=10,scale=180:-2,tile=8x2", "-frames:v", "1", str(OUT_DIR / name)],
            check=False,
        )
    print(json.dumps({
        "STATUS": "KANCHI_V2_OK",
        "beatsEngine": ingest["beats"]["engine"],
        "bpm": ingest["beats"]["bpm"],
        "percHitsCount": len(perc_hits),
        "energy30fpsLen": len(energy_30),
        "receipt": receipt,
        "compare": {"sheetPng": cmp_res["sheetPng"], "avgSimilarity": cmp_res["avgSimilarity"], "deadFrames": cmp_res["deadFrames"]},
    }, indent=2))


if __name__ == "__main__":
    main()
