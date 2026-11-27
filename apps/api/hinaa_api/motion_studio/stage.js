/* Frame-clocked compositor (v1 + v2). All motion is a pure function of time; media seeking is awaited. */
const C = COMPOSITION, W = C.width, H = C.height;
const canvas = document.getElementById('motion'), main = canvas.getContext('2d');
const surfaces = [document.createElement('canvas'), document.createElement('canvas'), document.createElement('canvas')];
surfaces.forEach(c => { c.width = W; c.height = H; });
const contexts = surfaces.map(c => c.getContext('2d'));
const starts = []; let total = 0;
C.scenes.forEach(s => { starts.push(total); total += s.duration; });
const clamp = v => Math.max(0, Math.min(1, v));
const lerp = (a, b, p) => a + (b - a) * p;
function ease(x, kind = 'cubic') {
  const p = clamp(x);
  if (kind === 'linear') return p;
  if (kind === 'expo') return p >= 1 ? 1 : 1 - 2 ** (-10 * p);
  if (kind === 'spring') return p >= 1 ? 1 : 1 - Math.exp(-7 * p) * Math.cos(10 * p);
  if (kind === 'sineInOut') return -(Math.cos(Math.PI * p) - 1) / 2;
  if (kind === 'quintOut') return 1 - Math.pow(1 - p, 5);
  if (kind === 'circInOut') return p < 0.5 ? (1 - Math.sqrt(1 - Math.pow(2 * p, 2))) / 2 : (Math.sqrt(1 - Math.pow(-2 * p + 2, 2)) + 1) / 2;
  if (kind === 'expoInOut') return p <= 0 ? 0 : p >= 1 ? 1 : p < 0.5 ? Math.pow(2, 20 * p - 10) / 2 : (2 - Math.pow(2, -20 * p + 10)) / 2;
  if (kind === 'backOut') { const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2); }
  if (kind === 'bounceOut') {
    const n1 = 7.5625, d1 = 2.75;
    if (p < 1 / d1) return n1 * p * p;
    if (p < 2 / d1) { const q = p - 1.5 / d1; return n1 * q * q + 0.75; }
    if (p < 2.5 / d1) { const q = p - 2.25 / d1; return n1 * q * q + 0.9375; }
    const q = p - 2.625 / d1; return n1 * q * q + 0.984375;
  }
  return p * p * (3 - 2 * p);
}
const hash = n => { const f = Math.sin(n * 127.1 + 37.7) * 43758.5453; return f - Math.floor(f); };
const shaped = text => /[\p{Script=Devanagari}\p{Script=Arabic}\p{Script=Bengali}\p{Script=Thai}]/u.test(text);
function clusters(text) {
  if (!Intl.Segmenter) return [text];
  return Array.from(new Intl.Segmenter(undefined, {granularity:'grapheme'}).segment(text), s => s.segment);
}
function units(text, words) {
  return (words || shaped(text)) ? text.match(/\S+\s*/gu) || [text] : clusters(text);
}
function face(layer) {
  return layer.font === 'serif' ? 'Georgia, "Noto Serif Devanagari", serif' :
    layer.font === 'mono' ? '"DejaVu Sans Mono", monospace' :
    '"Arial Narrow", "DejaVu Sans", "Noto Sans Devanagari", sans-serif';
}
function accentAt(time) {
  let pulse = 0;
  for (const t of (C.accents || [])) if (time >= t && time-t < .32) pulse = Math.max(pulse, Math.exp(-(time-t)*18));
  return pulse;
}
function keyPose(layer, t) {
  const ks = layer.keyframes || [];
  if (!ks.length) return {x:0,y:0,scale:1,rotation:0,opacity:1};
  if (t <= ks[0].time) return ks[0];
  if (t >= ks[ks.length-1].time) return ks[ks.length-1];
  let b = 1; while (ks[b].time < t) b++;
  const a = ks[b-1], z = ks[b], p = ease((t-a.time)/(z.time-a.time), z.ease);
  const out = {};
  ['x','y','scale','rotation','opacity'].forEach(k => out[k] = lerp(a[k], z[k], p));
  return out;
}

