import type { CinemaAspect, Shot } from '@/cinema/model';

export type SceneKind =
  | 'mountains_sunrise'
  | 'water_horizon'
  | 'city_skyline'
  | 'forest_mist'
  | 'desert_dunes'
  | 'space_cosmos'
  | 'character_guide';

export interface SceneDescriptor {
  kind: SceneKind;
  mood: 'sunrise' | 'sunset' | 'golden' | 'night' | 'dawn' | 'overcast' | 'neon' | 'day';
  hasRain: boolean;
  hasBirds: boolean;
  hasStars: boolean;
  hasPetals: boolean;
  hasBoat: boolean;
  hasSunOrMoon: boolean;
  proceduralLabel: string;
}

const PERSON_RE = /\b(person|people|man|woman|girl|boy|dancer|actor|character|figure|silhouette of a|portrait|face|eye|eyes|hand|hands|holding|walking person|hero|warrior|couple|radha|krishna)\b/i;
const MOUNTAIN_RE = /\b(mountain|mountains|peak|peaks|ridge|ridges|summit|himalaya|alps|alpine|valley|cliff|hills|hillside|sunrise|sunset|dawn|dusk|horizon)\b/i;
const WATER_RE = /\b(ocean|sea|lake|river|water|waves?|shore|beach|coast|bay|yamuna|pond|waterfall|boat|reflection)\b/i;
const CITY_RE = /\b(city|cities|skyline|street|alley|building|tower|skyscraper|rooftop|urban|cyberpunk|neon city|downtown)\b/i;
const FOREST_RE = /\b(forest|woods?|jungle|trees?|pine|grove|meadow|garden|foliage|blossom|petal|canopy)\b/i;
const DESERT_RE = /\b(desert|dunes?|sand|sahara|canyon|mesa|arid)\b/i;
const SPACE_RE = /\b(space|galaxy|nebula|cosmos|planet|asteroid|orbit|stars?|starfield|milky way)\b/i;
const CELESTIAL_OBJECT_RE = /\b(sun|solar|sunlight|sunbeams?|rays?|moon|lunar|moonlight|sky|clouds?|flare|glow|horizon|candle|lamp|lantern|fire|flame|sparks?|flower|lotus|petal|blossom|sword|katana|blade|car|wheel|watch|clock|book|cup|glass|ring|gem|crown|door|window)\b/i;

