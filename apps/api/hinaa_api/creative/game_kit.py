"""A single-file HTML5 game from a short spec.

The model picks a genre, a theme, the characters and a few rules; this kit holds
the craft: a fixed-step game loop, keyboard and touch controls, scoring with a
saved best, lives and a timer, difficulty that ramps, particles, screen shake,
synthesized sound, and title, pause and game-over screens. Every genre runs in
landscape and portrait and needs no network.

window.HINA_GAME exposes start/step/press/release/state so a headless browser can
play the game for a few seconds before it is handed over.
"""

from __future__ import annotations

import html
import json
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

GENRES = ("runner", "platformer", "shooter", "snake", "breakout", "flappy", "memory", "catcher")
THEMES = {
    "neon": {"bg1": "#0b0420", "bg2": "#1a0b3d", "fg": "#f5f3ff", "accent": "#22d3ee", "accent2": "#f472b6", "ground": "#2e1065", "font": "system-ui, sans-serif"},
    "retro": {"bg1": "#1d2b53", "bg2": "#7e2553", "fg": "#fff1e8", "accent": "#ffec27", "accent2": "#00e436", "ground": "#5f574f", "font": "'Courier New', monospace"},
    "pastel": {"bg1": "#fdf2f8", "bg2": "#e0f2fe", "fg": "#334155", "accent": "#ec4899", "accent2": "#3b82f6", "ground": "#c4b5fd", "font": "system-ui, sans-serif"},
    "forest": {"bg1": "#052e16", "bg2": "#166534", "fg": "#ecfccb", "accent": "#facc15", "accent2": "#fb923c", "ground": "#3f2a14", "font": "system-ui, sans-serif"},
    "space": {"bg1": "#020617", "bg2": "#1e1b4b", "fg": "#e2e8f0", "accent": "#a78bfa", "accent2": "#fbbf24", "ground": "#334155", "font": "system-ui, sans-serif"},
    "candy": {"bg1": "#ff9a9e", "bg2": "#fecfef", "fg": "#3b0764", "accent": "#7c3aed", "accent2": "#f59e0b", "ground": "#f472b6", "font": "system-ui, sans-serif"},
    "ocean": {"bg1": "#0c4a6e", "bg2": "#0ea5e9", "fg": "#f0f9ff", "accent": "#fde047", "accent2": "#34d399", "ground": "#075985", "font": "system-ui, sans-serif"},
}
DEFAULT_SPRITES = {
    "runner": ("🏃", "🌵", "🪙"), "platformer": ("🐸", "", "⭐"), "shooter": ("🚀", "👾", ""),
    "snake": ("🐍", "", "🍎"), "breakout": ("", "", ""), "flappy": ("🐤", "", ""),
    "memory": ("", "", ""), "catcher": ("🧺", "💣", "🍎"),
}
CONTROLS = {
    "runner": "Space, ↑ or tap to jump.",
    "platformer": "← → or drag to move; you bounce automatically.",
    "shooter": "← → or drag to move; Space or hold to fire.",
    "snake": "Arrow keys or swipe to steer.",
    "breakout": "← → or drag to move the paddle; Space or tap to launch.",
    "flappy": "Space or tap to flap.",
    "memory": "Tap two cards, or arrows + Space.",
    "catcher": "← → or drag to move.",
}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class GameSpec(BaseModel):
    model_config = {"extra": "ignore"}
    title: str = Field(default="Hina Game", min_length=1, max_length=60)
    genre: Literal["runner", "platformer", "shooter", "snake", "breakout", "flappy", "memory", "catcher"] = "runner"
    theme: Literal["neon", "retro", "pastel", "forest", "space", "candy", "ocean"] = "neon"
    goal: str = Field(default="", max_length=160, description="One line shown on the title screen")
    player: Optional[str] = Field(default=None, max_length=8)
    enemy: Optional[str] = Field(default=None, max_length=8)
    collectible: Optional[str] = Field(default=None, max_length=8)
    symbols: list[str] = Field(default_factory=list, max_length=12, description="memory: card faces")
    difficulty: Literal["easy", "normal", "hard"] = "normal"
    lives: int = Field(default=3, ge=1, le=9)
    time_limit: int = Field(default=0, ge=0, le=600, description="Seconds; 0 = no timer")
    wrap_walls: bool = False
    autofire: bool = False
    sound: bool = True
    colors: dict[str, str] = Field(default_factory=dict, description="Override theme colours: bg1, bg2, fg, accent, accent2, ground")

    @field_validator("colors")
    @classmethod
    def _hex_only(cls, value: dict[str, str]) -> dict[str, str]:
        keys = {"bg1", "bg2", "fg", "accent", "accent2", "ground"}
        return {k: v for k, v in value.items() if k in keys and isinstance(v, str) and _HEX.match(v)}

    @field_validator("symbols")
    @classmethod
    def _short_symbols(cls, value: list[str]) -> list[str]:
        return [s.strip()[:8] for s in value if s and s.strip()]

    def config(self) -> dict:
        player, enemy, collectible = DEFAULT_SPRITES[self.genre]
        theme = {**THEMES[self.theme], **self.colors}
        return {
            "title": self.title, "genre": self.genre, "theme": theme, "goal": self.goal,
            "help": CONTROLS[self.genre],
            "player": self.player if self.player is not None else player,
            "enemy": self.enemy if self.enemy is not None else enemy,
            "collectible": self.collectible if self.collectible is not None else collectible,
            "symbols": self.symbols, "difficulty": self.difficulty, "lives": self.lives,
            "time_limit": self.time_limit, "wrap": self.wrap_walls, "autofire": self.autofire,
            "sound": self.sound, "key": "hina_best_" + re.sub(r"\W+", "_", self.title.lower())[:40],
        }


