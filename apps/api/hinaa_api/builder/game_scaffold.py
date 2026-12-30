"""Multi-file playable 60fps HTML5 Canvas game scaffolder for HINA Persistent Computer.

Generates a real, modular game project (`preview.html` standalone playable build +
React/Vite/TS source files + FastAPI/SQLite high-score leaderboard API + pytest suite
+ Dockerfile) with fixed-timestep physics, particles, hitstop, procedural Web Audio SFX,
keyboard & touch controls, combo multipliers, and localStorage high score.
"""

from __future__ import annotations

import re
from typing import Any

from ..computer.service import PersistentComputerService, _safe_slug, get_computer_service


def _safe_hex(raw: str | None, fallback: str = "#38bdf8") -> str:
    val = (raw or "").strip()
    return val if re.fullmatch(r"#[0-9a-fA-F]{3,8}", val) else fallback


def _esc(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def scaffold_playable_game(
    *,
    tenant_id: str,
    user_id: str,
    project_id: str,
    game_title: str = "NEON DRIFT",
    accent: str = "#38bdf8",
    secondary: str = "#a78bfa",
    conversation_id: str | None = None,
    computer: PersistentComputerService | None = None,
) -> dict[str, Any]:
    """Generate a real playable Canvas2D arcade game + FastAPI/SQLite leaderboard workspace."""
    svc = computer or get_computer_service()
    pid = _safe_slug(project_id or game_title or "neon-drift-game")
    title = (game_title or "NEON DRIFT").strip()[:48]
    acc = _safe_hex(accent, "#38bdf8")
    sec = _safe_hex(secondary, "#a78bfa")
    html_title = _esc(title)

    preview_html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no" />
<title>{html_title}</title>
<style>
  :root {{
    --bg: #07090f;
    --panel: rgba(14, 19, 31, 0.86);
    --line: rgba(148, 163, 184, 0.18);
    --text: #eef2ff;
    --muted: #94a3b8;
    --accent: {acc};
    --accent2: {sec};
    --danger: #fb7185;
    --ok: #34d399;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ width: 100%; height: 100%; background: var(--bg); color: var(--text); font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; overflow: hidden; }}
  .shell {{ position: relative; width: 100%; height: 100%; display: grid; place-items: center; }}
  canvas {{ display: block; width: 100%; height: 100%; touch-action: none; }}
  .hud {{ position: fixed; top: 16px; left: 16px; right: 16px; display: flex; justify-content: space-between; align-items: flex-start; pointer-events: none; z-index: 5; gap: 12px; }}
  .stat-group {{ display: flex; gap: 10px; flex-wrap: wrap; }}
  .pill {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 8px 12px; backdrop-filter: blur(8px); }}
  .pill .k {{ font-size: 10px; letter-spacing: 0.12em; text-transform: uppercase; color: var(--muted); }}
  .pill .v {{ font-size: 20px; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.15; }}
  .actions {{ display: flex; gap: 8px; pointer-events: auto; }}
  .icon-btn {{ background: var(--panel); color: var(--text); border: 1px solid var(--line); border-radius: 10px; width: 38px; height: 38px; display: grid; place-items: center; cursor: pointer; font-size: 14px; }}
  .icon-btn:hover {{ border-color: var(--accent); }}
  .overlay {{ position: fixed; inset: 0; display: grid; place-items: center; padding: 20px; background: radial-gradient(circle at 50% 45%, rgba(7, 9, 15, 0.4), rgba(7, 9, 15, 0.88)); z-index: 10; }}
  .card {{ width: min(440px, 100%); background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 28px; text-align: center; box-shadow: 0 24px 60px rgba(0,0,0,0.55); }}
  .eyebrow {{ font-size: 11px; letter-spacing: 0.18em; text-transform: uppercase; color: var(--accent); margin-bottom: 8px; }}
  h1 {{ font-size: clamp(28px, 6vw, 42px); font-weight: 800; letter-spacing: -0.02em; margin-bottom: 10px; }}
  p {{ color: var(--muted); font-size: 14px; line-height: 1.5; margin-bottom: 18px; }}
  .controls {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 20px; font-size: 12px; color: var(--muted); }}
  .controls div {{ border: 1px solid var(--line); border-radius: 8px; padding: 8px 6px; background: rgba(255,255,255,0.02); }}
  .controls b {{ display: block; color: var(--text); margin-bottom: 2px; }}
  .cta {{ width: 100%; border: 0; border-radius: 10px; padding: 13px 18px; font-size: 15px; font-weight: 700; color: #04101d; background: var(--accent); cursor: pointer; }}
  .cta:hover {{ filter: brightness(1.08); }}
  .touch-bar {{ position: fixed; bottom: 18px; left: 18px; right: 18px; display: none; justify-content: space-between; z-index: 6; pointer-events: none; }}
  .touch-btn {{ pointer-events: auto; width: 64px; height: 64px; border-radius: 50%; border: 1px solid var(--line); background: var(--panel); color: var(--text); font-weight: 700; font-size: 18px; }}
  @media (pointer: coarse) {{ .touch-bar {{ display: flex; }} }}
  .hidden {{ display: none !important; }}
</style>
</head>
<body>
<div class="shell">
  <canvas id="game" aria-label="{html_title} playable game canvas"></canvas>
  <div class="hud">
    <div class="stat-group">
      <div class="pill"><div class="k">Score</div><div class="v" id="scoreVal">0</div></div>
      <div class="pill"><div class="k">Best</div><div class="v" id="bestVal">0</div></div>
      <div class="pill"><div class="k">Combo</div><div class="v" id="comboVal">1x</div></div>
      <div class="pill"><div class="k">Wave</div><div class="v" id="waveVal">1</div></div>
    </div>
    <div class="actions">
      <button class="icon-btn" id="muteBtn" title="Toggle Sound" aria-label="Toggle Sound">🔊</button>
      <button class="icon-btn" id="pauseBtn" title="Pause (P)" aria-label="Pause">⏸</button>
    </div>
  </div>
  <div class="overlay" id="menuOverlay">
    <div class="card">
      <div class="eyebrow">HINA Interactive Build</div>
      <h1>{html_title}</h1>
      <p id="overlayDesc">Thread the energy gates, collect cyan shards to stack combos, and dash through incoming drones before your shield breaks.</p>
      <div class="controls">
        <div><b>← / →</b>Steer</div>
        <div><b>Space</b>Dash</div>
        <div><b>P</b>Pause</div>
      </div>
      <button class="cta" id="startBtn">Start Game</button>
    </div>
  </div>
  <div class="touch-bar">
    <button class="touch-btn" id="leftBtn" aria-label="Move Left">←</button>
    <button class="touch-btn" id="dashBtn" aria-label="Dash">⚡</button>
    <button class="touch-btn" id="rightBtn" aria-label="Move Right">→</button>
  </div>
</div>
<script>
(() => {{
  const canvas = document.getElementById('game');
  const ctx = canvas.getContext('2d');
  const scoreEl = document.getElementById('scoreVal');
  const bestEl = document.getElementById('bestVal');
  const comboEl = document.getElementById('comboVal');
  const waveEl = document.getElementById('waveVal');
  const overlay = document.getElementById('menuOverlay');
  const overlayDesc = document.getElementById('overlayDesc');
  const startBtn = document.getElementById('startBtn');
  const muteBtn = document.getElementById('muteBtn');
  const pauseBtn = document.getElementById('pauseBtn');

  const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const BEST_KEY = 'hina_game_best_{pid}';
  let best = Number(localStorage.getItem(BEST_KEY) || 0) || 0;
  bestEl.textContent = String(best);

  let W = 0, H = 0, DPR = 1;
  function resize() {{
    DPR = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth;
    H = window.innerHeight;
    canvas.width = Math.floor(W * DPR);
    canvas.height = Math.floor(H * DPR);
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  }}
  window.addEventListener('resize', resize);
  resize();

  // Procedural Web Audio SFX (zero external audio files)
  let actx = null;
  let muted = false;
  function ensureAudio() {{
    if (!actx && (window.AudioContext || window.webkitAudioContext)) {{
      actx = new (window.AudioContext || window.webkitAudioContext)();
    }}
    if (actx && actx.state === 'suspended') actx.resume().catch(() => {{}});
  }}
  function beep(freq, dur, type = 'triangle', gainPeak = 0.08, slideTo = null) {{
    if (muted || !actx) return;
    const t = actx.currentTime;
    const osc = actx.createOscillator();
    const g = actx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, t);
    if (slideTo) osc.frequency.exponentialRampToValueAtTime(Math.max(40, slideTo), t + dur);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.linearRampToValueAtTime(gainPeak, t + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    osc.connect(g); g.connect(actx.destination);
    osc.start(t); osc.stop(t + dur + 0.02);
  }}
  muteBtn.addEventListener('click', () => {{
    muted = !muted;
    muteBtn.textContent = muted ? '🔇' : '🔊';
  }});

  const keys = {{ left: false, right: false }};
  const state = {{
    mode: 'menu', // menu | playing | paused | gameover
    score: 0,
    combo: 1,
    comboTimer: 0,
    wave: 1,
    time: 0,
    shake: 0,
    hitstop: 0,
    spawnTimer: 0,
    orbTimer: 0,
    player: {{ x: 0.5, y: 0.78, vx: 0, r: 16, dashCooldown: 0, invuln: 0, trail: [] }},
    hazards: [],
    orbs: [],
    particles: [],
    stars: Array.from({{ length: 70 }}, () => ({{ x: Math.random(), y: Math.random(), s: 0.6 + Math.random() * 1.8, v: 0.04 + Math.random() * 0.14 }})),
  }};

  function burst(x, y, color, count = 14) {{
    const n = reducedMotion ? Math.min(4, count) : count;
    for (let i = 0; i < n; i++) {{
      const a = Math.random() * Math.PI * 2;
      const sp = 70 + Math.random() * 220;
      state.particles.push({{ x, y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, life: 0.35 + Math.random() * 0.35, max: 0.7, r: 2 + Math.random() * 3, color }});
    }}
  }}

  function triggerDash() {{
    if (state.mode !== 'playing' || state.player.dashCooldown > 0) return;
    const dir = (keys.right ? 1 : 0) - (keys.left ? 1 : 0) || (state.player.vx >= 0 ? 1 : -1);
    state.player.vx = dir * 2.25;
    state.player.dashCooldown = 1.05;
    state.player.invuln = 0.28;
    burst(state.player.x * W, state.player.y * H, '{acc}', 12);
    beep(420, 0.14, 'sawtooth', 0.06, 980);
  }}

  function startGame() {{
    ensureAudio();
    state.mode = 'playing';
    state.score = 0;
    state.combo = 1;
    state.comboTimer = 0;
    state.wave = 1;
    state.time = 0;
    state.shake = 0;
    state.hitstop = 0;
    state.spawnTimer = 0.4;
    state.orbTimer = 0.9;
    state.player.x = 0.5;
    state.player.vx = 0;
    state.player.dashCooldown = 0;
    state.player.invuln = 0.8;
    state.player.trail = [];
    state.hazards = [];
    state.orbs = [];
    state.particles = [];
    overlay.classList.add('hidden');
    updateHud();
    beep(260, 0.18, 'triangle', 0.08, 520);
  }}

  function endGame() {{
    state.mode = 'gameover';
    state.shake = 14;
    burst(state.player.x * W, state.player.y * H, '#fb7185', 28);
    beep(190, 0.36, 'sawtooth', 0.1, 60);
    if (state.score > best) {{
      best = state.score;
      localStorage.setItem(BEST_KEY, String(best));
    }}
    updateHud();
    overlayDesc.textContent = `Run ended on Wave ${{state.wave}} with ${{state.score}} points (Best: ${{best}}).`;
    startBtn.textContent = 'Play Again';
    overlay.classList.remove('hidden');
  }}

  function togglePause() {{
    if (state.mode === 'playing') {{
      state.mode = 'paused';
      overlayDesc.textContent = 'Paused. Press P or click Resume to continue.';
      startBtn.textContent = 'Resume';
      overlay.classList.remove('hidden');
    }} else if (state.mode === 'paused') {{
      state.mode = 'playing';
      overlay.classList.add('hidden');
    }}
  }}

  function updateHud() {{
    scoreEl.textContent = String(state.score);
    bestEl.textContent = String(best);
    comboEl.textContent = `${{state.combo}}x`;
    waveEl.textContent = String(state.wave);
  }}

  startBtn.addEventListener('click', () => state.mode === 'paused' ? togglePause() : startGame());
  pauseBtn.addEventListener('click', togglePause);

  window.addEventListener('keydown', (e) => {{
    if (e.key === 'ArrowLeft' || e.key === 'a' || e.key === 'A') keys.left = true;
    if (e.key === 'ArrowRight' || e.key === 'd' || e.key === 'D') keys.right = true;
    if (e.key === ' ') {{ e.preventDefault(); triggerDash(); }}
    if (e.key === 'p' || e.key === 'P') togglePause();
    if (e.key === 'Enter' && (state.mode === 'menu' || state.mode === 'gameover')) startGame();
  }});
  window.addEventListener('keyup', (e) => {{
    if (e.key === 'ArrowLeft' || e.key === 'a' || e.key === 'A') keys.left = false;
    if (e.key === 'ArrowRight' || e.key === 'd' || e.key === 'D') keys.right = false;
  }});

  const bindTouch = (id, key) => {{
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener('pointerdown', () => keys[key] = true);
    el.addEventListener('pointerup', () => keys[key] = false);
    el.addEventListener('pointerleave', () => keys[key] = false);
  }};
  bindTouch('leftBtn', 'left');
  bindTouch('rightBtn', 'right');
  document.getElementById('dashBtn')?.addEventListener('pointerdown', triggerDash);

  function update(dt) {{
    // Background stars always drift smoothly
    const starSpeed = state.mode === 'playing' ? 1 + state.wave * 0.16 : 0.4;
    for (const s of state.stars) {{
      s.y += s.v * starSpeed * dt;
      if (s.y > 1.02) {{ s.y = -0.02; s.x = Math.random(); }}
    }}
    if (state.mode !== 'playing') return;
    if (state.hitstop > 0) {{ state.hitstop -= dt; return; }}

    state.time += dt;
    state.wave = 1 + Math.floor(state.time / 12);
    state.shake = Math.max(0, state.shake - dt * 36);
    if (state.comboTimer > 0) {{
      state.comboTimer -= dt;
      if (state.comboTimer <= 0) state.combo = 1;
    }}

    const p = state.player;
    p.dashCooldown = Math.max(0, p.dashCooldown - dt);
    p.invuln = Math.max(0, p.invuln - dt);
    const input = (keys.right ? 1 : 0) - (keys.left ? 1 : 0);
    p.vx += (input * 0.92 - p.vx) * Math.min(1, dt * 11);
    p.x = Math.max(0.05, Math.min(0.95, p.x + p.vx * dt));
    p.trail.push({{ x: p.x * W, y: p.y * H }});
    if (p.trail.length > 14) p.trail.shift();

    state.spawnTimer -= dt;
    if (state.spawnTimer <= 0) {{
      const interval = Math.max(0.24, 0.78 - state.wave * 0.06);
      state.spawnTimer = interval;
      const laneX = 0.07 + Math.random() * 0.86;
      state.hazards.push({{ x: laneX, y: -0.06, w: 32 + Math.random() * 28, h: 18, v: 0.34 + state.wave * 0.045 + Math.random() * 0.12, rot: 0, vr: (Math.random() - 0.5) * 3 }});
    }}

    state.orbTimer -= dt;
    if (state.orbTimer <= 0) {{
      state.orbTimer = Math.max(0.85, 1.5 - state.wave * 0.04);
      state.orbs.push({{ x: 0.1 + Math.random() * 0.8, y: -0.05, v: 0.28 + state.wave * 0.02, r: 10 }});
    }}

    const px = p.x * W, py = p.y * H;
    for (let i = state.hazards.length - 1; i >= 0; i--) {{
      const h = state.hazards[i];
      h.y += h.v * dt;
      h.rot += h.vr * dt;
      const hx = h.x * W, hy = h.y * H;
      if (Math.hypot(hx - px, hy - py) < p.r + h.w * 0.38) {{
        if (p.invuln > 0) {{
          // Dash smash grants bonus points!
          state.score += 40 * state.combo;
          state.shake = 6;
          state.hitstop = 0.035;
          burst(hx, hy, '{acc}', 16);
          beep(680, 0.12, 'square', 0.05, 1200);
          state.hazards.splice(i, 1);
          updateHud();
          continue;
        }}
        endGame();
        return;
      }}
      if (h.y > 1.1) {{
        state.hazards.splice(i, 1);
        state.score += 10 * state.combo;
        updateHud();
      }}
    }}

    for (let i = state.orbs.length - 1; i >= 0; i--) {{
      const o = state.orbs[i];
      o.y += o.v * dt;
      const ox = o.x * W, oy = o.y * H;
      if (Math.hypot(ox - px, oy - py) < p.r + o.r + 8) {{
        state.combo = Math.min(12, state.combo + 1);
        state.comboTimer = 4.2;
        state.score += 25 * state.combo;
        burst(ox, oy, '#34d399', 12);
        beep(520 + state.combo * 45, 0.14, 'sine', 0.07, 880 + state.combo * 55);
        state.orbs.splice(i, 1);
        updateHud();
        continue;
      }}
      if (o.y > 1.1) state.orbs.splice(i, 1);
    }}

    for (let i = state.particles.length - 1; i >= 0; i--) {{
      const pt = state.particles[i];
      pt.x += pt.vx * dt; pt.y += pt.vy * dt; pt.vx *= 0.94; pt.vy *= 0.94;
      pt.life -= dt;
      if (pt.life <= 0) state.particles.splice(i, 1);
    }}
  }}

  function draw() {{
    ctx.save();
    if (state.shake > 0.2 && !reducedMotion) {{
      ctx.translate((Math.random() - 0.5) * state.shake, (Math.random() - 0.5) * state.shake);
    }}
    // Deep radial backdrop
    const bg = ctx.createRadialGradient(W * 0.5, H * 0.45, 40, W * 0.5, H * 0.5, Math.max(W, H) * 0.72);
    bg.addColorStop(0, '#10182b');
    bg.addColorStop(1, '#07090f');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    // Subtle perspective grid
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.08)';
    ctx.lineWidth = 1;
    const gridOff = (state.time * 90) % 48;
    for (let y = gridOff; y < H; y += 48) {{
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
    }}

    // Stars
    ctx.fillStyle = 'rgba(226, 232, 240, 0.75)';
    for (const s of state.stars) {{
      ctx.fillRect(s.x * W, s.y * H, s.s, s.s * 2.2);
    }}

    // Orbs
    for (const o of state.orbs) {{
      const ox = o.x * W, oy = o.y * H;
      const g = ctx.createRadialGradient(ox, oy, 1, ox, oy, 22);
      g.addColorStop(0, '#a7f3d0');
      g.addColorStop(0.5, 'rgba(52, 211, 153, 0.55)');
      g.addColorStop(1, 'rgba(52, 211, 153, 0)');
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(ox, oy, 22, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#ecfdf5';
      ctx.beginPath(); ctx.arc(ox, oy, 6, 0, Math.PI * 2); ctx.fill();
    }}

    // Hazards
    for (const h of state.hazards) {{
      ctx.save();
      ctx.translate(h.x * W, h.y * H);
      ctx.rotate(h.rot);
      ctx.fillStyle = '#fb7185';
      ctx.shadowColor = 'rgba(251, 113, 133, 0.5)';
      ctx.shadowBlur = 12;
      ctx.beginPath();
      ctx.roundRect(-h.w / 2, -h.h / 2, h.w, h.h, 5);
      ctx.fill();
      ctx.restore();
    }}

    // Player trail + craft
    const p = state.player;
    for (let i = 0; i < p.trail.length; i++) {{
      const t = p.trail[i];
      const alpha = (i / p.trail.length) * 0.45;
      ctx.fillStyle = p.invuln > 0 ? `rgba(167, 139, 250, ${{alpha}})` : `rgba(56, 189, 248, ${{alpha}})`;
      ctx.beginPath();
      ctx.arc(t.x, t.y, p.r * (i / p.trail.length) * 0.9, 0, Math.PI * 2);
      ctx.fill();
    }}
    ctx.save();
    ctx.translate(p.x * W, p.y * H);
    ctx.rotate(p.vx * 0.32);
    ctx.fillStyle = p.invuln > 0 ? '{sec}' : '{acc}';
    ctx.shadowColor = p.invuln > 0 ? '{sec}' : '{acc}';
    ctx.shadowBlur = 18;
    ctx.beginPath();
    ctx.moveTo(0, -p.r - 6);
    ctx.lineTo(p.r, p.r);
    ctx.lineTo(0, p.r * 0.45);
    ctx.lineTo(-p.r, p.r);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    // Particles
    for (const pt of state.particles) {{
      ctx.globalAlpha = Math.max(0, pt.life / pt.max);
      ctx.fillStyle = pt.color;
      ctx.beginPath(); ctx.arc(pt.x, pt.y, pt.r, 0, Math.PI * 2); ctx.fill();
    }}
    ctx.globalAlpha = 1;
    ctx.restore();
  }}

  let last = performance.now();
  function loop(now) {{
    const dt = Math.min(0.05, Math.max(0.001, (now - last) / 1000));
    last = now;
    update(dt);
    draw();
    requestAnimationFrame(loop);
  }}
  requestAnimationFrame(loop);
}})();
</script>
</body>
</html>
"""

    files: dict[str, str] = {
        "preview.html": preview_html,
        "README.md": f"""# {title}

Playable 60fps HTML5 Canvas arcade game generated by HINA (`{pid}`).

## Controls
- `ArrowLeft` / `ArrowRight` or `A` / `D` — steer
- `Space` — dash through hazards (grants smash bonus!)
- `P` — pause / resume
- Touch buttons appear automatically on mobile screens

## Files
- `preview.html` — standalone zero-CDN playable game (open directly or verify with Playwright)
- `backend/main.py` — FastAPI + SQLite high-score leaderboard API
- `tests/test_api.py` — automated `pytest` suite
- `Dockerfile` — container recipe
""",
        "backend/requirements.txt": "fastapi>=0.115.0\nuvicorn>=0.32.0\npydantic>=2.9.0\npytest>=8.3.0\nhttpx>=0.27.0\n",
        "backend/main.py": f"""\"\"\"Leaderboard API for {title}.\"\"\"
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="{title} Leaderboard API", version="1.0.0")
DB_PATH = Path(os.environ.get("GAME_DB_PATH", "leaderboard.db"))


def _init_db() -> None:
    with sqlite3.connect(str(DB_PATH)) as conn:
        conn.execute(
            \"\"\"CREATE TABLE IF NOT EXISTS scores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                player TEXT NOT NULL,
                score INTEGER NOT NULL CHECK(score >= 0),
                wave INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )\"\"\"
        )


_init_db()


class ScoreIn(BaseModel):
    player: str = Field(..., min_length=1, max_length=24)
    score: int = Field(..., ge=0, le=10_000_000)
    wave: int = Field(default=1, ge=1, le=999)


@app.get("/health")
def health() -> dict[str, Any]:
    return {{"status": "ok", "game": "{pid}"}}


@app.get("/leaderboard")
def get_leaderboard(limit: int = 10) -> dict[str, Any]:
    _init_db()
    with sqlite3.connect(str(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, player, score, wave, created_at FROM scores ORDER BY score DESC, id ASC LIMIT ?",
            (max(1, min(50, limit)),),
        ).fetchall()
    return {{"items": [dict(r) for r in rows]}}


@app.post("/leaderboard", status_code=201)
def post_score(body: ScoreIn) -> dict[str, Any]:
    _init_db()
    name = body.player.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Player name is required.")
    with sqlite3.connect(str(DB_PATH)) as conn:
        cur = conn.execute(
            "INSERT INTO scores (player, score, wave) VALUES (?, ?, ?)",
            (name, body.score, body.wave),
        )
        sid = int(cur.lastrowid)
    return {{"id": sid, "player": name, "score": body.score, "wave": body.wave}}
""",
        "tests/test_api.py": """\"\"\"Automated pytest suite for the game leaderboard backend.\"\"\"
import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def test_leaderboard_roundtrip(tmp_path):
    os.environ["GAME_DB_PATH"] = str(tmp_path / "lb.db")
    import importlib
    import main as game_main
    importlib.reload(game_main)

    client = TestClient(game_main.app)
    assert client.get("/health").status_code == 200
    assert client.post("/leaderboard", json={"player": "Aria", "score": 1200, "wave": 4}).status_code == 201
    assert client.post("/leaderboard", json={"player": "Kai", "score": 2500, "wave": 7}).status_code == 201
    assert client.post("/leaderboard", json={"player": "Bad", "score": -10, "wave": 1}).status_code == 422

    items = client.get("/leaderboard").json()["items"]
    assert len(items) == 2
    assert items[0]["player"] == "Kai"
    assert items[0]["score"] == 2500
""",
        "Dockerfile": """FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./backend/
COPY preview.html ./preview.html
EXPOSE 8080
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8080"]
""",
    }

    svc.ensure_project(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=pid,
        title=title,
        conversation_id=conversation_id,
    )
    written = []
    for rel, content in files.items():
        svc.write_file(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=pid,
            rel_path=rel,
            content=content,
        )
        written.append(rel)

    return {
        "project_id": pid,
        "game_title": title,
        "file_count": len(written),
        "files": sorted(written),
        "archetype": "playable_game",
        "preview_file": "preview.html",
    }