/** Deterministic scene classifier from a Cinema shot's real brief text (zero network, zero API keys). */
export function classifyCinemaScene(shot: Pick<Shot, 'title' | 'action' | 'lighting' | 'framing'>, projectLook = ''): SceneDescriptor {
  const txt = `${shot.title} ${shot.action} ${shot.lighting} ${projectLook}`.toLowerCase();
  const shotTxt = `${shot.title} ${shot.action} ${shot.lighting}`.toLowerCase();

  let mood: SceneDescriptor['mood'] = 'day';
  if (/sunrise|first light|morning break|breaking dawn/.test(txt)) mood = 'sunrise';
  else if (/sunset|dusk|twilight|evening glow/.test(txt)) mood = 'sunset';
  else if (/golden hour|golden|amber|warm/.test(txt)) mood = 'golden';
  else if (/dawn|pre-dawn|blue hour/.test(txt)) mood = 'dawn';
  else if (/neon|cyber|magenta|synthwave/.test(txt)) mood = 'neon';
  else if (/night|moon|midnight|stars?|dark|nocturnal/.test(txt)) mood = 'night';
  else if (/overcast|storm|fog|mist|cloud|rain|grey|gray/.test(txt)) mood = 'overcast';

  const explicitPerson = PERSON_RE.test(shotTxt) || shot.framing === 'OTS';
  const hasNatureOrObjectCue =
    MOUNTAIN_RE.test(shotTxt) ||
    WATER_RE.test(shotTxt) ||
    CITY_RE.test(shotTxt) ||
    FOREST_RE.test(shotTxt) ||
    DESERT_RE.test(shotTxt) ||
    SPACE_RE.test(shotTxt) ||
    CELESTIAL_OBJECT_RE.test(shotTxt);
  const hasProjectEnvCue =
    MOUNTAIN_RE.test(txt) ||
    WATER_RE.test(txt) ||
    CITY_RE.test(txt) ||
    FOREST_RE.test(txt) ||
    DESERT_RE.test(txt) ||
    SPACE_RE.test(txt);
  const hasPersonCue =
    explicitPerson ||
    shot.framing === 'OTS' ||
    ((shot.framing === 'CU' || shot.framing === 'ECU' || shot.framing === 'MCU') && !hasNatureOrObjectCue && !hasProjectEnvCue);
  let kind: SceneKind = 'mountains_sunrise';

  if (MOUNTAIN_RE.test(txt) && !explicitPerson) kind = 'mountains_sunrise';
  else if (WATER_RE.test(txt) && !explicitPerson) kind = 'water_horizon';
  else if (CITY_RE.test(txt) && !explicitPerson) kind = 'city_skyline';
  else if (DESERT_RE.test(txt) && !explicitPerson) kind = 'desert_dunes';
  else if (FOREST_RE.test(txt) && !explicitPerson) kind = 'forest_mist';
  else if (SPACE_RE.test(txt) && !explicitPerson) kind = 'space_cosmos';
  else if (CELESTIAL_OBJECT_RE.test(shotTxt) && !explicitPerson) kind = 'mountains_sunrise';
  else if (hasPersonCue) kind = 'character_guide';
  else if (MOUNTAIN_RE.test(txt)) kind = 'mountains_sunrise';
  else if (WATER_RE.test(txt)) kind = 'water_horizon';
  else if (mood === 'sunrise' || mood === 'sunset' || mood === 'golden' || mood === 'dawn') kind = 'mountains_sunrise';
  else if (mood === 'neon') kind = 'city_skyline';
  else if (mood === 'night') kind = 'space_cosmos';

  return {
    kind,
    mood,
    hasRain: /\b(rain|rainfall|storm|drizzle|downpour)\b/.test(txt),
    hasBirds: /\b(birds?|flock|eagle|soar)\b/.test(txt) || (kind === 'mountains_sunrise' && (mood === 'sunrise' || mood === 'golden' || mood === 'sunset')),
    hasStars: mood === 'night' || mood === 'dawn' || kind === 'space_cosmos',
    hasPetals: /\b(petal|blossom|sakura|flower|lotus)\b/.test(txt),
    hasBoat: /\b(boat|ship|sail|kayak|canoe)\b/.test(txt),
    hasSunOrMoon: !/\b(no sun|indoor|interior)\b/.test(txt),
    proceduralLabel:
      kind === 'character_guide'
        ? 'Schematic frame guide'
        : `Procedural ${kind.replace(/_/g, ' ')} preview`,
  };
}

function seeded(n: number) {
  const x = Math.sin(n * 12.9898 + 78.233) * 43758.5453;
  return x - Math.floor(x);
}

function hashStr(s: string) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

function skyStops(mood: SceneDescriptor['mood']): [string, string, string, string, string] {
  switch (mood) {
    case 'sunrise':
      return ['#182447', '#4e3f6e', '#c96f6b', '#f2a45a', '#ffe3a3'];
    case 'sunset':
      return ['#1b143b', '#5f2d5e', '#c74c5b', '#f08a4b', '#ffd07d'];
    case 'golden':
      return ['#213a5c', '#5e6b82', '#d48d42', '#f4be64', '#fff0b8'];
    case 'dawn':
      return ['#0f1630', '#2c325c', '#7a587e', '#d68b86', '#f7cca8'];
    case 'night':
      return ['#030612', '#09142c', '#13254a', '#1d3661', '#284573'];
    case 'neon':
      return ['#090418', '#1f0d3d', '#5c185e', '#c22575', '#2dd4bf'];
    case 'overcast':
      return ['#1f252e', '#3c4654', '#5c6878', '#83909e', '#a9b4c0'];
    default:
      return ['#1f508d', '#4985c6', '#88bce8', '#bdddf6', '#e6f2fc'];
  }
}

function ridgePath(ctx: CanvasRenderingContext2D, W: number, baseY: number, amp: number, seed: number, steps: number, shiftX: number) {
  ctx.beginPath();
  ctx.moveTo(-W * 0.25, baseY + amp * 2);
  for (let i = 0; i <= steps; i++) {
    const u = i / steps;
    const x = -W * 0.25 + u * W * 1.5;
    const sample = u * 3.8 + seed * 0.37;
    const n =
      Math.sin(sample * 2.1 + shiftX) * 0.45 +
      Math.sin(sample * 4.7 + seed * 1.3 + shiftX * 0.7) * 0.3 +
      Math.cos(sample * 9.3 + seed * 2.1) * 0.16 +
      (seeded(i * 13 + seed) - 0.5) * 0.12;
    const py = baseY - Math.abs(n) * amp - (1 - Math.abs(u - 0.5) * 1.4) * amp * 0.28;
    ctx.lineTo(x, py);
  }
  ctx.lineTo(W * 1.25, baseY + amp * 2.6);
  ctx.closePath();
}