const media = new Map();
const mediaKey = layer => layer.kind === 'video' ? layer : layer.src;
window.__motionReady = (async () => {
  const promises = [];
  for (const scene of C.scenes) for (const layer of scene.layers) {
    if (!layer.src || media.has(mediaKey(layer))) continue;
    const isVideo = layer.kind === 'video';
    const item = isVideo ? document.createElement('video') : new Image();
    if (isVideo) { item.muted = true; item.preload = 'auto'; item.playsInline = true; }
    media.set(mediaKey(layer), item);
    promises.push(new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Motion asset loading timed out')), 20000);
      item.addEventListener(isVideo ? 'loadeddata' : 'load', () => { clearTimeout(timer); resolve(); }, {once:true});
      item.addEventListener('error', () => { clearTimeout(timer); reject(new Error('Motion asset cannot be decoded')); }, {once:true});
      item.src = C.media_assets[layer.src];
    }));
  }
  await Promise.all(promises);
  await document.fonts.ready;
})();

async function seekMedia(indices, time) {
  const desired = new Map();
  for (const index of indices) {
    const scene = C.scenes[index], local = Math.max(0, Math.min(scene.duration-.00001, time-starts[index]));
    for (const l of scene.layers) {
      if (l.kind !== 'video' || local < l.start || local >= (l.end ?? scene.duration)) continue;
      const item = media.get(mediaKey(l));
      const target = Math.max(0, Math.min(item.duration-0.002, l.media_start + (local-l.start)*l.playback_rate));
      if (desired.has(item) && Math.abs(desired.get(item)-target) > 0.002) throw new Error('Use distinct video sources for overlapping layers with different trims');
      desired.set(item, target);
    }
  }
  await Promise.all(Array.from(desired, ([item, target]) => new Promise((resolve, reject) => {
    if (Math.abs(item.currentTime-target) < 0.0005 && item.readyState >= 2) { resolve(); return; }
    const timer = setTimeout(() => { item.removeEventListener('seeked', done); reject(new Error('Video frame seek timed out')); }, 10000);
    function done() { clearTimeout(timer); resolve(); }
    item.addEventListener('seeked', done, {once:true}); item.currentTime = target;
  })));
}

function wrapLinesToMax(ctx, text, px, tracking, maxW, maxLines) {
  const rawLines = text.split('\n');
  const wrapped = [];
  const measureLine = s => ctx.measureText(s).width + (shaped(s) ? 0 : Math.max(0, clusters(s).length - 1) * px * tracking);
  for (const raw of rawLines) {
    if (measureLine(raw) <= maxW || !/\s/.test(raw) || wrapped.length >= maxLines) {
      wrapped.push(raw);
      continue;
    }
    const words = raw.trim().split(/\s+/);
    let current = '';
    for (const w of words) {
      const cand = current ? `${current} ${w}` : w;
      if (!current || measureLine(cand) <= maxW || wrapped.length >= maxLines - 1) {
        current = cand;
      } else {
        wrapped.push(current);
        current = w;
      }
    }
    if (current) wrapped.push(current);
  }
  return wrapped.slice(0, maxLines);
}

function textLayout(ctx, layer) {
  let px = W * layer.size;
  const max = Math.min(W*layer.max_width, layer.align === 'left' ? W*(1-C.safe_margin-layer.x) :
    layer.align === 'right' ? W*(layer.x-C.safe_margin) : W*2*Math.min(layer.x-C.safe_margin, 1-C.safe_margin-layer.x));
  if (max <= 0) throw new Error('Text anchor falls outside safe margins');
  ctx.font = `${layer.weight} ${px}px ${face(layer)}`;
  const lines = wrapLinesToMax(ctx, layer.text, px, layer.tracking, max * 1.15, 4);
  const widths = lines.map(s => ctx.measureText(s).width + (shaped(s) ? 0 : Math.max(0,clusters(s).length-1)*px*layer.tracking));
  const scale = Math.min(1, max/Math.max(1,...widths)); px *= scale;
  ctx.font = `${layer.weight} ${px}px ${face(layer)}`;
  const lineHeight = px*1.12;
  const safeTop = H*C.safe_margin, safeBottom = H*(1-C.safe_margin);
  let y0 = H*layer.y-(lines.length-1)*lineHeight/2;
  y0 = Math.max(safeTop+px*.5, Math.min(safeBottom-px*.5-(lines.length-1)*lineHeight,y0));
  return {px, lines, lineHeight, y0};
}

function glyph(ctx, text, x, y, layer, spanW, px) {
  const te = layer.text_effect;
  ctx.save();
  if (te && te.shadow_color && te.shadow_blur > 0) {
    ctx.shadowColor = te.shadow_color;
    ctx.shadowBlur = te.shadow_blur;
  }
  if (te && te.gradient && te.gradient.length >= 2) {
    const grad = ctx.createLinearGradient(x, y - (px || 40) * 0.5, x + Math.max(12, spanW || 120), y + (px || 40) * 0.5);
    te.gradient.forEach((hex, idx) => grad.addColorStop(idx / (te.gradient.length - 1), hex));
    ctx.fillStyle = grad;
  } else {
    ctx.fillStyle = layer.color;
  }
  if (te && te.outline_width > 0) {
    ctx.strokeStyle = te.outline_color || layer.stroke;
    ctx.lineWidth = te.outline_width;
    ctx.lineJoin = 'round';
    ctx.strokeText(text, x, y);
  }
  if (layer.outline) {
    ctx.strokeStyle = layer.stroke;
    ctx.lineWidth = Math.max(1.4, W * .0019);
    ctx.strokeText(text, x, y);
  } else {
    ctx.fillText(text, x, y);
  }
  ctx.restore();
}

