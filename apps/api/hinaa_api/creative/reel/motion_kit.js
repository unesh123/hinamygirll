/* Hina Motion Kit: every frame is a pure function of time.
 *
 * The renderer calls window.hinaSeek(t) before each frame, so nothing here uses
 * CSS animations, timers or wall-clock time. The same page previews live in a
 * browser (requestAnimationFrame drives t) and renders frame-exact to MP4.
 * Text is fitted to its box before the first frame, so a long line shrinks
 * instead of running off screen.
 */
(() => {
  const SPEC = window.__REEL_SPEC;
  if (!SPEC) return;
  const W = SPEC.width, H = SPEC.height, TH = SPEC.theme;
  const TR = 0.45; // transition length, seconds
  const root = document.getElementById("reel");
  root.style.cssText = `position:absolute;inset:0;overflow:hidden;background:${TH.bg[0]};font-family:${TH.fontBody}`;

  // ------------------------------------------------------------------ math
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const lerp = (a, b, p) => a + (b - a) * p;
  const E = {
    out3: (t) => 1 - Math.pow(1 - t, 3),
    inOut3: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
    outBack: (t) => { const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2); },
    outExpo: (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t)),
  };
  const prog = (t, start, dur) => clamp((t - start) / Math.max(dur, 1e-6));
  function rng(seed) { let s = (seed >>> 0) || 1; return () => { s ^= s << 13; s ^= s >>> 17; s ^= s << 5; return ((s >>> 0) % 100000) / 100000; }; }
  const el = (tag, css, parent, text) => { const e = document.createElement(tag); if (css) e.style.cssText = css; if (text != null) e.textContent = text; if (parent) parent.appendChild(e); return e; };
  const u = (n) => (n * Math.min(W, H)) / 1080; // size unit: 1080p-relative

  // Shrink font until the element fits its box (runs once fonts are ready).
  function fit(node, maxW, maxH, maxPx, minPx = 18) {
    let lo = minPx, hi = maxPx, best = minPx;
    for (let i = 0; i < 14; i++) {
      const mid = (lo + hi) / 2;
      node.style.fontSize = mid + "px";
      if (node.scrollWidth <= maxW + 1 && node.scrollHeight <= maxH + 1) { best = mid; lo = mid; } else { hi = mid; }
    }
    node.style.fontSize = best + "px";
    return best;
  }

  // Words as spans, so each can animate on its own.
  function words(parent, text, emphasis) {
    const marks = new Set((emphasis || []).map((w) => w.toLowerCase()));
    return String(text).split(/\s+/).filter(Boolean).map((w, i, all) => {
      const outer = el("span", "display:inline-block;overflow:hidden;vertical-align:top;padding:0 .04em", parent);
      const inner = el("span", "display:inline-block;will-change:transform", outer, w);
      const bare = w.toLowerCase().replace(/[^\p{L}\p{N}']/gu, "");
      if (marks.has(bare)) inner.style.color = TH.accent;
      if (i < all.length - 1) parent.appendChild(document.createTextNode(" "));
      return inner;
    });
  }

  // Per-word entrance. effect: pop | rise | type | slide
  function animateWords(list, lt, effect, stagger = 0.07, dur = 0.5) {
    list.forEach((w, i) => {
      const p = prog(lt, i * stagger, dur);
      if (effect === "rise") {
        w.style.transform = `translateY(${(1 - E.outExpo(p)) * 110}%)`;
      } else if (effect === "type") {
        w.style.opacity = p > 0 ? 1 : 0; w.style.transform = "none";
      } else if (effect === "slide") {
        w.style.opacity = E.out3(p); w.style.transform = `translateX(${(1 - E.out3(p)) * -40}px)`;
      } else {
        const s = lerp(0.55, 1, E.outBack(p));
        w.style.opacity = clamp(p * 2.2); w.style.transform = `translateY(${(1 - E.out3(p)) * 30}px) scale(${s})`;
      }
    });
  }

  // ------------------------------------------------------------- background
  const bg = el("div", "position:absolute;inset:0", root);
  const mesh = el("div", "position:absolute;inset:-10%", bg);
  const particles = el("canvas", "position:absolute;inset:0;width:100%;height:100%", bg);
  particles.width = Math.round(W / 2); particles.height = Math.round(H / 2);
  const pctx = particles.getContext("2d");
  const pr = rng(7);
  const dots = Array.from({ length: TH.particles ? 70 : 0 }, () => ({ x: pr(), y: pr(), r: 0.6 + pr() * 2.4, v: 0.01 + pr() * 0.04, a: 0.15 + pr() * 0.5, ph: pr() * 6.28 }));
  const stage = el("div", "position:absolute;inset:0", root);
  const grain = el("canvas", `position:absolute;inset:0;width:100%;height:100%;opacity:${TH.grain};mix-blend-mode:overlay;pointer-events:none`, root);
  grain.width = 240; grain.height = Math.round((240 * H) / W);
  const gctx = grain.getContext("2d");
  el("div", "position:absolute;inset:0;pointer-events:none;background:radial-gradient(ellipse at center,transparent 55%,rgba(0,0,0,.55) 100%)", root);
  const bar = SPEC.progressBar ? el("div", `position:absolute;left:0;top:0;height:${u(8)}px;background:${TH.accent};z-index:5`, root) : null;

  function drawBackground(t) {
    const [a, b, c] = TH.bg;
    const x1 = 30 + 20 * Math.sin(t * 0.35), y1 = 30 + 15 * Math.cos(t * 0.28);
    const x2 = 70 + 18 * Math.cos(t * 0.31), y2 = 65 + 20 * Math.sin(t * 0.22);
    mesh.style.background = `radial-gradient(circle at ${x1}% ${y1}%, ${b} 0%, transparent 45%),` +
      `radial-gradient(circle at ${x2}% ${y2}%, ${c} 0%, transparent 50%), ${a}`;
    pctx.clearRect(0, 0, particles.width, particles.height);
    for (const d of dots) {
      const y = ((d.y - t * d.v) % 1 + 1) % 1;
      const x = d.x + 0.01 * Math.sin(t + d.ph);
      pctx.globalAlpha = d.a * (0.6 + 0.4 * Math.sin(t * 2 + d.ph));
      pctx.fillStyle = TH.text;
      pctx.beginPath(); pctx.arc(x * particles.width, y * particles.height, d.r, 0, 6.283); pctx.fill();
    }
    if (TH.grain > 0) {
      const gr = rng(Math.floor(t * SPEC.fps) + 1);
      const img = gctx.createImageData(grain.width, grain.height);
      for (let i = 0; i < img.data.length; i += 4) { const v = gr() * 255; img.data[i] = img.data[i + 1] = img.data[i + 2] = v; img.data[i + 3] = 255; }
      gctx.putImageData(img, 0, 0);
    }
  }

  // ----------------------------------------------------------------- scenes
  const PAD = u(SPEC.aspect === "9:16" ? 90 : 120);
  const boxW = W - PAD * 2;
  const head = (size) => `font-family:${TH.fontHead};font-weight:800;line-height:1.02;letter-spacing:-.02em;color:${TH.text};font-size:${size}px`;

  const builders = {
    title(s, box) {
      const wrap = el("div", `position:absolute;left:${PAD}px;right:${PAD}px;top:0;bottom:0;display:flex;flex-direction:column;justify-content:center;gap:${u(28)}px`, box);
      const kicker = s.kicker ? el("div", `font-size:${u(30)}px;letter-spacing:.3em;text-transform:uppercase;color:${TH.accent};font-weight:700`, wrap, s.kicker) : null;
      const h = el("div", head(u(150)), wrap); const ws = words(h, s.text, s.emphasis);
      const sub = s.subtitle ? el("div", `font-size:${u(40)}px;color:${TH.text};opacity:.8;max-width:90%`, wrap, s.subtitle) : null;
      return {
        fit() { fit(h, boxW, H * 0.55, u(170), u(40)); if (sub) fit(sub, boxW, H * 0.2, u(46), u(20)); },
        update(lt) {
          if (kicker) { const p = E.out3(prog(lt, 0, 0.5)); kicker.style.opacity = p; kicker.style.transform = `translateY(${(1 - p) * 20}px)`; }
          animateWords(ws, lt - 0.1, s.effect || "rise", 0.08, 0.6);
          if (sub) { const p = E.out3(prog(lt, 0.35 + ws.length * 0.06, 0.6)); sub.style.opacity = p * 0.8; sub.style.transform = `translateY(${(1 - p) * 24}px)`; }
        },
      };
    },
    kinetic(s, box) {
      const h = el("div", head(u(140)) + `;position:absolute;left:${PAD}px;right:${PAD}px;top:50%;transform:translateY(-50%);text-align:${s.align || "center"}`, box);
      const ws = words(h, s.text, s.emphasis);
      return { fit() { fit(h, boxW, H * 0.7, u(190), u(40)); }, update(lt) { animateWords(ws, lt, s.effect || "pop", 0.09, 0.45); } };
    },
    bullets(s, box) {
      const wrap = el("div", `position:absolute;left:${PAD}px;right:${PAD}px;top:0;bottom:0;display:flex;flex-direction:column;justify-content:center;gap:${u(34)}px`, box);
      const h = s.text ? el("div", head(u(90)), wrap, s.text) : null;
      const rows = (s.items || []).map((it, i) => {
        const r = el("div", `display:flex;align-items:center;gap:${u(28)}px;color:${TH.text};font-size:${u(52)}px;font-weight:600`, wrap);
        const n = el("div", `flex:none;width:${u(74)}px;height:${u(74)}px;border-radius:50%;background:${TH.accent};color:${TH.bg[0]};display:flex;align-items:center;justify-content:center;font-weight:800;font-size:${u(36)}px`, r, String(i + 1));
        const txt = el("div", "flex:1", r, it); return { r, n, txt };
      });
      return {
        fit() { if (h) fit(h, boxW, H * 0.2, u(100), u(32)); const each = (H * 0.6) / Math.max(rows.length, 1); rows.forEach((x) => fit(x.txt, x.txt.clientWidth || boxW - u(110), each * 0.8, u(64), u(26))); },
        update(lt) {
          if (h) { const p = E.out3(prog(lt, 0, 0.5)); h.style.opacity = p; h.style.transform = `translateY(${(1 - p) * 30}px)`; }
          rows.forEach((x, i) => { const p = prog(lt, 0.35 + i * 0.32, 0.5); x.r.style.opacity = E.out3(p); x.r.style.transform = `translateX(${(1 - E.outExpo(p)) * -80}px)`; x.n.style.transform = `scale(${lerp(0.2, 1, E.outBack(p))})`; });
        },
      };
    },
    stat(s, box) {
      const wrap = el("div", "position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center", box);
      const R = u(300);
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("viewBox", "0 0 200 200"); svg.style.cssText = `position:absolute;width:${R * 2}px;height:${R * 2}px`;
      svg.innerHTML = `<circle cx=100 cy=100 r=90 fill=none stroke="${TH.text}" stroke-opacity=".12" stroke-width=6 /><circle id=ring cx=100 cy=100 r=90 fill=none stroke="${TH.accent}" stroke-width=6 stroke-linecap=round transform="rotate(-90 100 100)" stroke-dasharray="565.5" stroke-dashoffset="565.5"/>`;
      wrap.appendChild(svg); const ring = svg.querySelector("#ring");
      const num = el("div", head(u(220)) + ";position:relative;line-height:1.2;white-space:nowrap;font-variant-numeric:tabular-nums", wrap);
      const label = el("div", `position:absolute;left:${PAD}px;right:${PAD}px;top:calc(50% + ${R + u(56)}px);font-size:${u(44)}px;line-height:1.2;color:${TH.text};opacity:.85;text-align:center`, box, s.label || s.text || "");
      const target = Number(s.value) || 0, dec = String(s.value).includes(".") ? 1 : 0;
      const fmt = (v) => (s.prefix || "") + v.toFixed(dec).replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (s.suffix || "");
      return {
        fit() { num.textContent = fmt(target); fit(num, R * 1.55, R * 0.9, u(240), u(60)); fit(label, boxW, Math.max(u(60), H / 2 - R - u(56) - PAD), u(52), u(22)); },
        update(lt) {
          const p = E.outExpo(prog(lt, 0.1, 1.4));
          num.textContent = fmt(target * p);
          ring.setAttribute("stroke-dashoffset", String(565.5 * (1 - p * clamp((s.ring ?? 100) / 100))));
          const q = E.out3(prog(lt, 0.6, 0.5)); label.style.opacity = q * 0.85; label.style.transform = `translateY(${(1 - q) * 20}px)`;
          num.style.transform = `scale(${lerp(0.7, 1, E.outBack(prog(lt, 0, 0.6)))})`;
        },
      };
    },
    quote(s, box) {
      const wrap = el("div", `position:absolute;left:${PAD}px;right:${PAD}px;top:0;bottom:0;display:flex;flex-direction:column;justify-content:center`, box);
      const mark = el("div", `font-family:Georgia,serif;font-size:${u(260)}px;line-height:.6;color:${TH.accent}`, wrap, "\u201C");
      const q = el("div", head(u(80)) + ";font-weight:600;font-style:italic", wrap); const ws = words(q, s.text, s.emphasis);
      const by = s.author ? el("div", `margin-top:${u(30)}px;font-size:${u(38)}px;color:${TH.accent};font-weight:700`, wrap, "\u2014 " + s.author) : null;
      return {
        fit() { fit(q, boxW, H * 0.55, u(96), u(30)); },
        update(lt) { const p = E.outBack(prog(lt, 0, 0.6)); mark.style.transform = `scale(${lerp(0.3, 1, p)})`; mark.style.opacity = clamp(p); animateWords(ws, lt - 0.2, "slide", 0.05, 0.4); if (by) by.style.opacity = E.out3(prog(lt, 0.4 + ws.length * 0.05, 0.5)); },
      };
    },
    split(s, box) {
      const wrap = el("div", `position:absolute;left:${PAD}px;right:${PAD}px;top:0;bottom:0;display:flex;${SPEC.aspect === "9:16" ? "flex-direction:column" : ""};align-items:center;justify-content:center;gap:${u(40)}px`, box);
      const side = (title, body, color) => { const c = el("div", `flex:1;padding:${u(44)}px;border-radius:${u(28)}px;background:rgba(255,255,255,.06);border:${u(3)}px solid ${color}`, wrap); const t = el("div", head(u(64)) + `;color:${color}`, c, title); const b = el("div", `margin-top:${u(14)}px;font-size:${u(40)}px;color:${TH.text};opacity:.9`, c, body || ""); return { c, t, b }; };
      const L = side(s.left || "Before", s.leftText, TH.text), R = side(s.right || "After", s.rightText, TH.accent);
      return {
        fit() { [L, R].forEach((x) => { fit(x.t, boxW * 0.42, H * 0.12, u(72), u(26)); fit(x.b, boxW * 0.42, H * 0.25, u(44), u(18)); }); },
        update(lt) { [L, R].forEach((x, i) => { const p = E.outExpo(prog(lt, 0.1 + i * 0.35, 0.6)); x.c.style.opacity = clamp(p * 1.5); x.c.style.transform = `translateY(${(1 - p) * 60}px) scale(${lerp(0.92, 1, p)})`; }); },
      };
    },
    image(s, box) {
      const img = el("div", `position:absolute;inset:-6%;background:center/cover no-repeat url("${String(s.image || "").replace(/"/g, "")}")`, box);
      el("div", `position:absolute;inset:0;background:linear-gradient(to top,${TH.bg[0]}ee 0%,transparent 55%)`, box);
      const cap = s.text ? el("div", head(u(90)) + `;position:absolute;left:${PAD}px;right:${PAD}px;bottom:${PAD}px`, box) : null;
      const ws = cap ? words(cap, s.text, s.emphasis) : [];
      return {
        fit() { if (cap) fit(cap, boxW, H * 0.3, u(110), u(30)); },
        update(lt, d) { const p = prog(lt, 0, d); img.style.transform = `scale(${lerp(1.0, 1.12, p)}) translate(${lerp(-1.5, 1.5, p)}%, ${lerp(1, -1, p)}%)`; animateWords(ws, lt - 0.2, "rise", 0.07, 0.5); },
      };
    },
    outro(s, box) {
      const wrap = el("div", "position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center", box);
      const h = el("div", head(u(130)), wrap); const ws = words(h, s.text, s.emphasis);
      const cta = s.subtitle ? el("div", `margin-top:${u(40)}px;padding:${u(22)}px ${u(48)}px;border-radius:999px;background:${TH.accent};color:${TH.bg[0]};font-weight:800;font-size:${u(44)}px`, wrap, s.subtitle) : null;
      return {
        fit() { fit(h, boxW, H * 0.45, u(150), u(36)); if (cta) fit(cta, boxW * 0.9, H * 0.12, u(48), u(20)); },
        update(lt) { animateWords(ws, lt, "pop", 0.08, 0.5); if (cta) { const p = prog(lt, 0.5, 0.5); cta.style.opacity = E.out3(p); cta.style.transform = `scale(${lerp(0.6, 1, E.outBack(p)) * (1 + 0.03 * Math.sin(lt * 5) * p)})`; } },
      };
    },
  };

  // --------------------------------------------------------------- schedule
  function schedule() {
    const tl = window.hinaTimeline;
    const lines = (tl && tl.lines) || [];
    let cursor = 0;
    const out = SPEC.scenes.map((s) => {
      let start = cursor;
      if (s.line != null && lines[s.line]) start = Math.max(0, lines[s.line].start - 0.12);
      cursor = start + (s.duration || 3);
      return { start };
    });
    const total = (tl && tl.duration) || SPEC.duration || cursor;
    out.forEach((x, i) => { x.end = i + 1 < out.length ? Math.max(out[i + 1].start, x.start + 0.5) : total; });
    return { list: out, total };
  }

  const scenes = SPEC.scenes.map((s, i) => {
    const box = el("div", "position:absolute;inset:0;visibility:hidden;will-change:transform,opacity,filter", stage);
    const inner = el("div", "position:absolute;inset:0", box);
    const api = (builders[s.type] || builders.kinetic)(s, inner);
    return { s, i, box, inner, api, fitted: false };
  });
  let plan = null;

  function enterStyle(kind, p, box) {
    const q = E.inOut3(p);
    if (kind === "whip") { box.style.transform = `translateX(${(1 - q) * 100}%)`; box.style.filter = `blur(${(1 - q) * 18}px)`; }
    else if (kind === "zoom") { box.style.transform = `scale(${lerp(1.5, 1, q)})`; box.style.opacity = q; box.style.filter = `blur(${(1 - q) * 14}px)`; }
    else if (kind === "fade") { box.style.opacity = q; }
    else if (kind === "wipe") { box.style.clipPath = `inset(0 ${(1 - q) * 100}% 0 0)`; }
    else if (kind === "glitch") {
      const j = rng(Math.floor(p * 40) + 3), off = (1 - p) * u(24);
      box.style.transform = `translate(${(j() - 0.5) * off * 2}px, ${(j() - 0.5) * off}px)`;
      box.style.filter = `drop-shadow(${off}px 0 0 rgba(255,0,80,.85)) drop-shadow(${-off}px 0 0 rgba(0,240,255,.85))`;
      box.style.clipPath = p < 1 ? `inset(${j() * 30 * (1 - p)}% 0 ${j() * 30 * (1 - p)}% 0)` : "none";
      box.style.opacity = p > 0.15 ? 1 : 0;
    }
  }
  function exitStyle(kind, p, box) {
    const q = E.inOut3(p);
    if (kind === "whip") { box.style.transform = `translateX(${-q * 100}%)`; box.style.filter = `blur(${q * 18}px)`; }
    else if (kind === "zoom") { box.style.transform = `scale(${lerp(1, 0.8, q)})`; box.style.opacity = 1 - q; box.style.filter = `blur(${q * 10}px)`; }
    else if (kind === "fade" || kind === "wipe" || kind === "glitch") { box.style.opacity = 1 - q; }
  }

  function render(t) {
    if (!plan) plan = schedule();
    drawBackground(t);
    if (bar) bar.style.width = (100 * clamp(t / plan.total)) + "%";
    scenes.forEach((sc, i) => {
      const { start, end } = plan.list[i];
      const next = scenes[i + 1];
      const visible = t >= start && (next ? t < end + TR : true);
      const box = sc.box;
      if (!visible) { box.style.visibility = "hidden"; return; }
      box.style.visibility = "visible";
      box.style.transform = ""; box.style.opacity = 1; box.style.filter = ""; box.style.clipPath = "";
      if (!sc.fitted) { try { sc.api.fit(); } catch (e) {} sc.fitted = true; }
      const lt = t - start, d = end - start;
      const enter = i === 0 ? "cut" : (sc.s.transition || "whip");
      if (enter !== "cut" && lt < TR) enterStyle(enter, clamp(lt / TR), box);
      if (next && t >= end) exitStyle(next.s.transition || "whip", clamp((t - end) / TR), box);
      sc.inner.style.transform = `scale(${1 + 0.045 * clamp(lt / Math.max(d, 0.1))})`; // slow camera push-in
      sc.api.update(lt, d);
    });
  }

  window.hinaSeek = (t) => render(t);
  window.__reelPlan = () => (plan || schedule());

  // Live preview outside the renderer: real time, looping.
  if (!window.__hinaSeek) {
    const go = () => {
      const t0 = performance.now();
      const loop = (now) => { const total = (plan || schedule()).total; render(((now - t0) / 1000) % total); requestAnimationFrame(loop); };
      requestAnimationFrame(loop);
    };
    (document.fonts ? document.fonts.ready : Promise.resolve()).then(go);
  }
})();