function cameraOffsets(move: Shot['move'], p: number, W: number, H: number) {
  const c = p - 0.5;
  switch (move) {
    case 'Push in':
      return { zoom: 1.0 + 0.12 * p, dx: 0, dy: 0 };
    case 'Pull out':
      return { zoom: 1.12 - 0.12 * p, dx: 0, dy: 0 };
    case 'Pan left':
    case 'Dolly left':
      return { zoom: 1.08, dx: c * W * 0.08, dy: 0 };
    case 'Pan right':
    case 'Dolly right':
      return { zoom: 1.08, dx: -c * W * 0.08, dy: 0 };
    case 'Tilt up':
    case 'Crane up':
      return { zoom: 1.08, dx: 0, dy: c * H * 0.08 };
    case 'Tilt down':
      return { zoom: 1.08, dx: 0, dy: -c * H * 0.08 };
    case 'Handheld':
      return { zoom: 1.05, dx: Math.sin(p * 28) * W * 0.008, dy: Math.cos(p * 22) * H * 0.006 };
    case 'Orbit':
      return { zoom: 1.1, dx: Math.sin(c * Math.PI) * W * -0.05, dy: 0 };
    default:
      return { zoom: 1.02 + 0.03 * p, dx: 0, dy: 0 };
  }
}