function applyTransform3D(ctx, l, cx, cy) {
  const t3 = l.transform_3d;
  if (!t3) return;
  const persp = Math.max(120, t3.perspective || 900);
  const rxRad = (t3.rx || 0) * Math.PI / 180;
  const ryRad = (t3.ry || 0) * Math.PI / 180;
  const rzRad = (t3.rz || 0) * Math.PI / 180;
  const z = Math.max(-persp * 0.85, Math.min(persp * 0.85, t3.z || 0));
  const pScale = clamp(persp / Math.max(80, persp - z)) * 1.4;
  const sx = Math.max(0.08, Math.cos(ryRad) * pScale);
  const sy = Math.max(0.08, Math.cos(rxRad) * pScale);
  const skewX = Math.sin(ryRad) * 0.35;
  const skewY = -Math.sin(rxRad) * 0.35;
  ctx.translate(cx, cy);
  if (rzRad !== 0) ctx.rotate(rzRad);
  ctx.transform(sx, skewY, skewX, sy, 0, 0);
  ctx.translate(-cx, -cy);
}

function randomOrderRank(count, seedBase) {
  const pairs = [];
  for (let i = 0; i < count; i++) pairs.push([i, hash(i * 17.3 + seedBase)]);
  pairs.sort((a, b) => a[1] - b[1]);
  const rank = new Array(count);
  pairs.forEach(([origIdx], order) => { rank[origIdx] = order; });
  return rank;
}