def build_game_html(spec: GameSpec) -> str:
    config = json.dumps(spec.config(), ensure_ascii=False).replace("<", "\\u003c")  # no </script> or <!--
    theme = {**THEMES[spec.theme], **spec.colors}
    return (PAGE.replace("__TITLE__", html.escape(spec.title))
            .replace("__BG__", theme["bg1"])
            .replace("__CONFIG__", config))


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>__TITLE__</title>
<style>
html,body{margin:0;height:100%;background:__BG__;overflow:hidden;touch-action:none;user-select:none;-webkit-user-select:none}
body{display:flex;align-items:center;justify-content:center}
canvas{display:block;image-rendering:auto;border-radius:6px;box-shadow:0 10px 40px rgba(0,0,0,.35)}
</style></head><body><canvas id="game"></canvas>
<script>
(() => {
const C = __CONFIG__;
const T = C.theme;
const errs = window.__gameErrors = [];
addEventListener('error', e => errs.push(String(e.message || e)));
const cv = document.getElementById('game'), g = cv.getContext('2d');
const portrait = innerHeight > innerWidth * 1.1;
const W = portrait ? 540 : 960, H = portrait ? 960 : 540;
cv.width = W; cv.height = H;
const fit = () => { const s = Math.min(innerWidth / W, innerHeight / H); cv.style.width = W * s + 'px'; cv.style.height = H * s + 'px'; };
addEventListener('resize', fit); fit();
const rnd = (a, b) => a + Math.random() * (b - a);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const hit = (a, b) => Math.abs(a.x - b.x) < (a.w + b.w) / 2 && Math.abs(a.y - b.y) < (a.h + b.h) / 2;
const D = {easy: .75, normal: 1, hard: 1.35}[C.difficulty] || 1;
const PAL = [T.accent, T.accent2, '#f87171', '#4ade80', '#60a5fa', '#facc15', '#c084fc', '#fb923c'];

let ac = null;
function beep(f, d = .08, type = 'square', v = .05) {
  if (!C.sound) return;
  try {
    ac = ac || new (window.AudioContext || window.webkitAudioContext)();
    const o = ac.createOscillator(), gn = ac.createGain();
    o.type = type; o.frequency.value = f; gn.gain.value = v;
    gn.gain.exponentialRampToValueAtTime(.0001, ac.currentTime + d);
    o.connect(gn).connect(ac.destination); o.start(); o.stop(ac.currentTime + d);
  } catch (e) {}
}
const SFX = {
  jump: () => beep(520, .12), coin: () => { beep(880, .06, 'triangle'); setTimeout(() => beep(1320, .08, 'triangle'), 60); },
  hit: () => beep(110, .25, 'sawtooth', .07), shoot: () => beep(760, .05, 'square', .03),
  over: () => { beep(300, .2, 'triangle'); setTimeout(() => beep(200, .3, 'triangle'), 180); },
  win: () => [523, 659, 784, 1046].forEach((f, i) => setTimeout(() => beep(f, .12, 'triangle'), i * 110)),
};

const K = {}; let pressed = false, pointer = null, swipe = null;
const KEYMAP = {ArrowLeft: 'left', KeyA: 'left', ArrowRight: 'right', KeyD: 'right', ArrowUp: 'up', KeyW: 'up',
  ArrowDown: 'down', KeyS: 'down', Space: 'action', Enter: 'action'};
function press(k) { K[k] = true; if (k === 'action' || k === 'up') pressed = true; if (G.onKey && S.mode === 'play') G.onKey(k); }
function release(k) { K[k] = false; }
addEventListener('keydown', e => {
  if (e.code === 'KeyP' || e.code === 'Escape') { togglePause(); return; }
  const k = KEYMAP[e.code]; if (!k) return; e.preventDefault(); if (!e.repeat) press(k); else K[k] = true;
});
addEventListener('keyup', e => { const k = KEYMAP[e.code]; if (k) release(k); });
const pos = e => { const r = cv.getBoundingClientRect(); return {x: (e.clientX - r.left) / r.width * W, y: (e.clientY - r.top) / r.height * H}; };
cv.addEventListener('pointerdown', e => { pointer = swipe = pos(e); pressed = true; if (G.onTap && S.mode === 'play') G.onTap(pointer); });
cv.addEventListener('pointermove', e => { if (pointer) pointer = pos(e); });
addEventListener('pointerup', e => {
  if (swipe && G.onKey && S.mode === 'play') {
    const p = pos(e), dx = p.x - swipe.x, dy = p.y - swipe.y;
    if (Math.hypot(dx, dy) > 30) G.onKey(Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 'right' : 'left') : (dy > 0 ? 'down' : 'up'));
  }
  pointer = swipe = null;
});
function steer(px) {
  if (pointer) { const d = pointer.x - px; return Math.abs(d) < 8 ? 0 : Math.sign(d) * Math.min(1, Math.abs(d) / 60); }
  return (K.right ? 1 : 0) - (K.left ? 1 : 0);
}

let best = 0; try { best = +localStorage.getItem(C.key) || 0; } catch (e) {}
const S = {mode: 'title', score: 0, bonus: 0, lives: C.lives, time: C.time_limit, t: 0, inv: 0, shake: 0, parts: [], won: false, overT: 0};
function burst(x, y, color, n = 12) {
  for (let i = 0; i < n; i++) { const a = rnd(0, 6.28), s = rnd(80, 320); S.parts.push({x, y, vx: Math.cos(a) * s, vy: Math.sin(a) * s, life: rnd(.4, .8), color}); }
}
function hurt(x, y) {
  S.lives--; S.inv = 1.2; S.shake = .35; SFX.hit(); burst(x, y, '#ff4d6d', 18);
  if (S.lives <= 0) over();
}
function over() {
  if (S.mode !== 'play') return;
  S.mode = 'over'; S.overT = 0; S.best_now = S.score > best;
  best = Math.max(best, S.score); try { localStorage.setItem(C.key, best); } catch (e) {}
  (S.won ? SFX.win : SFX.over)();
}
function win() { S.won = true; over(); }
function togglePause() { if (S.mode === 'play') S.mode = 'pause'; else if (S.mode === 'pause') S.mode = 'play'; }

function rr(x, y, w, h, r) { g.beginPath(); g.roundRect ? g.roundRect(x, y, w, h, r) : g.rect(x, y, w, h); }
function sprite(e, x, y, s, color, shape = 'round') {
  g.fillStyle = color;
  if (shape === 'round') { g.beginPath(); g.arc(x, y, s / 2, 0, 6.29); g.fill(); }
  else { rr(x - s / 2, y - s / 2, s, s, s * .22); g.fill(); }
  if (e) { g.font = Math.round(s * .78) + 'px "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(e, x, y + s * .04); }
}
function box(o, color, e) {
  g.fillStyle = color; rr(o.x - o.w / 2, o.y - o.h / 2, o.w, o.h, Math.min(o.w, o.h) * .2); g.fill();
  if (e) { const s = Math.min(o.w, o.h); g.font = Math.round(s * .8) + 'px "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(e, o.x, o.y); }
}
const dots = Array.from({length: 46}, () => ({x: rnd(0, W), y: rnd(0, H), r: rnd(1, 3), s: rnd(6, 30)}));
function background() {
  const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, T.bg1); gr.addColorStop(1, T.bg2);
  g.fillStyle = gr; g.fillRect(0, 0, W, H);
  g.fillStyle = T.fg; g.globalAlpha = .18;
  for (const d of dots) { g.beginPath(); g.arc((d.x - S.t * d.s % W + W) % W, d.y, d.r, 0, 6.29); g.fill(); }
  g.globalAlpha = 1;
}
function text(s, x, y, size, color = T.fg, align = 'center', weight = '800') {
  g.font = weight + ' ' + size + 'px ' + T.font; g.textAlign = align; g.textBaseline = 'middle'; g.fillStyle = color; g.fillText(s, x, y);
}

const GENRES = {
  runner: {
    init() { this.gy = H * .8; this.p = {x: W * .18, y: this.gy - 28, w: 44, h: 56, vy: 0, on: true}; this.obs = []; this.coins = []; this.sp = 360 * D; this.next = 1.2; this.cn = 1.5; this.dist = 0; },
    update(dt) {
      const p = this.p;
      if (pressed && p.on) { p.vy = -820; p.on = false; SFX.jump(); }
      p.vy += 2200 * dt; p.y += p.vy * dt;
      if (p.y >= this.gy - p.h / 2) { p.y = this.gy - p.h / 2; p.vy = 0; p.on = true; }
      this.sp += 9 * D * dt; this.dist += this.sp * dt; S.score = Math.floor(this.dist / 40) + S.bonus;
      if ((this.next -= dt) <= 0) { const h = rnd(36, 72); this.obs.push({x: W + 40, y: this.gy - h / 2, w: rnd(30, 46), h}); this.next = rnd(.8, 1.6) / D * (420 / this.sp) + .35; }
      if ((this.cn -= dt) <= 0) { this.coins.push({x: W + 40, y: this.gy - rnd(90, 210), w: 30, h: 30}); this.cn = rnd(1, 2.2); }
      for (const o of this.obs) { o.x -= this.sp * dt; if (S.inv <= 0 && hit(p, o)) hurt(p.x, p.y); }
      for (const c of this.coins) { c.x -= this.sp * dt; if (!c.got && hit(p, c)) { c.got = true; S.bonus += 5; SFX.coin(); burst(c.x, c.y, T.accent2, 10); } }
      this.obs = this.obs.filter(o => o.x > -60); this.coins = this.coins.filter(c => c.x > -60 && !c.got);
    },
    draw() {
      g.fillStyle = T.ground; g.fillRect(0, this.gy, W, H - this.gy);
      g.fillStyle = T.accent; g.globalAlpha = .35;
      for (let x = -(this.dist % 80); x < W; x += 80) g.fillRect(x, this.gy + 14, 40, 6);
      g.globalAlpha = 1;
      for (const o of this.obs) box(o, T.accent2, C.enemy);
      for (const c of this.coins) sprite(C.collectible, c.x, c.y, c.w, T.accent);
      if (!(S.inv > 0 && Math.floor(S.t * 12) % 2)) box(this.p, T.accent, C.player);
    },
  },
  platformer: {
    init() {
      this.p = {x: W / 2, y: H - 140, w: 40, h: 48, vy: -900}; this.y0 = this.p.y; this.high = 0;
      this.plats = [{x: W / 2, y: H - 40, w: 200, h: 14, vx: 0}]; this.items = []; this.cam = 0; this.top = H - 40;
      while (this.top > -H) this.add(this.top - rnd(70, 110));
    },
    add(y) {
      const w = rnd(80, 130) / Math.sqrt(D), moving = Math.random() < .18 * D;
      this.plats.push({x: rnd(w / 2, W - w / 2), y, w, h: 14, vx: moving ? rnd(60, 120) * (Math.random() < .5 ? -1 : 1) : 0});
      if (Math.random() < .25) this.items.push({x: rnd(30, W - 30), y: y - 44, w: 28, h: 28});
      this.top = y;
    },
    update(dt) {
      const p = this.p;
      p.x += steer(p.x) * 400 * dt; if (p.x < -20) p.x = W + 20; if (p.x > W + 20) p.x = -20;
      const py = p.y; p.vy += 1500 * dt; p.y += p.vy * dt;
      if (p.vy > 0) for (const pl of this.plats) {
        if (py + p.h / 2 <= pl.y + 2 && p.y + p.h / 2 >= pl.y && Math.abs(p.x - pl.x) < pl.w / 2 + p.w / 3) { p.y = pl.y - p.h / 2; p.vy = -880; SFX.jump(); break; }
      }
      for (const pl of this.plats) if (pl.vx) { pl.x += pl.vx * dt; if (pl.x < pl.w / 2 || pl.x > W - pl.w / 2) pl.vx *= -1; }
      if (p.y - this.cam < H * .4) this.cam = p.y - H * .4;
      while (this.top > this.cam - 80) this.add(this.top - rnd(70, 112) * Math.min(1.35, D * (1 + S.t / 150)));
      for (const it of this.items) if (!it.got && hit(p, it)) { it.got = true; S.bonus += 10; SFX.coin(); burst(it.x, it.y - this.cam, T.accent2, 10); }
      this.plats = this.plats.filter(pl => pl.y < this.cam + H + 40); this.items = this.items.filter(i => !i.got && i.y < this.cam + H + 40);
      this.high = Math.max(this.high, this.y0 - p.y); S.score = Math.floor(this.high / 10) + S.bonus;
      if (p.y - this.cam > H + 60) { hurt(p.x, H - 30); p.y = this.cam + H - 40; p.vy = -1350; }
    },
    draw() {
      g.save(); g.translate(0, -this.cam);
      for (const pl of this.plats) { g.fillStyle = pl.vx ? T.accent2 : T.accent; rr(pl.x - pl.w / 2, pl.y, pl.w, pl.h, 7); g.fill(); }
      for (const it of this.items) sprite(C.collectible, it.x, it.y, it.w, T.accent2);
      if (!(S.inv > 0 && Math.floor(S.t * 12) % 2)) box(this.p, T.accent, C.player);
      g.restore();
    },
  },
  shooter: {
    init() { this.p = {x: W / 2, y: H - 60, w: 48, h: 48}; this.b = []; this.e = []; this.eb = []; this.cd = 0; this.spawn = .6; },
    update(dt) {
      const p = this.p;
      p.x = clamp(p.x + steer(p.x) * 460 * dt, 30, W - 30);
      if ((K.action || K.up || pointer || C.autofire) && (this.cd -= dt) <= 0) { this.b.push({x: p.x, y: p.y - 30, w: 8, h: 20}); this.cd = .22; SFX.shoot(); }
      if ((this.spawn -= dt) <= 0) {
        const n = 1 + Math.floor(S.t / 20);
        for (let i = 0; i < n; i++) this.e.push({x: rnd(40, W - 40), y: -30 - i * 50, w: 44, h: 44, vy: rnd(70, 130) * D * (1 + S.t / 90), ph: rnd(0, 6), hp: Math.random() < .15 ? 3 : 1});
        this.spawn = rnd(.8, 1.5) / D;
      }
      for (const b of this.b) b.y -= 760 * dt;
      for (const e of this.e) { e.y += e.vy * dt; e.x = clamp(e.x + Math.sin(S.t * 2 + e.ph) * 60 * dt, 20, W - 20); if (Math.random() < .25 * D * dt) this.eb.push({x: e.x, y: e.y + 20, w: 8, h: 14}); }
      for (const q of this.eb) q.y += 320 * D * dt;
      for (const e of this.e) for (const b of this.b) if (!b.dead && !e.dead && hit(e, b)) {
        b.dead = true; if (--e.hp <= 0) { e.dead = true; S.bonus += 10; burst(e.x, e.y, T.accent2, 14); SFX.coin(); }
      }
      if (S.inv <= 0) {
        for (const e of this.e) if (!e.dead && hit(e, p)) { e.dead = true; hurt(p.x, p.y); }
        for (const q of this.eb) if (!q.dead && hit(q, p)) { q.dead = true; hurt(p.x, p.y); }
      }
      this.b = this.b.filter(b => !b.dead && b.y > -30); this.e = this.e.filter(e => !e.dead && e.y < H + 40); this.eb = this.eb.filter(q => !q.dead && q.y < H + 20);
      S.score = S.bonus + Math.floor(S.t);
    },
    draw() {
      g.fillStyle = T.accent; for (const b of this.b) { rr(b.x - 4, b.y - 10, 8, 20, 4); g.fill(); }
      g.fillStyle = '#ff6b6b'; for (const q of this.eb) { rr(q.x - 4, q.y - 7, 8, 14, 4); g.fill(); }
      for (const e of this.e) sprite(C.enemy, e.x, e.y, e.w, e.hp > 1 ? '#ef4444' : T.accent2);
      if (!(S.inv > 0 && Math.floor(S.t * 12) % 2)) sprite(C.player, this.p.x, this.p.y, this.p.w, T.accent, 'square');
    },
  },
  snake: {
    init() {
      this.cs = 30; this.oy = 56; this.cols = Math.floor(W / this.cs); this.rows = Math.floor((H - this.oy) / this.cs);
      this.reset(); this.rate = .13 / D; this.acc = 0; this.food = this.place();
    },
    reset() { this.s = [{x: 5, y: 5}, {x: 4, y: 5}, {x: 3, y: 5}]; this.d = this.nd = {x: 1, y: 0}; },
    place() { let f; do { f = {x: Math.floor(rnd(0, this.cols)), y: Math.floor(rnd(0, this.rows))}; } while (this.s.some(c => c.x === f.x && c.y === f.y)); return f; },
    onKey(k) { const v = {left: {x: -1, y: 0}, right: {x: 1, y: 0}, up: {x: 0, y: -1}, down: {x: 0, y: 1}}[k]; if (v && (v.x !== -this.d.x || v.y !== -this.d.y)) this.nd = v; },
    update(dt) {
      this.acc += dt;
      while (this.acc >= this.rate && S.mode === 'play') {
        this.acc -= this.rate; this.d = this.nd;
        const h = {x: this.s[0].x + this.d.x, y: this.s[0].y + this.d.y};
        if (C.wrap) { h.x = (h.x + this.cols) % this.cols; h.y = (h.y + this.rows) % this.rows; }
        if (h.x < 0 || h.y < 0 || h.x >= this.cols || h.y >= this.rows || this.s.some(c => c.x === h.x && c.y === h.y)) {
          hurt(this.s[0].x * this.cs + 15, this.oy + this.s[0].y * this.cs + 15); this.reset(); return;
        }
        this.s.unshift(h);
        if (h.x === this.food.x && h.y === this.food.y) {
          S.score += 10; SFX.coin(); burst(h.x * this.cs + 15, this.oy + h.y * this.cs + 15, T.accent2, 12);
          this.food = this.place(); this.rate = Math.max(.05, this.rate * .97);
        } else this.s.pop();
      }
    },
    draw() {
      const cs = this.cs, oy = this.oy;
      g.fillStyle = T.fg; g.globalAlpha = .06;
      for (let x = 0; x < this.cols; x++) for (let y = 0; y < this.rows; y++) if ((x + y) % 2) g.fillRect(x * cs, oy + y * cs, cs, cs);
      g.globalAlpha = 1;
      sprite(C.collectible, this.food.x * cs + cs / 2, oy + this.food.y * cs + cs / 2, cs - 2, T.accent2);
      this.s.forEach((c, i) => {
        if (i === 0) sprite(C.player, c.x * cs + cs / 2, oy + c.y * cs + cs / 2, cs, T.accent, 'square');
        else { g.fillStyle = T.accent; g.globalAlpha = 1 - Math.min(.55, i / 40); rr(c.x * cs + 2, oy + c.y * cs + 2, cs - 4, cs - 4, 7); g.fill(); g.globalAlpha = 1; }
      });
    },
  },
  breakout: {
    init() { this.pd = {x: W / 2, y: H - 40, w: 130 / Math.sqrt(D), h: 16}; this.level = 1; this.build(); this.serve(); },
    build() {
      this.br = []; const cols = portrait ? 7 : 10, rows = 4 + Math.min(this.level, 4), bw = (W - 40) / cols;
      for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++)
        this.br.push({x: 20 + bw * c + bw / 2, y: 90 + r * 30, w: bw - 6, h: 24, hp: r < this.level - 1 ? 2 : 1, col: PAL[r % PAL.length]});
    },
    serve() { this.ball = {x: this.pd.x, y: this.pd.y - 24, w: 16, h: 16, vx: rnd(-200, 200), vy: -400 * D, stuck: true}; },
    update(dt) {
      const pd = this.pd, b = this.ball;
      if (pointer) pd.x = pointer.x; else pd.x += ((K.right ? 1 : 0) - (K.left ? 1 : 0)) * 640 * dt;
      pd.x = clamp(pd.x, pd.w / 2, W - pd.w / 2);
      if (b.stuck) { b.x = pd.x; b.y = pd.y - 24; if (pressed) { b.stuck = false; SFX.jump(); } return; }
      b.x += b.vx * dt; b.y += b.vy * dt;
      if (b.x < 8 || b.x > W - 8) { b.vx *= -1; b.x = clamp(b.x, 8, W - 8); }
      if (b.y < 64) { b.vy = Math.abs(b.vy); b.y = 64; }
      if (b.vy > 0 && hit(b, pd)) {
        const off = (b.x - pd.x) / (pd.w / 2), sp = Math.min(Math.hypot(b.vx, b.vy) * 1.02, 900);
        b.vx = off * sp * .8; b.vy = -Math.sqrt(Math.max(sp * sp - b.vx * b.vx, sp * sp * .3)); SFX.jump();
      }
      for (const br of this.br) if (!br.dead && hit(b, br)) {
        if (Math.abs(b.x - br.x) / br.w > Math.abs(b.y - br.y) / br.h) b.vx *= -1; else b.vy *= -1;
        if (--br.hp <= 0) { br.dead = true; S.score += 10; burst(br.x, br.y, br.col, 10); }
        SFX.coin(); break;
      }
      this.br = this.br.filter(x => !x.dead);
      if (!this.br.length) { this.level++; S.score += 50; SFX.win(); this.build(); this.serve(); }
      if (b.y > H + 20) { hurt(b.x, H - 20); if (S.mode === 'play') this.serve(); }
    },
    draw() {
      for (const br of this.br) { g.fillStyle = br.col; g.globalAlpha = br.hp > 1 ? 1 : .85; rr(br.x - br.w / 2, br.y - br.h / 2, br.w, br.h, 6); g.fill(); }
      g.globalAlpha = 1;
      g.fillStyle = T.accent; rr(this.pd.x - this.pd.w / 2, this.pd.y - 8, this.pd.w, 16, 8); g.fill();
      sprite(C.player, this.ball.x, this.ball.y, 16, T.fg);
    },
  },
  flappy: {
    init() { this.p = {x: W * .25, y: H / 2, w: 40, h: 40, vy: 0}; this.pipes = []; this.next = 1.2; this.gap = Math.max(150, (portrait ? 270 : 210) / D); },
    update(dt) {
      const p = this.p;
      if (pressed) { p.vy = -520; SFX.jump(); }
      p.vy += 1500 * dt; p.y += p.vy * dt;
      if ((this.next -= dt) <= 0) { this.pipes.push({x: W + 50, gy: rnd(110 + this.gap / 2, H - 60 - this.gap / 2), w: 80}); this.next = 1.6 / D; }
      const sp = 220 * D * (1 + S.t / 120);
      for (const q of this.pipes) {
        q.x -= sp * dt;
        if (!q.passed && q.x < p.x) { q.passed = true; S.score += 1; SFX.coin(); }
        const top = {x: q.x, y: (q.gy - this.gap / 2) / 2, w: q.w, h: q.gy - this.gap / 2};
        const bot = {x: q.x, y: (q.gy + this.gap / 2 + H) / 2, w: q.w, h: H - (q.gy + this.gap / 2)};
        if (S.inv <= 0 && (hit(p, top) || hit(p, bot))) { hurt(p.x, p.y); p.vy = -300; }
      }
      if (p.y > H - 20 || p.y < 0) { if (S.inv <= 0) hurt(p.x, p.y); p.y = clamp(p.y, 20, H - 40); p.vy = -420; }
      this.pipes = this.pipes.filter(q => q.x > -60);
    },
    draw() {
      for (const q of this.pipes) {
        g.fillStyle = T.accent2;
        rr(q.x - q.w / 2, -10, q.w, q.gy - this.gap / 2 + 10, 10); g.fill();
        rr(q.x - q.w / 2, q.gy + this.gap / 2, q.w, H, 10); g.fill();
      }
      if (!(S.inv > 0 && Math.floor(S.t * 12) % 2)) {
        g.save(); g.translate(this.p.x, this.p.y); g.rotate(clamp(this.p.vy / 900, -.5, .8));
        sprite(C.player, 0, 0, this.p.w, T.accent); g.restore();
      }
    },
  },
  memory: {
    init() {
      const base = C.symbols.length >= 2 ? C.symbols : ['🍎', '🚀', '🎵', '🐱', '⭐', '🌈', '⚽', '🍩'];
      const faces = Array.from({length: 8}, (_, i) => base[i % base.length]);
      const deck = faces.flatMap((f, i) => [{f, id: i}, {f, id: i}]);
      for (let i = deck.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [deck[i], deck[j]] = [deck[j], deck[i]]; }
      const size = Math.min((W - 40) / 4, (H - 110) / 4) - 10, ox = (W - 4 * (size + 10)) / 2 + 5, oy = 80 + (H - 90 - 4 * (size + 10)) / 2;
      this.cards = deck.map((c, i) => ({...c, x: ox + (i % 4) * (size + 10) + size / 2, y: oy + Math.floor(i / 4) * (size + 10) + size / 2, w: size, h: size, open: false, done: false}));
      this.sel = []; this.wait = 0; this.moves = 0; this.cur = 0;
    },
    flip(c) {
      if (!c || c.open || c.done || this.sel.length >= 2) return;
      c.open = true; this.sel.push(c); beep(660, .05, 'triangle');
      if (this.sel.length === 2) { this.moves++; this.wait = .7; }
    },
    onTap(pt) { this.flip(this.cards.find(c => Math.abs(c.x - pt.x) < c.w / 2 && Math.abs(c.y - pt.y) < c.h / 2)); },
    onKey(k) {
      const d = {left: -1, right: 1, up: -4, down: 4}[k];
      if (d) this.cur = (this.cur + d + 16) % 16; else if (k === 'action') this.flip(this.cards[this.cur]);
    },
    update(dt) {
      if (this.sel.length === 2 && (this.wait -= dt) <= 0) {
        const [a, b] = this.sel;
        if (a.id === b.id) { a.done = b.done = true; SFX.coin(); burst(a.x, a.y, T.accent2, 10); burst(b.x, b.y, T.accent2, 10); }
        else { a.open = b.open = false; }
        this.sel = [];
      }
      const found = this.cards.filter(c => c.done).length / 2;
      S.score = Math.max(0, found * 100 - this.moves * 5) + (C.time_limit ? Math.ceil(S.time) : 0);
      if (found === 8) win();
    },
    draw() {
      this.cards.forEach((c, i) => {
        g.fillStyle = c.done ? T.accent2 : c.open ? T.fg : T.accent;
        g.globalAlpha = c.done ? .55 : 1; rr(c.x - c.w / 2, c.y - c.h / 2, c.w, c.h, 14); g.fill(); g.globalAlpha = 1;
        if (c.open || c.done) { g.font = Math.round(c.w * .5) + 'px "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = T.bg1; g.fillText(c.f, c.x, c.y); }
        else text('?', c.x, c.y, Math.round(c.w * .4), T.bg1);
        if (i === this.cur && S.mode === 'play') { g.strokeStyle = T.fg; g.lineWidth = 4; rr(c.x - c.w / 2 - 4, c.y - c.h / 2 - 4, c.w + 8, c.h + 8, 16); g.stroke(); }
      });
      text('Moves ' + this.moves, W / 2, H - 22, 20, T.fg, 'center', '600');
    },
  },
  catcher: {
    init() { this.p = {x: W / 2, y: H - 50, w: 90, h: 40}; this.items = []; this.next = .5; },
    update(dt) {
      const p = this.p;
      p.x = clamp(p.x + steer(p.x) * 560 * dt, 45, W - 45);
      if ((this.next -= dt) <= 0) {
        const bad = Math.random() < .25 * D;
        this.items.push({x: rnd(30, W - 30), y: -30, w: 38, h: 38, bad, vy: rnd(160, 260) * D * (1 + S.t / 60)});
        this.next = rnd(.4, .9) / D / (1 + S.t / 90);
      }
      for (const it of this.items) {
        it.y += it.vy * dt;
        if (!it.gone && hit(it, p)) {
          it.gone = true;
          if (it.bad) { if (S.inv <= 0) hurt(it.x, it.y); } else { S.score += 10; SFX.coin(); burst(it.x, it.y, T.accent2, 8); }
        }
      }
      this.items = this.items.filter(it => !it.gone && it.y < H + 40);
    },
    draw() {
      for (const it of this.items) sprite(it.bad ? C.enemy : C.collectible, it.x, it.y, it.w, it.bad ? '#ef4444' : T.accent2);
      if (!(S.inv > 0 && Math.floor(S.t * 12) % 2)) box(this.p, T.accent, C.player);
    },
  },
};
const G = GENRES[C.genre] || GENRES.runner;

function reset() { Object.assign(S, {score: 0, bonus: 0, lives: C.lives, time: C.time_limit, t: 0, inv: 0, parts: [], won: false}); G.init(); }
function start() { reset(); S.mode = 'play'; pressed = false; }
function hud() {
  g.fillStyle = 'rgba(0,0,0,.22)'; g.fillRect(0, 0, W, 50);
  text('Score ' + S.score, 18, 25, 24, T.fg, 'left');
  text('Best ' + Math.max(best, S.score), W / 2, 25, 20, T.fg, 'center', '600');
  let right = W - 18;
  if (C.time_limit) { text(Math.ceil(S.time) + 's', right, 25, 22, S.time < 10 ? '#f87171' : T.fg, 'right'); right -= 80; }
  if (C.genre !== 'memory') text('♥'.repeat(Math.max(0, Math.min(S.lives, 9))), right, 25, 24, '#f87171', 'right');
}
function panel(lines) {
  g.fillStyle = 'rgba(0,0,0,.5)'; g.fillRect(0, 0, W, H);
  const pw = Math.min(W - 60, 620), ph = 70 + lines.length * 52;
  g.fillStyle = T.bg1; g.globalAlpha = .92; rr((W - pw) / 2, (H - ph) / 2, pw, ph, 22); g.fill(); g.globalAlpha = 1;
  g.strokeStyle = T.accent; g.lineWidth = 3; g.stroke();
  lines.forEach(([s, size, color], i) => {
    g.font = '800 ' + size + 'px ' + T.font;
    const fitSize = Math.max(12, Math.floor(size * Math.min(1, (pw - 48) / Math.max(1, g.measureText(s).width))));
    text(s, W / 2, (H - ph) / 2 + 60 + i * 52, fitSize, color || T.fg);
  });
}
function draw() {
  g.save();
  if (S.shake > 0) g.translate(rnd(-8, 8) * S.shake * 2.5, rnd(-8, 8) * S.shake * 2.5);
  background(); G.draw();
  for (const p of S.parts) { g.globalAlpha = Math.max(0, p.life * 1.6); g.fillStyle = p.color; g.fillRect(p.x - 3, p.y - 3, 6, 6); }
  g.globalAlpha = 1;
  g.restore();
  if (S.mode !== 'title') hud();
  const blink = Math.floor(performance.now() / 500) % 2 ? T.fg : T.accent;
  if (S.mode === 'title') panel([[C.title, Math.min(56, Math.floor(1100 / Math.max(8, C.title.length))), T.accent], ...(C.goal ? [[C.goal, 20]] : []), [C.help, 18], ['Tap or press Space to start', 22, blink]]);
  else if (S.mode === 'pause') panel([['Paused', 44, T.accent], ['Press P to continue', 20]]);
  else if (S.mode === 'over') panel([[S.won ? 'You win!' : 'Game over', 48, S.won ? T.accent2 : T.accent], ['Score ' + S.score + (S.best_now ? '  ·  new best!' : ''), 26], ['Tap or press Space to play again', 20, blink]]);
}
function step(dt) {
  dt = Math.min(dt, 1 / 20);
  if (S.mode === 'title' && pressed) start();
  else if (S.mode === 'over') { S.overT += dt; if (pressed && S.overT > .6) start(); }
  else if (S.mode === 'play') {
    S.t += dt; S.inv = Math.max(0, S.inv - dt);
    if (C.time_limit) { S.time -= dt; if (S.time <= 0) { S.time = 0; win(); } }
    if (S.mode === 'play') G.update(dt);
  }
  S.shake = Math.max(0, S.shake - dt);
  for (const p of S.parts) { p.x += p.vx * dt; p.y += p.vy * dt; p.vy += 600 * dt; p.life -= dt; }
  S.parts = S.parts.filter(p => p.life > 0);
  pressed = false;
  draw();
}
reset(); S.mode = 'title';
let manual = false, last = performance.now();
function loop(now) { if (!manual) step((now - last) / 1000); last = now; requestAnimationFrame(loop); }
requestAnimationFrame(loop);
window.HINA_GAME = {
  start, step, press, release, manual: () => { manual = true; },
  get state() { return {mode: S.mode, score: S.score, lives: S.lives, time: S.time, genre: C.genre}; },
};
})();
</script></body></html>
"""