/** Draw a deterministic, brief-grounded procedural Cinema shot frame onto a 2D canvas. */
export function renderCinemaShotToCanvas(
  ctx: CanvasRenderingContext2D,
  shot: Shot,
  _aspect: CinemaAspect,
  progress: number,
  W: number,
  H: number,
  projectLook = '',
): SceneDescriptor {
  const p = Math.max(0, Math.min(1, progress));
  const scene = classifyCinemaScene(shot, projectLook);
  const seed = hashStr(`${shot.id}:${shot.title}:${shot.action}`) % 1000;
  const cam = cameraOffsets(shot.move, p, W, H);
  const stops = skyStops(scene.mood);
  const isNight = scene.mood === 'night' || scene.mood === 'neon' || scene.kind === 'space_cosmos';
  const horizonBase =
    shot.angle === 'Low' ? H * 0.72 : shot.angle === 'High' ? H * 0.38 : H * 0.56;

  ctx.save();
  ctx.clearRect(0, 0, W, H);

  // Camera transform
  ctx.translate(W / 2 + cam.dx, H / 2 + cam.dy);
  ctx.scale(cam.zoom, cam.zoom);
  if (shot.angle === 'Dutch') ctx.rotate((6 * Math.PI) / 180);
  ctx.translate(-W / 2, -H / 2);

  // 1. Multi-stop atmospheric sky
  const sky = ctx.createLinearGradient(0, -H * 0.1, 0, horizonBase + H * 0.22);
  sky.addColorStop(0, stops[0]);
  sky.addColorStop(0.28, stops[1]);
  sky.addColorStop(0.56, stops[2]);
  sky.addColorStop(0.82, stops[3]);
  sky.addColorStop(1, stops[4]);
  ctx.fillStyle = sky;
  ctx.fillRect(-W * 0.2, -H * 0.2, W * 1.4, H * 1.4);

  // 2. Stars (night / dawn / space)
  if (scene.hasStars) {
    const count = scene.kind === 'space_cosmos' ? 140 : 65;
    for (let i = 0; i < count; i++) {
      const sx = seeded(seed + i * 3) * W;
      const sy = seeded(seed + i * 3 + 1) * (scene.kind === 'space_cosmos' ? H : horizonBase * 0.92);
      const sr = (0.7 + seeded(seed + i * 3 + 2) * 1.8) * (Math.min(W, H) / 720);
      const tw = 0.35 + 0.65 * Math.abs(Math.sin(p * Math.PI * 3 + i * 1.7));
      ctx.fillStyle = `rgba(255,250,240,${(tw * (scene.mood === 'dawn' ? 0.5 : 0.85)).toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(sx, sy, sr, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // 3. Sun / Moon with volumetric halo & light shafts
  const sunX = W * (0.38 + seeded(seed + 11) * 0.24) + (p - 0.5) * W * 0.04;
  const sunRiseOffset = scene.mood === 'sunrise' ? (1 - p) * H * 0.09 : scene.mood === 'sunset' ? p * H * 0.07 : 0;
  const sunY = horizonBase - H * (isNight ? 0.24 : 0.06) + sunRiseOffset;
  if (scene.hasSunOrMoon) {
    const discR = Math.min(W, H) * (isNight ? 0.065 : 0.082);
    const halo = ctx.createRadialGradient(sunX, sunY, discR * 0.2, sunX, sunY, discR * 4.8);
    if (isNight) {
      halo.addColorStop(0, 'rgba(240,246,255,0.92)');
      halo.addColorStop(0.25, 'rgba(170,205,255,0.34)');
      halo.addColorStop(1, 'rgba(30,60,120,0)');
    } else {
      halo.addColorStop(0, 'rgba(255,250,224,0.98)');
      halo.addColorStop(0.22, 'rgba(255,205,120,0.58)');
      halo.addColorStop(0.55, 'rgba(240,125,75,0.22)');
      halo.addColorStop(1, 'rgba(240,100,60,0)');
    }
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(sunX, sunY, discR * 4.8, 0, Math.PI * 2);
    ctx.fill();

    // Subtle volumetric light rays on sunrise/sunset/golden
    if (!isNight && scene.mood !== 'overcast') {
      ctx.save();
      ctx.globalAlpha = 0.14;
      ctx.fillStyle = '#ffe9b8';
      for (let r = 0; r < 6; r++) {
        const ang = -Math.PI * 0.85 + r * 0.24 + (p - 0.5) * 0.08;
        ctx.beginPath();
        ctx.moveTo(sunX, sunY);
        ctx.lineTo(sunX + Math.cos(ang - 0.05) * H, sunY + Math.sin(ang - 0.05) * H);
        ctx.lineTo(sunX + Math.cos(ang + 0.05) * H, sunY + Math.sin(ang + 0.05) * H);
        ctx.closePath();
        ctx.fill();
      }
      ctx.restore();
    }

    ctx.fillStyle = isNight ? '#eef4ff' : '#fff8e1';
    ctx.beginPath();
    ctx.arc(sunX, sunY, discR, 0, Math.PI * 2);
    ctx.fill();
  }

  // 4. Drifting layered clouds
  for (let i = 0; i < 6; i++) {
    const cw = W * (0.28 + seeded(seed + i * 7) * 0.28);
    const ch = H * (0.028 + seeded(seed + i * 7 + 1) * 0.024);
    const cx = ((seeded(seed + i * 7 + 2) * W * 1.4 + p * W * (0.08 + i * 0.015)) % (W * 1.5)) - W * 0.25;
    const cy = H * (0.14 + i * 0.055);
    const cg = ctx.createRadialGradient(cx, cy, ch * 0.2, cx, cy, cw * 0.55);
    cg.addColorStop(0, isNight ? 'rgba(130,155,210,0.16)' : 'rgba(255,220,190,0.34)');
    cg.addColorStop(1, 'rgba(255,180,150,0)');
    ctx.fillStyle = cg;
    ctx.beginPath();
    ctx.ellipse(cx, cy, cw * 0.55, ch, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  // 5. Scene-specific layered world geometry
  if (scene.kind === 'mountains_sunrise' || scene.kind === 'desert_dunes') {
    const layers =
      scene.kind === 'desert_dunes'
        ? [
            { y: horizonBase - H * 0.02, amp: H * 0.09, col: '#9c5a38', rim: '#f4ba78', par: 0.12 },
            { y: horizonBase + H * 0.07, amp: H * 0.11, col: '#6d3a22', rim: '#e09655', par: 0.24 },
            { y: horizonBase + H * 0.19, amp: H * 0.13, col: '#3b1e14', rim: '#b86c3d', par: 0.42 },
          ]
        : isNight
          ? [
              { y: horizonBase - H * 0.02, amp: H * 0.15, col: '#182442', rim: '#6c8ec4', par: 0.1 },
              { y: horizonBase + H * 0.06, amp: H * 0.17, col: '#0f172e', rim: '#486599', par: 0.22 },
              { y: horizonBase + H * 0.17, amp: H * 0.18, col: '#080c1a', rim: '#2a3d66', par: 0.38 },
            ]
          : [
              { y: horizonBase - H * 0.01, amp: H * 0.16, col: '#6e4e6e', rim: '#ffc88e', par: 0.1 },
              { y: horizonBase + H * 0.065, amp: H * 0.18, col: '#3d2c4a', rim: '#f29f64', par: 0.22 },
              { y: horizonBase + H * 0.18, amp: H * 0.19, col: '#1b1429', rim: '#c46c56', par: 0.4 },
            ];

    layers.forEach((ly, idx) => {
      ridgePath(ctx, W, ly.y, ly.amp, seed + idx * 17, 22, (p - 0.5) * ly.par);
      ctx.fillStyle = ly.col;
      ctx.fill();
      ctx.strokeStyle = ly.rim;
      ctx.globalAlpha = idx === 0 ? 0.42 : idx === 1 ? 0.32 : 0.22;
      ctx.lineWidth = Math.max(1.5, Math.min(W, H) * 0.004);
      ctx.stroke();
      ctx.globalAlpha = 1;

      // Soft valley mist band between mountain layers
      const mist = ctx.createLinearGradient(0, ly.y - H * 0.04, 0, ly.y + H * 0.12);
      mist.addColorStop(0, 'rgba(255,215,180,0)');
      mist.addColorStop(0.5, isNight ? 'rgba(140,175,230,0.12)' : 'rgba(255,212,170,0.18)');
      mist.addColorStop(1, 'rgba(255,215,180,0)');
      ctx.fillStyle = mist;
      ctx.fillRect(-W * 0.2, ly.y - H * 0.04, W * 1.4, H * 0.16);
    });
  } else if (scene.kind === 'water_horizon') {
    const water = ctx.createLinearGradient(0, horizonBase, 0, H * 1.15);
    water.addColorStop(0, isNight ? '#1c2b4f' : stops[2]);
    water.addColorStop(0.45, isNight ? '#0d1832' : '#24344d');
    water.addColorStop(1, '#050814');
    ctx.fillStyle = water;
    ctx.fillRect(-W * 0.2, horizonBase, W * 1.4, H * 0.65);

    // Distant ridge behind water
    ridgePath(ctx, W, horizonBase, H * 0.06, seed + 5, 16, (p - 0.5) * 0.1);
    ctx.fillStyle = isNight ? '#0c1328' : '#2c253d';
    ctx.fill();

    // Animated shimmer reflections
    for (let i = 0; i < 28; i++) {
      const prog = i / 28;
      const ry = horizonBase + prog * (H - horizonBase) * 0.95;
      const rw = (W * 0.07 + prog * W * 0.34) * (0.72 + 0.28 * Math.sin(p * 12 + i * 0.9));
      const rx = sunX + Math.sin(p * 9 + i * 0.7) * W * 0.015;
      ctx.fillStyle = isNight ? `rgba(210,228,255,${(0.32 * (1 - prog * 0.65)).toFixed(3)})` : `rgba(255,224,162,${(0.42 * (1 - prog * 0.6)).toFixed(3)})`;
      ctx.fillRect(rx - rw / 2, ry, rw, 2 + prog * 3);
    }

    if (scene.hasBoat) {
      const bx = W * (0.28 + p * 0.42);
      const by = horizonBase + (H - horizonBase) * 0.32 + Math.sin(p * 10) * 3;
      ctx.fillStyle = '#070914';
      ctx.beginPath();
      ctx.moveTo(bx - W * 0.09, by);
      ctx.quadraticCurveTo(bx, by + H * 0.025, bx + W * 0.09, by - H * 0.008);
      ctx.quadraticCurveTo(bx, by + H * 0.006, bx - W * 0.09, by);
      ctx.fill();
    }
  } else if (scene.kind === 'city_skyline') {
    const count = 18;
    for (let i = 0; i < count; i++) {
      const bw = W / count * (0.85 + seeded(seed + i * 5) * 0.65);
      const bh = H * (0.14 + seeded(seed + i * 5 + 1) * 0.36);
      const bx = (i / count) * W - bw * 0.1 + (p - 0.5) * W * 0.03;
      const by = H - bh;
      ctx.fillStyle = i % 2 === 0 ? '#0c0d18' : '#141729';
      ctx.fillRect(bx, by, bw, bh);
      // Warm/neon windows
      for (let wy = by + 12; wy < H - 16; wy += 16) {
        for (let wx = bx + 6; wx < bx + bw - 8; wx += 11) {
          if (seeded(i * 100 + wy + wx) > 0.52) {
            ctx.fillStyle = scene.mood === 'neon' && seeded(wx * 3 + wy) > 0.6 ? 'rgba(255,90,220,0.75)' : 'rgba(255,220,145,0.68)';
            ctx.fillRect(wx, wy, 4.5, 6);
          }
        }
      }
    }
  } else if (scene.kind === 'forest_mist') {
    ridgePath(ctx, W, horizonBase, H * 0.1, seed + 3, 18, (p - 0.5) * 0.12);
    ctx.fillStyle = isNight ? '#0c1c1a' : '#243c32';
    ctx.fill();
    for (let i = 0; i < 16; i++) {
      const tx = (i / 15) * W * 1.1 - W * 0.05;
      const th = H * (0.28 + seeded(seed + i * 9) * 0.28);
      const tw = W * (0.04 + seeded(seed + i * 9 + 1) * 0.035);
      ctx.fillStyle = i % 2 === 0 ? '#0a1614' : '#132620';
      ctx.beginPath();
      ctx.moveTo(tx, H - th);
      ctx.lineTo(tx - tw, H);
      ctx.lineTo(tx + tw, H);
      ctx.closePath();
      ctx.fill();
    }
  }

  // 6. Atmospheric particles: birds / rain / dust motes / petals
  if (scene.hasBirds) {
    ctx.strokeStyle = isNight ? 'rgba(220,235,255,0.45)' : 'rgba(35,22,38,0.58)';
    ctx.lineWidth = Math.max(1.4, Math.min(W, H) * 0.0028);
    for (let b = 0; b < 5; b++) {
      const bx = W * (0.18 + ((b * 0.17 + p * 0.24) % 0.85));
      const by = horizonBase - H * (0.14 + seeded(seed + b * 4) * 0.18) + Math.sin(p * 12 + b) * 6;
      const wing = 5 + Math.sin(p * 24 + b * 1.9) * 4;
      const span = Math.max(7, Math.min(W, H) * 0.016);
      ctx.beginPath();
      ctx.moveTo(bx - span, by - wing);
      ctx.quadraticCurveTo(bx - span * 0.4, by - wing * 0.8, bx, by);
      ctx.quadraticCurveTo(bx + span * 0.4, by - wing * 0.8, bx + span, by - wing);
      ctx.stroke();
    }
  }
  if (scene.hasRain) {
    ctx.strokeStyle = 'rgba(205,225,255,0.34)';
    ctx.lineWidth = 1.2;
    for (let r = 0; r < 70; r++) {
      const rx = seeded(seed + r * 5) * W;
      const ry = ((seeded(seed + r * 5 + 1) * H + p * H * 2.4) % (H + 60)) - 30;
      ctx.beginPath();
      ctx.moveTo(rx, ry);
      ctx.lineTo(rx - 6, ry + 26);
      ctx.stroke();
    }
  }
  if (scene.hasPetals) {
    for (let k = 0; k < 18; k++) {
      const px = ((seeded(seed + k * 6) * W + p * W * 0.2) % (W + 40)) - 20;
      const py = ((seeded(seed + k * 6 + 1) * H + p * H * 0.9) % (H + 40)) - 20;
      ctx.save();
      ctx.translate(px, py);
      ctx.rotate(p * 4 + k);
      ctx.fillStyle = 'rgba(255,175,215,0.72)';
      ctx.beginPath();
      ctx.ellipse(0, 0, 6, 3, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  }

  // Subtle floating warm dust motes
  for (let m = 0; m < 24; m++) {
    const mx = seeded(seed + m * 11) * W;
    const my = ((seeded(seed + m * 11 + 1) * H - p * H * 0.14) % H + H) % H;
    const al = 0.2 + 0.4 * Math.abs(Math.sin(p * 8 + m));
    ctx.fillStyle = isNight ? `rgba(180,215,255,${al.toFixed(3)})` : `rgba(255,236,186,${al.toFixed(3)})`;
    ctx.beginPath();
    ctx.arc(mx, my, 1.5 + seeded(m) * 2, 0, Math.PI * 2);
    ctx.fill();
  }

  ctx.restore();

  // 7. Gentle cinema vignette
  const vig = ctx.createRadialGradient(W / 2, H / 2, Math.min(W, H) * 0.35, W / 2, H / 2, Math.max(W, H) * 0.78);
  vig.addColorStop(0, 'rgba(0,0,0,0)');
  vig.addColorStop(1, 'rgba(0,0,0,0.42)');
  ctx.fillStyle = vig;
  ctx.fillRect(0, 0, W, H);

  return scene;
}