function textLayer(ctx, l, time, duration) {
  const {px,lines,lineHeight,y0} = textLayout(ctx,l);
  ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillStyle = l.color;
  const pg = l.per_glyph;
  const usePerGlyph = pg && pg.mode !== 'none';
  const v2SeparateMotions = ['word_reveal','letter_stagger','typewriter','wave_in'];
  let sequence = 0;
  lines.forEach((line, li) => {
    const forceWord = l.motion === 'word_reveal' || (usePerGlyph && pg.by === 'word');
    const separate = usePerGlyph || v2SeparateMotions.includes(l.motion) || ((l.tracking !== 0 || l.motion === 'tracking') && !shaped(line));
    const chunks = separate ? units(line, forceWord) : [line];
    const rankMap = (usePerGlyph && pg.random_order) ? randomOrderRank(chunks.length, li * 13 + 7) : null;
    const spacing = shaped(line) ? 0 : px*l.tracking;
    const widths = chunks.map(s => ctx.measureText(s).width);
    const lineWidth = widths.reduce((a,b)=>a+b,0)+spacing*(chunks.length-1);
    let x = W*l.x - (l.align === 'center' ? lineWidth/2 : l.align === 'right' ? lineWidth : 0);
    for (let i=0;i<chunks.length;i++,sequence++) {
      const seqIdx = rankMap ? rankMap[i] : sequence;
      const stepStagger = usePerGlyph ? pg.stagger_s : l.stagger;
      const delay = (l.unit_times && l.unit_times.length) ? (l.unit_times[sequence] ?? duration) : seqIdx * stepStagger;
      const raw = separate ? (time-delay)/l.entrance : time/l.entrance;
      const p = ease(raw,'expo');
      if (raw<0) { x+=widths[i]+spacing; continue; }
      const y = y0+li*lineHeight;
      ctx.save();
      if (l.motion === 'mask_rise' || l.motion === 'word_reveal') {
        ctx.beginPath();ctx.rect(x-5,y-px*.65,widths[i]+10,px*1.3);ctx.clip();
        ctx.translate(0,(1-p)*px*1.25);
      } else if (l.motion === 'letter_stagger') {
        ctx.globalAlpha *= clamp(raw*2); ctx.translate(0,(1-p)*px*.8);
        ctx.translate(x+widths[i]/2,y);ctx.rotate((1-p)*-.22);ctx.translate(-x-widths[i]/2,-y);
      } else if (l.motion === 'tracking') {
        ctx.translate((i-(chunks.length-1)/2)*(1-p)*px*.7,0);ctx.globalAlpha *= p;
      } else if (l.motion === 'perspective') {
        ctx.translate(x,y);ctx.transform(1,0,(1-p)*.65,Math.max(.03,p),0,0);ctx.translate(-x,-y);
      } else if (l.motion === 'blur_rise') {
        const blurPx = (1 - p) * px * 0.1;
        if (blurPx > 0.35) ctx.filter = `blur(${blurPx.toFixed(2)}px)`;
        ctx.globalAlpha*=p;ctx.translate(0,(1-p)*px*.5);
      } else if (l.motion === 'typewriter' && raw < .1) {
        ctx.restore();x+=widths[i]+spacing;continue;
      } else if (l.motion === 'scale_pop') {
        const pop = ease(raw,'spring');ctx.translate(x+widths[i]/2,y);ctx.scale(Math.max(.01,pop),Math.max(.01,pop));ctx.translate(-x-widths[i]/2,-y);
      } else if (l.motion === 'blinds') {
        const bands = 4, bw = (widths[i] + 12) / bands;
        ctx.beginPath();
        for (let b = 0; b < bands; b++) ctx.rect(x - 6 + b * bw, y - px * 0.7, bw * clamp(p * 1.15 - b * 0.04), px * 1.4);
        ctx.clip();
      } else if (l.motion === 'flip_up') {
        const fp = ease(raw, 'quintOut');
        ctx.globalAlpha *= clamp(fp * 1.2);
        ctx.translate(x + widths[i] / 2, y);
        ctx.transform(1, 0, (1 - fp) * 0.25, Math.max(0.04, fp), 0, (1 - fp) * px * 0.35);
        ctx.translate(-x - widths[i] / 2, -y);
      } else if (l.motion === 'scale_blur_in') {
        const sb = ease(raw, 'expo');
        const sVal = lerp(1.55, 1.0, sb);
        ctx.globalAlpha *= clamp(sb * 1.15);
        const sbBlur = (1 - sb) * Math.max(4, px * 0.14);
        if (sbBlur > 0.35) ctx.filter = `blur(${sbBlur.toFixed(2)}px)`;
        ctx.translate(x + widths[i] / 2, y);
        ctx.scale(sVal, sVal);
        ctx.translate(-x - widths[i] / 2, -y);
      } else if (l.motion === 'slice_in') {
        const sp = ease(raw, 'quintOut');
        const shift = (1 - sp) * W * 0.14;
        ctx.globalAlpha *= clamp(sp * 1.25);
        ctx.save(); ctx.beginPath(); ctx.rect(0, y - px * 0.8, W, px * 0.8); ctx.clip();
        glyph(ctx, chunks[i], x - shift, y, l, widths[i], px); ctx.restore();
        ctx.save(); ctx.beginPath(); ctx.rect(0, y, W, px * 0.8); ctx.clip();
        glyph(ctx, chunks[i], x + shift, y, l, widths[i], px); ctx.restore();
        ctx.restore(); x += widths[i] + spacing; continue;
      } else if (l.motion === 'wave_in') {
        const wp = ease(raw, 'sineInOut');
        ctx.globalAlpha *= clamp(wp * 1.3);
        ctx.translate(0, Math.sin(wp * Math.PI * 1.5 + sequence * 0.55) * (1 - wp) * px * 0.7);
      }

      if (usePerGlyph) {
        if (pg.mode === 'wave') {
          ctx.translate(0, Math.sin(time * 4.5 + i * 0.7) * px * 0.08 * clamp(raw));
        } else if (pg.mode === 'elastic') {
          const ep = ease(raw, 'backOut');
          ctx.translate(x + widths[i] / 2, y);
          ctx.scale(Math.max(0.05, ep), Math.max(0.05, ep));
          ctx.translate(-x - widths[i] / 2, -y);
        } else if (pg.mode === 'glitch' && raw < 0.75) {
          const gx = (hash(Math.floor(time * 24) + i * 11) - 0.5) * px * 0.14;
          const gy = (hash(Math.floor(time * 24) + i * 29) - 0.5) * px * 0.08;
          ctx.translate(gx, gy);
        }
      }

      if (l.motion === 'slash') {
        const split = Math.max(0,Math.sin(clamp((time-.65)/.55)*Math.PI))*px*.12;
        ctx.save();ctx.beginPath();ctx.rect(x-5,y-px,widths[i]+10,px);ctx.clip();glyph(ctx,chunks[i],x-split,y,l,widths[i],px);ctx.restore();
        ctx.save();ctx.beginPath();ctx.rect(x-5,y,widths[i]+10,px);ctx.clip();glyph(ctx,chunks[i],x+split,y,l,widths[i],px);ctx.restore();
      } else glyph(ctx,chunks[i],x,y,l,widths[i],px);
      ctx.restore();x+=widths[i]+spacing;
    }
  });
}

function drawParticlesLayer(ctx, l, local, global, pulse) {
  const count = Math.max(0, l.particle_count ?? 24);
  if (!count) return;
  const preset = l.particle_preset || 'sparks';
  const progress = clamp(local / Math.max(0.05, l.entrance));
  ctx.save();
  for (let i = 0; i < count; i++) {
    const r1 = hash(i * 11.3 + 3), r2 = hash(i * 23.7 + 9), r3 = hash(i * 37.1 + 17);
    let px = ((r1 + Math.sin(global * (0.4 + r3) + i) * 0.04) * W);
    let py;
    if (preset === 'sparks') {
      py = ((r2 - global * (0.18 + r3 * 0.25)) % 1 + 1) % 1 * H;
      ctx.fillStyle = i % 3 === 0 ? '#fde68a' : l.color;
    } else if (preset === 'snow') {
      px = ((r1 + Math.sin(global * 0.9 + i) * 0.025) % 1 + 1) % 1 * W;
      py = ((r2 + global * (0.06 + r3 * 0.08)) % 1) * H;
      ctx.fillStyle = '#f8fafc';
    } else if (preset === 'sakura') {
      px = ((r1 + global * 0.04 + Math.sin(global * 1.4 + i) * 0.03) % 1 + 1) % 1 * W;
      py = ((r2 + global * (0.07 + r3 * 0.09)) % 1) * H;
      ctx.fillStyle = i % 2 === 0 ? '#fbcfe8' : '#f472b6';
    } else if (preset === 'confetti') {
      const palette = ['#38bdf8', '#f472b6', '#facc15', '#34d399', '#a78bfa'];
      px = ((r1 + Math.sin(global * 1.8 + i) * 0.03) % 1 + 1) % 1 * W;
      py = ((r2 + global * (0.12 + r3 * 0.14)) % 1) * H;
      ctx.fillStyle = palette[i % palette.length];
    } else {
      py = ((r2 - global * (0.04 + r3 * 0.06)) % 1 + 1) % 1 * H;
      ctx.fillStyle = l.color;
    }
    const rad = Math.max(1.2, (1.5 + r3 * 4.5) * (W / 1080) * (1 + pulse * 0.35));
    ctx.globalAlpha = progress * (0.35 + 0.55 * r1);
    ctx.save();
    ctx.translate(px, py);
    if (preset === 'sakura' || preset === 'confetti') {
      ctx.rotate(global * (1.2 + r2 * 2.2) + i);
      ctx.fillRect(-rad * 1.3, -rad * 0.7, rad * 2.6, rad * 1.4);
    } else {
      ctx.beginPath(); ctx.arc(0, 0, rad, 0, Math.PI * 2); ctx.fill();
    }
    ctx.restore();
  }
  ctx.restore();
}

function paintLayer(ctx, l, local, duration, global, scene, ghostFactor = 1.0) {
  if (local<l.start || local>=(l.end ?? duration)) return;
  const t = local-l.start, span=(l.end ?? duration)-l.start, k=keyPose(l,t);
  const ending = l.end != null ? clamp((span-t)/Math.min(.18,span*.1)) : 1.0;
  const parallaxMult = 1 + ((scene && scene.camera_parallax) || 0) * 6.0;
  ctx.save(); ctx.globalCompositeOperation=l.blend;ctx.globalAlpha=l.opacity*k.opacity*ending*ghostFactor;
  const pulse = accentAt(global);
  ctx.translate(k.x*W + Math.sin(global*.7)*l.depth*W*.012*parallaxMult, k.y*H + Math.cos(global*.65)*l.depth*H*.006*parallaxMult);
  ctx.translate(l.x*W,l.y*H);ctx.rotate(k.rotation*Math.PI/180);ctx.scale(k.scale,k.scale);ctx.translate(-l.x*W,-l.y*H);
  applyTransform3D(ctx, l, l.x * W, l.y * H);
  if (l.kind === 'text') textLayer(ctx,l,t,span);
  else if (l.kind === 'particles') drawParticlesLayer(ctx, l, t, global, pulse);
  else if (l.kind === 'image' || l.kind === 'video') {
    const item=media.get(mediaKey(l)), iw=item.videoWidth || item.naturalWidth, ih=item.videoHeight || item.naturalHeight;
    const bw=W*l.size,bh=H*l.height;
    const scale=(l.fit === 'cover' ? Math.max : Math.min)(bw/iw,bh/ih);
    ctx.beginPath();ctx.rect(l.x*W-bw/2,l.y*H-bh/2,bw,bh);ctx.clip();
    ctx.drawImage(item,l.x*W-iw*scale/2,l.y*H-ih*scale/2,iw*scale,ih*scale);
  } else {
    const p=ease(t/l.entrance,'expo'),x=l.x*W,y=l.y*H;
    ctx.strokeStyle=l.stroke;ctx.fillStyle=l.color;ctx.lineWidth=Math.max(1.5,W*.002);
    if(l.kind==='rect')ctx.fillRect(x-W*l.size/2,y-H*l.height/2,W*l.size*p,H*l.height);
    if(l.kind==='line'){ctx.beginPath();ctx.moveTo(x-W*l.size/2,y);ctx.lineTo(x-W*l.size/2+W*l.size*p,y);ctx.stroke();}
    if(l.kind==='ring'){ctx.beginPath();ctx.ellipse(x,y,W*l.size*(1+pulse*.04)/2,H*l.height/2,0,-Math.PI/2,-Math.PI/2+Math.PI*2*p);ctx.stroke();}
    if(l.kind==='poly' && l.points && l.points.length >= 3) {
      ctx.beginPath();
      l.points.forEach(([pxNorm, pyNorm], idx) => {
        const vx = pxNorm * W, vy = pyNorm * H;
        if (idx === 0) ctx.moveTo(vx, vy); else ctx.lineTo(vx, vy);
      });
      ctx.closePath();
      ctx.globalAlpha *= p;
      if (l.outline) ctx.stroke();
      else ctx.fill();
    }
  }
  ctx.restore();
}

function drawAtmosphereBg(ctx, s, global, hit) {
  if (s.atmosphere === 'none') return;
  ctx.save();
  const rg = ctx.createRadialGradient(W*0.5, H*0.42, 8, W*0.5, H*0.44, Math.max(W,H)*0.72);
  rg.addColorStop(0, s.accent);
  rg.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.globalAlpha = 0.14 + hit * 0.14;
  ctx.fillStyle = rg;
  ctx.fillRect(0, 0, W, H);
  if (s.atmosphere === 'grid' || s.atmosphere === 'dust' || s.atmosphere === 'embers') {
    ctx.strokeStyle = s.accent;
    ctx.globalAlpha = (s.atmosphere === 'grid' ? 0.14 : 0.055) + hit * 0.05;
    ctx.lineWidth = s.atmosphere === 'grid' ? 1.5 : 1;
    const horizon = H * 0.7;
    for (let gi = -8; gi <= 8; gi++) {
      ctx.beginPath(); ctx.moveTo(W*0.5 + gi*W*0.032, horizon); ctx.lineTo(W*0.5 + gi*W*0.24, H + 40); ctx.stroke();
    }
    if (s.atmosphere === 'grid') {
      const scroll = (global * 0.55) % 1;
      for (let r = 0; r < 8; r++) {
        const yy = horizon + (H - horizon) * Math.pow((r + scroll) / 8, 1.7);
        ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(W, yy); ctx.stroke();
      }
    }
  } else if (s.atmosphere === 'stars') {
    for (let si = 0; si < 72; si++) {
      const sx = hash(si * 7.1 + 1) * W;
      const sy = hash(si * 13.7 + 5) * H;
      const tw = 0.25 + 0.75 * Math.abs(Math.sin(global * (1.2 + hash(si) * 2.5) + si));
      ctx.fillStyle = si % 5 === 0 ? s.accent : '#f8fafc';
      ctx.globalAlpha = tw * 0.55;
      ctx.beginPath(); ctx.arc(sx, sy, 0.9 + hash(si + 41) * (W * 0.0022), 0, Math.PI * 2); ctx.fill();
    }
  } else if (s.atmosphere === 'bokeh') {
    for (let bi = 0; bi < 18; bi++) {
      const bx = ((hash(bi * 3.3 + 2) + Math.sin(global * 0.25 + bi) * 0.06) * W);
      const by = ((hash(bi * 8.1 + 9) + Math.cos(global * 0.22 + bi) * 0.06) * H);
      const br = (0.025 + 0.055 * hash(bi + 17)) * Math.min(W, H);
      const bg = ctx.createRadialGradient(bx, by, br * 0.1, bx, by, br);
      bg.addColorStop(0, s.accent); bg.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.globalAlpha = 0.16 + hit * 0.08;
      ctx.fillStyle = bg; ctx.beginPath(); ctx.arc(bx, by, br, 0, Math.PI * 2); ctx.fill();
    }
  }
  ctx.restore();
}

function drawAtmosphereFg(ctx, s, local, global, hit) {
  if (s.atmosphere === 'rain') {
    ctx.save(); ctx.strokeStyle = s.accent; ctx.lineWidth = Math.max(1, W * 0.0014);
    for (let i = 0; i < 65; i++) {
      const x = ((hash(i * 5 + 3) * W) + global * 90) % W;
      const y = ((hash(i * 19 + 7) + global * (0.9 + hash(i) * 0.5)) % 1) * H;
      const len = H * (0.025 + hash(i + 2) * 0.03);
      ctx.globalAlpha = 0.18 + hash(i + 9) * 0.28;
      ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + len * 0.18, y + len); ctx.stroke();
    }
    ctx.restore();
  } else if (s.atmosphere !== 'none' && s.atmosphere !== 'stars' && s.atmosphere !== 'bokeh') {
    ctx.save(); ctx.fillStyle = s.accent;
    for (let i = 0; i < 44; i++) {
      const x = (hash(i)*W + Math.sin(global*.45+i)*W*.018) % W;
      const y = ((hash(i+31)*H - global*(12+i%9*5))%H + H) % H;
      const rad = i%9===0 ? (7+hash(i+13)*14) : (1+hash(i+13)*W*.0022);
      ctx.globalAlpha = (i%9===0 ? 0.055 : (0.12+hash(i+90)*0.36)) * (s.atmosphere==='dust' ? 0.55 : 1);
      ctx.beginPath(); ctx.arc(x,y,rad,0,Math.PI*2); ctx.fill();
    }
    ctx.restore();
  }
  const vigStrength = (s.vignette && s.vignette > 0) ? s.vignette : (s.atmosphere !== 'none' ? 0.52 : 0);
  if (vigStrength > 0) {
    const vig = ctx.createRadialGradient(W*0.5, H*0.46, Math.min(W,H)*0.22, W*0.5, H*0.5, Math.max(W,H)*0.75);
    vig.addColorStop(0,'rgba(0,0,0,0)'); vig.addColorStop(1,`rgba(0,0,0,${clamp(vigStrength)})`);
    ctx.fillStyle=vig; ctx.fillRect(0,0,W,H);
  }
  const chromaPx = s.chromatic_aberration || 0;
  const cutPulse = local < 0.09 ? Math.max(0, 1 - local/0.09) : 0;
  const edgePulse = Math.max(chromaPx > 0 ? Math.min(1, chromaPx / 10) : 0, (s.atmosphere !== 'none' ? Math.max(cutPulse, hit > 0.4 ? hit * 0.65 : 0) : 0));
  if (edgePulse > 0.05) {
    ctx.save(); ctx.globalCompositeOperation='screen'; ctx.globalAlpha=edgePulse*0.32;
    const cg = ctx.createLinearGradient(0,0,W,0);
    cg.addColorStop(0,'rgba(255,30,100,0.85)'); cg.addColorStop(0.18,'rgba(0,0,0,0)');
    cg.addColorStop(0.82,'rgba(0,0,0,0)'); cg.addColorStop(1,'rgba(56,210,255,0.85)');
    ctx.fillStyle=cg; ctx.fillRect(0,0,W,H); ctx.restore();
  }
  if (s.scanlines && s.scanlines.opacity > 0) {
    ctx.save(); ctx.fillStyle = `rgba(0,0,0,${clamp(s.scanlines.opacity)})`;
    const sp = Math.max(2, s.scanlines.spacing_px || 4);
    for (let sy = 0; sy < H; sy += sp) ctx.fillRect(0, sy, W, 1);
    ctx.restore();
  }
  if (s.grain && s.grain.amount > 0) {
    ctx.save();
    const gStep = Math.max(3, Math.round((s.grain.size || 1.5) * 4));
    const seed = Math.floor(global * 30);
    for (let gy = 0; gy < H; gy += gStep * 3) {
      for (let gx = 0; gx < W; gx += gStep * 3) {
        const n = hash(seed * 7.1 + gx * 0.13 + gy * 0.31);
        if (n < 0.38) {
          ctx.globalAlpha = s.grain.amount * n * 0.9;
          ctx.fillStyle = s.grain.colored ? (n < 0.15 ? '#fda4af' : '#93c5fd') : '#ffffff';
          ctx.fillRect(gx, gy, gStep, gStep);
        }
      }
    }
    ctx.restore();
  }
  if (s.letterbox && s.letterbox > 0) {
    const barH = Math.round(H * s.letterbox);
    ctx.fillStyle = '#000000';
    ctx.fillRect(0, 0, W, barH);
    ctx.fillRect(0, H - barH, W, barH);
  }
}

function drawScene(index, global, ctx) {
  const s=C.scenes[index], local=Math.max(0,Math.min(s.duration-.00001,global-starts[index])), p=local/s.duration;
  ctx.clearRect(0,0,W,H);ctx.fillStyle=s.background;ctx.fillRect(0,0,W,H);
  const a=s.camera_amount, e=ease(p), hit=accentAt(global);
  drawAtmosphereBg(ctx, s, global, hit);
  ctx.save();
  let z=1,dx=0,dy=0,r=0;
  if(s.camera==='dolly') z=1+a*e;
  if(s.camera==='pan_left' || s.camera==='pan_right'){z=1+a;dx=(s.camera==='pan_left'?-1:1)*(p-.5)*a*W;}
  if(s.camera==='orbit'){z=1+a*.8;dx=Math.sin(p*Math.PI)*a*W*.3;dy=Math.cos(p*Math.PI)*a*H*.08;r=Math.sin(p*Math.PI*2)*a*.15;}
  if(s.camera==='crash_zoom')z=1+a*e+a*hit*.25;
  ctx.translate(W/2+dx,H/2+dy);ctx.scale(z,z);ctx.rotate(r);ctx.translate(-W/2,-H/2);
  const mb = s.motion_blur;
  const frameDt = 1 / Math.max(1, C.fps || 30);
  const shutterSpan = (mb && mb.enabled) ? ((mb.shutter_angle || 180) / 360) * frameDt : 0;
  const mbSamples = (mb && mb.enabled) ? Math.max(2, mb.samples || 4) : 0;
  for (const l of s.layers) {
    if (mbSamples > 0 && l.kind !== 'video') {
      for (let si = 1; si <= mbSamples; si++) {
        const lag = (si / mbSamples) * shutterSpan;
        paintLayer(ctx, l, local - lag, s.duration, global - lag, s, 0.14 / mbSamples * 2);
      }
    } else if (l.motion_blur && l.kind !== 'video') {
      for (const lag of [.014, .028]) paintLayer(ctx, l, local - lag, s.duration, global - lag, s, .14);
    }
    paintLayer(ctx, l, local, s.duration, global, s, 1.0);
  }
  ctx.restore();
  drawAtmosphereFg(ctx, s, local, global, hit);
}

window.setAnimationTime = async function(time) {
  await window.__motionReady;
  const t=Math.max(0,Math.min(total-.00001,time));let i=0;
  while(i<C.scenes.length-1 && t>=starts[i+1])i++;
  const s=C.scenes[i],local=t-starts[i],td=Math.min(s.transition_duration,s.duration*.5);
  const trans=i>0 && local<td && s.transition!=='cut';
  await seekMedia(trans?[i-1,i]:[i],t);
  drawScene(i,t,contexts[0]);main.clearRect(0,0,W,H);
  if(!trans){main.drawImage(surfaces[0],0,0);return;}
  drawScene(i-1,starts[i]-.001,contexts[1]);main.drawImage(surfaces[1],0,0);
  const p=ease(local/td,'cubic');main.save();
  if(s.transition==='crossfade')main.globalAlpha=p;
  if(s.transition==='wipe'){main.beginPath();main.rect(0,0,W*p,H);main.clip();}
  if(s.transition==='diagonal'){
    const edge=-W*.35+p*W*1.7;main.beginPath();main.moveTo(0,0);main.lineTo(edge+W*.3,0);main.lineTo(edge-W*.3,H);main.lineTo(0,H);main.closePath();main.clip();
  }
  if(s.transition==='iris'){main.beginPath();main.arc(W/2,H/2,Math.hypot(W,H)*.51*p,0,Math.PI*2);main.clip();}
  if(s.transition==='whip'){
    main.drawImage(surfaces[1],-W*p,0);main.translate(W*(1-p),0);
    const whipBlur = Math.sin(p * Math.PI) * W * 0.009;
    if (whipBlur > 0.35) main.filter = `blur(${whipBlur.toFixed(2)}px)`;
  }
  main.drawImage(surfaces[0],0,0);main.restore();
};
let playing=false;
window.playMotion = async function(){
  if(playing){playing=false;return;}playing=true;let start;
  async function tick(now){if(!playing)return;start??=now;await window.setAnimationTime(((now-start)/1000)%total);requestAnimationFrame(tick);}
  requestAnimationFrame(tick);
};
document.addEventListener('keydown',e=>{if(e.code==='Space'){e.preventDefault();window.playMotion();}});
