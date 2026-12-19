"""Scene library: a short JSON plan becomes a finished, timed motion-graphics page.

A model that cannot write 300 lines of GSAP can still write
    {"type": "stat", "say": "We grew 240 percent.", "value": 240, "suffix": "%"}
and this module turns it into polished animation: themed type, eased motion,
transitions, a living background, words that land on the voice. The heavy craft
lives here, in tested code, so even a small or free model makes good videos.

compile_plan() takes the plan plus the measured schedule (each scene's start and
end, and the word times of its voice line) and returns one self-contained HTML
document whose window.hinaSeek(t) draws any frame. render_html_video records it.
"""

from __future__ import annotations

import json
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

SCENE_TYPES = ("title", "kinetic", "list", "stat", "chart", "quote", "icons", "image",
               "character", "compare", "steps", "outro", "cinematic", "animation")

THEMES: dict[str, dict[str, str]] = {
    "neon": {"bg1": "#1d1236", "bg2": "#07060d", "fg": "#ffffff", "muted": "#c9c2ff",
             "a": "#ff5fa2", "b": "#ffb86b", "c": "#8a7bff", "font": "Inter", "display": "Inter"},
    "sunset": {"bg1": "#3a1530", "bg2": "#120812", "fg": "#fff6ee", "muted": "#ffd3b8",
               "a": "#ff7a59", "b": "#ffcf5c", "c": "#ff4f8b", "font": "Poppins", "display": "Poppins"},
    "ocean": {"bg1": "#0b2a4a", "bg2": "#030b17", "fg": "#f2fbff", "muted": "#9fd8ff",
              "a": "#33d1ff", "b": "#5cffc8", "c": "#4f7bff", "font": "Inter", "display": "Space Grotesk"},
    "forest": {"bg1": "#13301f", "bg2": "#06110a", "fg": "#f4fff6", "muted": "#b6e8c4",
               "a": "#5ee08a", "b": "#e8f56b", "c": "#36c2a8", "font": "Inter", "display": "Space Grotesk"},
    "mono": {"bg1": "#202020", "bg2": "#0a0a0a", "fg": "#ffffff", "muted": "#bdbdbd",
             "a": "#ffffff", "b": "#d8d8d8", "c": "#9a9a9a", "font": "Inter", "display": "Inter"},
    "paper": {"bg1": "#fbf7f0", "bg2": "#efe6d8", "fg": "#1c1a17", "muted": "#6b635a",
              "a": "#e4572e", "b": "#2e86ab", "c": "#f3a712", "font": "Inter", "display": "Playfair Display"},
    "royal": {"bg1": "#1a1446", "bg2": "#0a0820", "fg": "#ffffff", "muted": "#d6ccff",
              "a": "#ffd166", "b": "#ef476f", "c": "#06d6a0", "font": "Poppins", "display": "Poppins"},
    "cinema": {"bg1": "#1a1612", "bg2": "#050403", "fg": "#f6efe4", "muted": "#cdbfa8",
               "a": "#e9b872", "b": "#f6dfb1", "c": "#5fa8a0", "font": "Inter", "display": "Cinzel"},
}
LOOKS = ("clean", "cinematic")
SETTINGS = ("mountains", "city", "forest", "beach", "desert", "space")
TIMES = ("day", "sunset", "night", "dawn")
CAMERAS = ("push", "pull", "pan-left", "pan-right", "rise", "still")
ACTIONS = ("walk", "run", "wave", "jump", "talk", "sit")

BACKGROUNDS = ("particles", "grid", "waves", "gradient", "bokeh")
TRANSITIONS = ("fade", "slide", "zoom", "wipe", "blur")


class Scene(BaseModel):
    """One beat of the video. Only `type` is required; every field has a sensible default."""

    model_config = {"extra": "ignore"}
    type: Literal["title", "kinetic", "list", "stat", "chart", "quote", "icons", "image",
                  "character", "compare", "steps", "outro", "cinematic", "animation"]
    say: Optional[str] = Field(default=None, max_length=600, description="Voiceover for this scene")
    seconds: float = Field(default=3.0, ge=0.8, le=30, description="Length when the scene has no voice")
    title: Optional[str] = Field(default=None, max_length=140)
    subtitle: Optional[str] = Field(default=None, max_length=200)
    text: Optional[str] = Field(default=None, max_length=400)
    items: list[Any] = Field(default_factory=list, max_length=8)
    value: Optional[float] = None
    prefix: str = Field(default="", max_length=8)
    suffix: str = Field(default="", max_length=12)
    label: Optional[str] = Field(default=None, max_length=120)
    author: Optional[str] = Field(default=None, max_length=80)
    image: Optional[str] = Field(default=None, max_length=2000, description="https URL or a Hina document name")
    left: Optional[dict] = None
    right: Optional[dict] = None
    cta: Optional[str] = Field(default=None, max_length=80)
    mood: Literal["happy", "excited", "calm", "thinking", "surprised"] = "happy"
    transition: Optional[Literal["fade", "slide", "zoom", "wipe", "blur"]] = None
    # cinematic and animation scenes paint a layered 2D world the camera moves through
    setting: Literal["mountains", "city", "forest", "beach", "desert", "space"] = "mountains"
    time: Literal["day", "sunset", "night", "dawn"] = "sunset"
    camera: Optional[Literal["push", "pull", "pan-left", "pan-right", "rise", "still"]] = None
    action: Literal["walk", "run", "wave", "jump", "talk", "sit"] = "walk"
    actor: Literal["mascot", "none"] = "mascot"
    align: Literal["low", "center"] = "low"

    @field_validator("items", mode="before")
    @classmethod
    def _items(cls, value):
        return value if isinstance(value, list) else ([] if value is None else [value])


class VideoPlan(BaseModel):
    model_config = {"extra": "ignore"}
    scenes: list[Scene] = Field(..., min_length=1, max_length=30)
    theme: str = "neon"
    background: Literal["particles", "grid", "waves", "gradient", "bokeh"] = "particles"
    transition: Literal["fade", "slide", "zoom", "wipe", "blur"] = "slide"
    colors: Optional[dict[str, str]] = None
    brand: Optional[str] = Field(default=None, max_length=40, description="Small brand mark shown in a corner")
    look: Literal["clean", "cinematic"] = Field(default="clean", description="cinematic: letterbox, film grade, grain, light leak")


def theme_for(plan: VideoPlan) -> dict[str, str]:
    theme = dict(THEMES.get(plan.theme, THEMES["neon"]))
    for key, value in (plan.colors or {}).items():
        if key in ("bg1", "bg2", "fg", "muted", "a", "b", "c") and isinstance(value, str) and value.startswith("#") \
                and len(value) in (4, 7) and all(ch in "0123456789abcdefABCDEF" for ch in value[1:]):
            theme[key] = value
    return theme


def schedule(plan: VideoPlan, clips: list, *, lead_in: float = 0.35, tail: float = 0.45) -> tuple[list[dict], float]:
    """Absolute start/end of every scene, and where each voice line must start.

    `clips` holds one entry per scene with `say` (in order), each with a
    duration. Their `start` is set here, so voice and picture share one clock.
    """
    out: list[dict] = []
    cursor = 0.0
    voiced = iter(clips)
    for i, scene in enumerate(plan.scenes):
        start = cursor
        clip = next(voiced, None) if scene.say else None
        if clip is not None:
            clip.start = round(start + (lead_in if i == 0 else 0.3), 3)
            end = max(clip.start + clip.duration + tail, start + 1.2)
            words = [{"w": w.text, "s": round(clip.start + w.start, 3), "e": round(clip.start + w.end, 3)}
                     for w in clip.words]
        else:
            end = start + scene.seconds
            words = []
        out.append({"start": round(start, 3), "end": round(end, 3), "words": words})
        cursor = end
    return out, round(cursor + 0.2, 2)


def _scene_data(scene: Scene, resolve_image) -> dict:
    data = scene.model_dump(exclude={"seconds"})
    if scene.image:
        data["image"] = resolve_image(scene.image)
    items = []
    for item in scene.items:
        if isinstance(item, dict):
            items.append({k: (str(v)[:120] if not isinstance(v, (int, float)) else v) for k, v in item.items()})
        else:
            items.append({"label": str(item)[:120]})
    data["items"] = items
    return data


def compile_plan(plan: VideoPlan, timing: list[dict], aspect_size: tuple[int, int], *,
                 captions: bool = True, resolve_image=lambda src: src) -> str:
    width, height = aspect_size
    theme = theme_for(plan)
    scenes = []
    for scene, slot in zip(plan.scenes, timing):
        scenes.append({"type": scene.type, "start": slot["start"], "end": slot["end"], "words": slot["words"],
                       "transition": scene.transition or plan.transition, "data": _scene_data(scene, resolve_image)})
    config = {"W": width, "H": height, "bg": plan.background, "brand": plan.brand or "",
              "captionSpace": captions, "theme": theme, "look": plan.look}
    payload = json.dumps({"scenes": scenes, "config": config}, ensure_ascii=False).replace("</", "<\\/")
    fonts = sorted({theme["font"], theme["display"]})
    font_q = "&".join("family=" + f.replace(" ", "+") + ":wght@400;600;800;900" for f in fonts)
    return (PAGE.replace("__FONTS__", font_q)
            .replace("__W__", str(width)).replace("__H__", str(height))
            .replace("__PLAN__", payload))


PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?__FONTS__&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:__W__px;height:__H__px;overflow:hidden}
body{background:#000;font-family:var(--font),Inter,Arial,sans-serif;color:var(--fg)}
#bg{position:absolute;inset:0}
#stage{position:absolute;inset:0;transform-origin:50% 45%}
.sc{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;
  padding:6% 7% var(--padb) 7%;opacity:0;text-align:center;will-change:transform,opacity,filter,clip-path}
.disp{font-family:var(--display),var(--font),Arial,sans-serif}
.grad{background:linear-gradient(110deg,var(--a),var(--b) 55%,var(--c));-webkit-background-clip:text;background-clip:text;color:transparent}
.h1{font-weight:900;letter-spacing:-.035em;line-height:.98}
.kick{font-size:calc(var(--u)*2.6);font-weight:800;letter-spacing:.35em;text-transform:uppercase;color:var(--a);margin-bottom:calc(var(--u)*2)}
.sub{font-size:calc(var(--u)*3.4);font-weight:600;color:var(--muted);margin-top:calc(var(--u)*2.4);max-width:85%}
.w{display:inline-block;margin:0 .12em;will-change:transform,opacity}
/* A gradient on the parent does not paint through animated inline-block words, so each word carries its own. */
.grad .w{background-image:linear-gradient(110deg,var(--a),var(--b) 55%,var(--c));-webkit-background-clip:text;background-clip:text;color:transparent;padding:0 .04em}
.card{background:color-mix(in srgb,var(--fg) 7%,transparent);border:2px solid color-mix(in srgb,var(--fg) 12%,transparent);
  border-radius:calc(var(--u)*2.2);box-shadow:0 calc(var(--u)*2) calc(var(--u)*5) rgba(0,0,0,.35)}
.list{display:flex;flex-direction:column;gap:calc(var(--u)*1.8);align-items:stretch;min-width:60%}
.li{display:flex;align-items:center;gap:calc(var(--u)*2);padding:calc(var(--u)*1.6) calc(var(--u)*2.6);font-size:calc(var(--u)*3.6);font-weight:700;text-align:left}
.dot{flex:none;width:calc(var(--u)*4.2);height:calc(var(--u)*4.2);border-radius:50%;display:flex;align-items:center;justify-content:center;
  font-size:calc(var(--u)*2.2);font-weight:900;color:#111;background:var(--a)}
.ttl{font-size:calc(var(--u)*5.2);font-weight:900;letter-spacing:-.02em;margin-bottom:calc(var(--u)*3)}
.stat{font-size:calc(var(--u)*22);font-weight:900;letter-spacing:-.05em;line-height:1}
.lbl{font-size:calc(var(--u)*3.8);font-weight:700;color:var(--muted);margin-top:calc(var(--u)*1.5)}
.chart{display:flex;align-items:flex-end;gap:calc(var(--u)*2.4);height:calc(var(--u)*34);width:80%;border-bottom:3px solid color-mix(in srgb,var(--fg) 25%,transparent)}
.bar{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%}
.bar i{display:block;width:100%;border-radius:calc(var(--u)*1.2) calc(var(--u)*1.2) 0 0;background:linear-gradient(var(--b),var(--a))}
.bar b{font-size:calc(var(--u)*3);font-weight:900;margin-bottom:calc(var(--u)*.8)}
.bar span{position:absolute;margin-top:calc(var(--u)*1)}
.blabels{display:flex;gap:calc(var(--u)*2.4);width:80%;margin-top:calc(var(--u)*1.2)}
.blabels span{flex:1;font-size:calc(var(--u)*2.4);font-weight:700;color:var(--muted)}
.qmark{font-size:calc(var(--u)*18);line-height:.6;font-weight:900;height:calc(var(--u)*9)}
.quote{font-size:calc(var(--u)*5.2);font-weight:800;line-height:1.15;max-width:88%;letter-spacing:-.01em}
.auth{font-size:calc(var(--u)*3);color:var(--muted);margin-top:calc(var(--u)*3);font-weight:600}
.icons{display:flex;flex-wrap:wrap;gap:calc(var(--u)*2.6);justify-content:center;max-width:92%}
.pill{display:flex;align-items:center;gap:calc(var(--u)*1.8);padding:calc(var(--u)*1.8) calc(var(--u)*3);border-radius:999px;font-size:calc(var(--u)*4.2);font-weight:800}
.pill em{font-style:normal;width:calc(var(--u)*6.6);height:calc(var(--u)*6.6);border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:calc(var(--u)*3.6)}
.imgwrap{position:relative;width:86%;height:72%;overflow:hidden;border-radius:calc(var(--u)*2.4)}
.imgwrap img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.cap{position:absolute;left:0;right:0;bottom:0;padding:calc(var(--u)*3);font-size:calc(var(--u)*3.6);font-weight:800;text-align:left;
  background:linear-gradient(transparent,rgba(0,0,0,.75))}
.charrow{display:flex;align-items:center;gap:calc(var(--u)*3)}
.bubble{position:relative;max-width:calc(var(--u)*60);padding:calc(var(--u)*2.4) calc(var(--u)*3);font-size:calc(var(--u)*3.8);font-weight:800;text-align:left;
  background:var(--fg);color:var(--bg2);border-radius:calc(var(--u)*3)}
.cols{display:flex;gap:calc(var(--u)*3);width:92%}
.col{flex:1;padding:calc(var(--u)*3);text-align:left}
.col h3{font-size:calc(var(--u)*4.4);font-weight:900;margin-bottom:calc(var(--u)*2)}
.col p{font-size:calc(var(--u)*3.2);font-weight:700;margin:calc(var(--u)*1.2) 0;color:var(--muted)}
.steps{position:relative;display:flex;justify-content:space-between;width:88%;margin-top:calc(var(--u)*4)}
.track{position:absolute;left:4%;right:4%;top:calc(var(--u)*2.8);height:calc(var(--u)*.8);border-radius:9px;background:color-mix(in srgb,var(--fg) 15%,transparent)}
.track i{display:block;height:100%;border-radius:9px;background:linear-gradient(90deg,var(--c),var(--a))}
.step{position:relative;flex:1;display:flex;flex-direction:column;align-items:center}
.step .dot{width:calc(var(--u)*6.4);height:calc(var(--u)*6.4);font-size:calc(var(--u)*3)}
.step span{font-size:calc(var(--u)*3);font-weight:800;margin-top:calc(var(--u)*1.6);max-width:90%}
.brand{position:absolute;top:4%;left:4%;font-size:calc(var(--u)*2.4);font-weight:900;letter-spacing:.2em;text-transform:uppercase;opacity:.75}
.cta{margin-top:calc(var(--u)*4);padding:calc(var(--u)*1.8) calc(var(--u)*4.4);border-radius:999px;font-size:calc(var(--u)*3.6);font-weight:900;color:#111;
  background:linear-gradient(110deg,var(--a),var(--b))}
canvas.world{position:absolute;inset:0;width:100%;height:100%;z-index:-1}
.cine,.anim{padding:0}
.cimg{position:absolute;inset:0;overflow:hidden;z-index:-1}.cimg img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.cshade{position:absolute;inset:0;z-index:-1;background:linear-gradient(to top,rgba(0,0,0,.55),transparent 45%,transparent 70%,rgba(0,0,0,.25))}
.cbox{position:absolute;left:7%;right:7%;display:flex;flex-direction:column;align-items:center;text-align:center}
.cbox.mid{top:42%;transform:translateY(-50%)}.cbox.low{bottom:calc(var(--padb) + 9%)}
.ckick{font-size:calc(var(--u)*2.2);font-weight:700;letter-spacing:.5em;text-transform:uppercase;color:var(--muted);margin-bottom:calc(var(--u)*2)}
.crow{display:flex;align-items:center;gap:calc(var(--u)*2.4)}.crow i{display:block;height:2px;background:var(--a);opacity:.85}
.ctitle{font-weight:800;text-transform:uppercase;line-height:1.05;background:linear-gradient(100deg,var(--fg) 42%,#fff 50%,var(--fg) 58%);
  background-size:300% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;text-shadow:0 0 calc(var(--u)*4) rgba(0,0,0,.35)}
.csub{font-size:calc(var(--u)*2.8);font-weight:500;letter-spacing:.12em;color:var(--fg);margin-top:calc(var(--u)*2.2)}
.atop{position:absolute;top:12%;left:7%;right:7%;display:flex;flex-direction:column;align-items:center;gap:calc(var(--u)*2)}
.look{position:absolute;inset:0;pointer-events:none;z-index:5}
.lb{position:absolute;left:0;right:0;background:#000}
.tone{position:absolute;inset:0;background:linear-gradient(135deg,rgba(0,120,140,.55),rgba(255,140,60,.5));mix-blend-mode:soft-light;opacity:.55}
.leak{position:absolute;inset:0;mix-blend-mode:screen}
.vig{position:absolute;inset:0;background:radial-gradient(ellipse at center,transparent 55%,rgba(0,0,0,.6) 100%)}
.grain{position:absolute;inset:0;width:100%;height:100%;opacity:.09;mix-blend-mode:overlay;image-rendering:pixelated}
.cine,.anim{isolation:isolate}
</style></head>
<body>
<canvas id="bg" width="__W__" height="__H__"></canvas>
<div id="stage"></div>
<script>
(() => {
const P = __PLAN__;
const C = P.config, T = C.theme, W = C.W, H = C.H, U = Math.min(W, H) / 100, PORT = H > W;
const root = document.documentElement.style;
for (const k of ['bg1','bg2','fg','muted','a','b','c']) root.setProperty('--' + k, T[k]);
root.setProperty('--font', "'" + T.font + "'"); root.setProperty('--display', "'" + T.display + "'");
root.setProperty('--u', U + 'px');
root.setProperty('--padb', C.captionSpace ? (PORT ? '30%' : '17%') : '6%');
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ease = x => 1 - Math.pow(1 - clamp(x), 3);
const inout = x => { x = clamp(x); return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
const back = x => { x = clamp(x); const c = 1.6; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));
const mk = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const words = s => esc(s).split(/\s+/).filter(Boolean).map(w => '<span class="w">' + w + '</span>').join('');
// A first guess from the text length, then measured: on the frame a scene first shows, each fitted
// block shrinks until no word runs past its box and it fits its height budget.
const fit = (el, text, base, min, maxh = .42) => { const n = String(text || '').length; el.style.fontSize = Math.max(min, base - Math.max(0, n - 14) * base / 60) * U + 'px'; el.dataset.fit = min * U; el.dataset.maxh = maxh * H; };
const refit = sc => sc.querySelectorAll('[data-fit]').forEach(el => {
  const min = +el.dataset.fit, maxh = +el.dataset.maxh; let fs = parseFloat(el.style.fontSize) || min;
  for (let i = 0; i < 40 && fs > min && (el.scrollWidth > el.clientWidth + 1 || el.offsetHeight > maxh); i++) { fs = Math.max(min, fs * .94); el.style.fontSize = fs + 'px'; }
});
// When a scene's words mention an item, it appears on that word; otherwise items are spread over the scene.
const cueTimes = (sc, labels) => {
  const span = Math.max(sc.end - sc.start - 1.2, .6);
  return labels.map((lab, i) => {
    const key = String(lab || '').toLowerCase().split(/\s+/).find(k => k.length > 2) || '';
    const hit = key && sc.words.find(w => w.w.toLowerCase().replace(/[^\w\u0900-\u097F]/g, '').includes(key.replace(/[^\w\u0900-\u097F]/g, '')));
    return hit ? hit.s - .08 : sc.start + .35 + span * i / Math.max(labels.length, 1);
  });
};
const popIn = (el, t, at, dist = 3) => { const p = back((t - at) / .5); el.style.opacity = clamp((t - at) / .25); el.style.transform = `translateY(${(1 - clamp(p, 0, 1.2)) * dist * U}px) scale(${.85 + .15 * Math.min(p, 1.1)})`; };

const B = {}, Up = {};
B.title = (el, d, sc) => {
  el.innerHTML = (d.text ? '<div class="kick">' + esc(d.text) + '</div>' : '') +
    '<div class="h1 disp grad">' + words(d.title || d.say || '') + '</div>' + (d.subtitle ? '<div class="sub">' + esc(d.subtitle) + '</div>' : '');
  fit(el.querySelector('.h1'), d.title || d.say, PORT ? 15 : 12, 6);
};
Up.title = (el, d, t, sc) => {
  el.querySelectorAll('.h1 .w').forEach((w, i) => popIn(w, t, sc.start + .15 + i * .09, 6));
  const s = el.querySelector('.sub'); if (s) popIn(s, t, sc.start + .65, 2);
  const k = el.querySelector('.kick'); if (k) { k.style.opacity = clamp((t - sc.start - .05) / .4); k.style.letterSpacing = (.6 - .25 * ease((t - sc.start) / .8)) + 'em'; }
};
B.kinetic = (el, d) => {
  const txt = d.text || d.say || d.title || '';
  el.innerHTML = '<div class="h1 disp">' + words(txt) + '</div>'; fit(el.firstChild, txt, PORT ? 11 : 9, 5);
  // Words follow the voice only when the screen text is the spoken line; a short slogan is paced on its own.
  const norm = x => String(x || '').toLowerCase().replace(/[^\w\u0900-\u097F ]/g, '').trim();
  el.dataset.sync = norm(txt) === norm(d.say) ? '1' : '';
};
Up.kinetic = (el, d, t, sc) => {
  const ws = el.querySelectorAll('.w'), sync = el.dataset.sync === '1';
  const pace = Math.min(.35, Math.max(.12, (sc.end - sc.start - 1) / Math.max(ws.length, 1)));
  ws.forEach((w, i) => {
    const sw = sync ? sc.words[i] : null;
    const at = sw ? sw.s - .05 : sc.start + .25 + i * pace;
    const cur = sw ? (t >= sw.s && t < sw.e + .05) : (t >= at && t < at + pace + .1);
    popIn(w, t, at, 4);
    w.style.color = cur ? T.a : '';
  });
};
B.list = (el, d) => {
  el.innerHTML = (d.title ? '<div class="ttl disp">' + esc(d.title) + '</div>' : '') + '<div class="list">' +
    d.items.map((it, i) => '<div class="li card"><span class="dot">' + (it.icon ? esc(it.icon) : i + 1) + '</span><span>' + esc(it.label || it.text || '') + '</span></div>').join('') + '</div>';
};
Up.list = (el, d, t, sc) => {
  const tt = el.querySelector('.ttl'); if (tt) popIn(tt, t, sc.start + .1, 2);
  const at = cueTimes(sc, d.items.map(i => i.label || i.text));
  el.querySelectorAll('.li').forEach((li, i) => { const p = back((t - at[i]) / .5); li.style.opacity = clamp((t - at[i]) / .25); li.style.transform = `translateX(${(1 - Math.min(p, 1.1)) * -8 * U}px)`; });
};
B.stat = (el, d) => { el.innerHTML = '<div class="stat disp grad">0</div>' + (d.label || d.title ? '<div class="lbl">' + esc(d.label || d.title) + '</div>' : ''); };
Up.stat = (el, d, t, sc) => {
  const v = Number(d.value || 0), dec = String(d.value).includes('.') ? (String(d.value).split('.')[1] || '').length : 0;
  const k = inout((t - sc.start - .25) / 1.3);
  el.querySelector('.stat').textContent = (d.prefix || '') + (v * k).toLocaleString('en-US', {minimumFractionDigits: dec, maximumFractionDigits: dec}) + (d.suffix || '');
  el.querySelector('.stat').style.transform = `scale(${.7 + .3 * back((t - sc.start) / .7)})`;
  const l = el.querySelector('.lbl'); if (l) popIn(l, t, sc.start + .9, 2);
};
B.chart = (el, d) => {
  const max = Math.max(1, ...d.items.map(i => Number(i.value) || 0));
  el.innerHTML = (d.title ? '<div class="ttl disp">' + esc(d.title) + '</div>' : '') + '<div class="chart">' +
    d.items.map(i => '<div class="bar" data-h="' + ((Number(i.value) || 0) / max) + '"><b>' + esc(i.value) + '</b><i></i></div>').join('') + '</div>' +
    '<div class="blabels">' + d.items.map(i => '<span>' + esc(i.label) + '</span>').join('') + '</div>';
};
Up.chart = (el, d, t, sc) => {
  const tt = el.querySelector('.ttl'); if (tt) popIn(tt, t, sc.start + .1, 2);
  el.querySelectorAll('.bar').forEach((b, i) => {
    const k = inout((t - sc.start - .4 - i * .18) / .9);
    b.querySelector('i').style.height = (Number(b.dataset.h) * k * 88) + '%';
    b.querySelector('b').style.opacity = clamp(k * 1.5 - .4);
  });
};
B.quote = (el, d) => { el.innerHTML = '<div class="qmark grad disp">“</div><div class="quote disp">' + words(d.text || d.say || '') + '</div>' + (d.author ? '<div class="auth">— ' + esc(d.author) + '</div>' : ''); fit(el.querySelector('.quote'), d.text || d.say, 5.2, 3, .5); };
Up.quote = (el, d, t, sc) => {
  el.querySelector('.qmark').style.transform = `scale(${back((t - sc.start) / .6)})`;
  el.querySelectorAll('.quote .w').forEach((w, i) => { const at = sc.words[i] ? sc.words[i].s - .05 : sc.start + .3 + i * .12; w.style.opacity = .15 + .85 * clamp((t - at) / .25); });
  const a = el.querySelector('.auth'); if (a) popIn(a, t, sc.end - 1.4, 2);
};
B.icons = (el, d) => {
  const cols = [T.a, T.b, T.c];
  el.innerHTML = (d.title ? '<div class="ttl disp">' + esc(d.title) + '</div>' : '') + '<div class="icons">' +
    d.items.map((it, i) => '<div class="pill card"><em style="background:' + cols[i % 3] + '">' + esc(it.icon || '★') + '</em>' + esc(it.label || '') + '</div>').join('') + '</div>';
};
Up.icons = (el, d, t, sc) => {
  const tt = el.querySelector('.ttl'); if (tt) popIn(tt, t, sc.start + .1, 2);
  const at = cueTimes(sc, d.items.map(i => i.label));
  el.querySelectorAll('.pill').forEach((p, i) => { const k = back((t - at[i]) / .45); p.style.opacity = clamp((t - at[i]) / .2); p.style.transform = `scale(${clamp(k, 0, 1.2)})`; });
};
B.image = (el, d) => { el.innerHTML = '<div class="imgwrap card"><img src="' + esc(d.image || '') + '">' + (d.title || d.label ? '<div class="cap">' + esc(d.title || d.label) + '</div>' : '') + '</div>'; };
Up.image = (el, d, t, sc) => {
  const k = clamp((t - sc.start) / Math.max(sc.end - sc.start, 1));
  el.querySelector('img').style.transform = `scale(${1.06 + .12 * k}) translate(${-2 + 4 * k}%, ${1 - 2 * k}%)`;
  const c = el.querySelector('.cap'); if (c) popIn(c, t, sc.start + .5, 2);
};
const FACE = {happy: 'M -28 18 Q 0 40 28 18', excited: 'M -30 14 Q 0 50 30 14 Z', calm: 'M -22 22 Q 0 30 22 22',
  thinking: 'M -20 26 Q 4 20 24 24', surprised: 'M -10 22 a 10 12 0 1 0 20 0 a 10 12 0 1 0 -20 0'};
B.character = (el, d) => {
  const size = (PORT ? 34 : 30) * U;
  el.innerHTML = '<div class="charrow" style="flex-direction:' + (PORT ? 'column' : 'row') + '">' +
    '<svg class="mascot" width="' + size + '" height="' + size + '" viewBox="-110 -120 220 240" style="overflow:visible">' +
    '<defs><linearGradient id="mg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="' + T.a + '"/><stop offset="1" stop-color="' + T.c + '"/></linearGradient></defs>' +
    '<ellipse class="shadow" cx="0" cy="112" rx="70" ry="10" fill="rgba(0,0,0,.35)"/>' +
    '<g class="body"><path class="arm" d="M 70 10 q 40 -10 46 -46" stroke="' + T.c + '" stroke-width="18" fill="none" stroke-linecap="round"/>' +
    '<path d="M -70 10 q -30 20 -36 46" stroke="' + T.c + '" stroke-width="18" fill="none" stroke-linecap="round"/>' +
    '<rect x="-90" y="-100" width="180" height="200" rx="90" fill="url(#mg)"/>' +
    '<g class="eyes"><ellipse cx="-34" cy="-28" rx="14" ry="18" fill="#fff"/><ellipse cx="34" cy="-28" rx="14" ry="18" fill="#fff"/>' +
    '<circle class="pupil" cx="-32" cy="-24" r="8" fill="#141020"/><circle class="pupil" cx="36" cy="-24" r="8" fill="#141020"/></g>' +
    '<ellipse cx="-58" cy="6" rx="12" ry="7" fill="rgba(255,255,255,.28)"/><ellipse cx="58" cy="6" rx="12" ry="7" fill="rgba(255,255,255,.28)"/>' +
    '<g transform="translate(0,10)"><path class="mouth" d="' + (FACE[d.mood] || FACE.happy) + '" stroke="#141020" stroke-width="7" fill="#141020" stroke-linecap="round"/></g></g></svg>' +
    '<div class="bubble">' + words(d.text || d.say || d.title || '') + '</div></div>';
};
Up.character = (el, d, t, sc) => {
  const k = t - sc.start, body = el.querySelector('.body');
  const hop = back(k / .6);
  body.setAttribute('transform', `translate(0, ${Math.sin(k * 3.2) * 6 + (1 - Math.min(hop, 1)) * 80}) scale(${1 + Math.sin(k * 6.4) * .015}, ${1 - Math.sin(k * 6.4) * .015})`);
  const talking = sc.words.some(w => t >= w.s && t < w.e);
  const open = talking ? .35 + .65 * Math.abs(Math.sin(t * 22)) : 0;
  el.querySelector('.mouth').setAttribute('transform', `scale(1, ${1 + open * 1.2})`);
  const blink = (k % 3.1) > 2.95 ? .1 : 1;
  el.querySelector('.eyes').setAttribute('transform', `translate(0,-28) scale(1, ${blink}) translate(0,28)`);
  el.querySelector('.arm').setAttribute('transform', `rotate(${Math.sin(k * 7) * 18 * clamp(1.6 - k)} 70 10)`);
  const b = el.querySelector('.bubble'); popIn(b, t, sc.start + .45, 3);
  b.querySelectorAll('.w').forEach((w, i) => { const at = sc.words[i] ? sc.words[i].s - .05 : sc.start + .5 + i * .14; w.style.opacity = .2 + .8 * clamp((t - at) / .2); });
};
B.compare = (el, d) => {
  const col = (c, cls) => '<div class="col card ' + cls + '"><h3 class="disp">' + esc((c || {}).title || '') + '</h3>' +
    ((c || {}).items || []).slice(0, 6).map(x => '<p>' + esc(typeof x === 'object' ? (x.label || x.text) : x) + '</p>').join('') + '</div>';
  el.innerHTML = (d.title ? '<div class="ttl disp">' + esc(d.title) + '</div>' : '') + '<div class="cols" style="flex-direction:' + (PORT ? 'column' : 'row') + '">' + col(d.left, 'l') + col(d.right, 'r') + '</div>';
  const r = el.querySelector('.col.r h3'); if (r) r.classList.add('grad');
};
Up.compare = (el, d, t, sc) => {
  const tt = el.querySelector('.ttl'); if (tt) popIn(tt, t, sc.start + .1, 2);
  const mid = sc.start + (sc.end - sc.start) * .42;
  [['.col.l', sc.start + .3, -1], ['.col.r', mid, 1]].forEach(([q, at, dir]) => {
    const c = el.querySelector(q); if (!c) return; const p = ease((t - at) / .6);
    c.style.opacity = p; c.style.transform = `translateX(${(1 - p) * dir * 10 * U}px)`;
  });
};
B.steps = (el, d) => {
  el.innerHTML = (d.title ? '<div class="ttl disp">' + esc(d.title) + '</div>' : '') + '<div class="steps"><div class="track"><i></i></div>' +
    d.items.map((it, i) => '<div class="step"><span class="dot">' + (i + 1) + '</span><span>' + esc(it.label || it.text || '') + '</span></div>').join('') + '</div>';
};
Up.steps = (el, d, t, sc) => {
  const tt = el.querySelector('.ttl'); if (tt) popIn(tt, t, sc.start + .1, 2);
  const at = cueTimes(sc, d.items.map(i => i.label || i.text));
  el.querySelectorAll('.step').forEach((s, i) => popIn(s, t, at[i], 3));
  const n = Math.max(d.items.length - 1, 1); let done = 0;
  at.forEach((a, i) => { if (i > 0) done += clamp((t - at[i - 1]) / Math.max(a - at[i - 1], .2)) / n; });
  el.querySelector('.track i').style.width = clamp(done) * 100 + '%';
};
B.outro = (el, d) => {
  el.innerHTML = '<div class="h1 disp grad">' + words(d.title || C.brand || d.say || '') + '</div>' + (d.subtitle ? '<div class="sub">' + esc(d.subtitle) + '</div>' : '') +
    (d.cta ? '<div class="cta">' + esc(d.cta) + '</div>' : '');
  fit(el.querySelector('.h1'), d.title || C.brand || d.say, PORT ? 14 : 11, 6);
};
Up.outro = (el, d, t, sc) => {
  el.querySelectorAll('.h1 .w').forEach((w, i) => { const p = ease((t - sc.start - .1 - i * .1) / .6); w.style.opacity = p; w.style.filter = `blur(${(1 - p) * 12}px)`; w.style.transform = `scale(${1.25 - .25 * p})`; });
  const s = el.querySelector('.sub'); if (s) popIn(s, t, sc.start + .7, 2);
  const c = el.querySelector('.cta'); if (c) { popIn(c, t, sc.start + 1.1, 3); c.style.boxShadow = `0 0 ${20 + 18 * Math.sin(t * 4)}px ${T.a}`; }
};

// ---------------------------------------------------------------- 2D worlds
// A painted, layered world (sky, sun or moon, clouds, three parallax ridges,
// fog, ground, birds) drawn per frame from the scene's local time, so the
// camera can pan, push or rise through it with real depth.
const SKY = {day: ['#3f8fe8', '#a9d8ff', '#fff4d6'], sunset: ['#191040', '#b8406a', '#ffb066'],
  night: ['#02030c', '#0a1233', '#1f2b5c'], dawn: ['#1f2d58', '#d9809e', '#ffd6a0']};
const LAND = {day: ['#7fa6d6', '#4f8a6e', '#2c5a37', '#1f4127'], sunset: ['#6a3f7a', '#432a5c', '#251838', '#140c20'],
  night: ['#1c2650', '#121a3a', '#0a1026', '#05080f'], dawn: ['#7a72a6', '#544f82', '#33305a', '#1d1b38']};
const nz = (x, s) => Math.sin(x * 1.3 + s) * .5 + Math.sin(x * 2.7 + s * 1.7) * .25 + Math.sin(x * 5.9 + s * 2.3) * .12 + Math.sin(x * 11.3 + s * 3.1) * .06;
const rnd = i => { const x = Math.sin(i * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
function paintWorld(g, w, h, t, o) {
  const tm = SKY[o.time] ? o.time : 'sunset', sky = SKY[tm], land = LAND[tm], cx = o.camX || 0, cy = o.camY || 0;
  g.save(); g.setTransform(1, 0, 0, 1, 0, 0);
  const zoom = o.zoom || 1; g.translate(w / 2, h * .55); g.scale(zoom, zoom); g.translate(-w / 2, -h * .55);
  const hz = h * (h > w ? .6 : .62);
  let gr = g.createLinearGradient(0, 0, 0, hz); gr.addColorStop(0, sky[0]); gr.addColorStop(.62, sky[1]); gr.addColorStop(1, sky[2]);
  g.fillStyle = gr; g.fillRect(-w, -h, w * 3, h * 3);
  if (tm === 'night' || tm === 'dawn' || o.setting === 'space') {
    for (let i = 0; i < 140; i++) { const a = (tm === 'dawn' ? .35 : .9) * (.4 + .6 * Math.abs(Math.sin(t * (1 + rnd(i) * 2) + i)));
      g.fillStyle = `rgba(255,255,255,${a})`; g.fillRect(((rnd(i) * w * 1.6 - cx * .03) % (w * 1.6) + w * 1.6) % (w * 1.6) - w * .3, rnd(i + 9) * hz * .95 - cy * .05, 1 + rnd(i + 3) * 2.2, 1 + rnd(i + 3) * 2.2); }
  }
  // sun or moon
  const sy = {day: .34, sunset: .74, night: .36, dawn: .8}[tm] * hz - cy * .08, sx = w * (h > w ? .66 : .7) - cx * .05, sr = Math.min(w, h) * (tm === 'night' ? .06 : .085);
  gr = g.createRadialGradient(sx, sy, 0, sx, sy, sr * 6); gr.addColorStop(0, tm === 'night' ? 'rgba(220,230,255,.35)' : 'rgba(255,236,190,.65)'); gr.addColorStop(1, 'rgba(255,220,170,0)');
  g.fillStyle = gr; g.fillRect(sx - sr * 6, sy - sr * 6, sr * 12, sr * 12);
  g.fillStyle = tm === 'night' ? '#eef2ff' : (tm === 'day' ? '#fffbe8' : '#ffe2a8'); g.beginPath(); g.arc(sx, sy, sr, 0, 7); g.fill();
  if (tm === 'night') { g.fillStyle = sky[1]; g.beginPath(); g.arc(sx + sr * .45, sy - sr * .2, sr * .9, 0, 7); g.fill(); }
  if (o.setting === 'space') {
    const px = w * .3 - cx * .2, py = h * (h > w ? .72 : .66) - cy * .2, pr = Math.min(w, h) * .3;
    gr = g.createRadialGradient(px - pr * .4, py - pr * .4, pr * .1, px, py, pr); gr.addColorStop(0, T.b); gr.addColorStop(.6, T.c); gr.addColorStop(1, '#05030c');
    g.fillStyle = gr; g.beginPath(); g.arc(px, py, pr, 0, 7); g.fill();
    g.strokeStyle = hexA(T.a, .55); g.lineWidth = pr * .05; g.beginPath(); g.ellipse(px, py, pr * 1.6, pr * .32, -.25, 0, 7); g.stroke();
    g.restore(); return hz;
  }
  // clouds drift on their own and with the camera
  if (tm !== 'night') for (let i = 0; i < 7; i++) {
    const cw = w * (.18 + rnd(i) * .2), x = ((rnd(i + 4) * w * 1.8 + t * (8 + rnd(i) * 14) - cx * .12) % (w * 1.8) + w * 1.8) % (w * 1.8) - w * .4, y = hz * (.12 + rnd(i + 7) * .45) - cy * .1;
    g.fillStyle = tm === 'day' ? 'rgba(255,255,255,.75)' : 'rgba(255,200,190,.28)';
    for (let k = 0; k < 4; k++) { g.beginPath(); g.ellipse(x + k * cw * .22, y - Math.sin(k * 1.7) * cw * .07, cw * .2, cw * .09, 0, 0, 7); g.fill(); }
  }
  const ridge = (base, amp, freq, seed, f, col, jag) => {
    g.beginPath(); g.moveTo(-w, h * 2);
    for (let x = -40; x <= w + 40; x += 6) { const wx = (x + cx * f) / w * freq; let y = base - amp * (.55 + .45 * nz(wx, seed)); if (jag) y -= amp * .22 * Math.abs(Math.sin(wx * 7 + seed)); g.lineTo(x, y - cy * f * .3); }
    g.lineTo(w + 40, h * 2); g.closePath(); g.fillStyle = col; g.fill();
  };
  const set = o.setting || 'mountains';
  if (set === 'city') {
    [[.15, .5, 0], [.4, .72, 1], [.7, .9, 2]].forEach(([f, hmax, li]) => {
      const bw = w * (.07 + li * .025), off = cx * f, first = Math.floor(off / bw) - 1;
      for (let i = first; i < first + Math.ceil(w / bw) + 3; i++) {
        const bh = hz * (.25 + rnd(i * 3 + li) * hmax * .7), x = i * bw - off, y = hz + h * .05 * li - bh - cy * f * .3;
        g.fillStyle = land[li]; g.fillRect(x, y, bw * .92, bh + h);
        if (tm !== 'day') for (let r = 0; r < bh / (bw * .22); r++) for (let c = 0; c < 3; c++) if (rnd(i * 31 + r * 7 + c + li * 99) > .62) {
          g.fillStyle = `rgba(255,214,140,${.35 + .4 * rnd(i + r + c)})`; g.fillRect(x + bw * (.14 + c * .26), y + bw * .2 + r * bw * .22, bw * .12, bw * .1); }
      }
    });
  } else if (set === 'beach') {
    ridge(hz * .98, hz * .16, 2.2, 3, .15, land[0], false);
    gr = g.createLinearGradient(0, hz, 0, h); gr.addColorStop(0, sky[2]); gr.addColorStop(.3, tm === 'day' ? '#2f8fc9' : land[1]); gr.addColorStop(1, land[2]);
    g.fillStyle = gr; g.fillRect(-w, hz - cy * .1, w * 3, h);
    g.strokeStyle = 'rgba(255,255,255,.22)'; g.lineWidth = 2;
    for (let k = 0; k < 9; k++) { const y = hz + (h - hz) * (k / 10) ** 1.6 * .8 - cy * .1; g.beginPath();
      for (let x = 0; x <= w; x += 12) g.lineTo(x, y + Math.sin(x / 60 + t * (1 + k * .2) + k) * (2 + k)); g.stroke(); }
    g.fillStyle = `rgba(255,230,180,${.25 + .1 * Math.sin(t * 3)})`; for (let k = 0; k < 14; k++) g.fillRect(sx - (10 + k * 6) * (1 + Math.sin(t * 4 + k) * .3), hz + k * (h - hz) * .045, (20 + k * 12), 3);
    ridge(h * .9, h * .06, 1.2, 8, 1, tm === 'night' ? '#2a2638' : '#e8c98e', false);
  } else {
    const smooth = set === 'desert';
    ridge(hz * .93, hz * (smooth ? .14 : .42), smooth ? 1.4 : 3.1, 1, .15, land[0], !smooth);
    ridge(hz * 1.0, hz * (smooth ? .12 : .3), smooth ? 1.8 : 2.4, 5, .35, land[1], !smooth);
    gr = g.createLinearGradient(0, hz * .75, 0, hz * 1.1); gr.addColorStop(0, hexA(sky[2], 0)); gr.addColorStop(1, hexA(sky[2], .35));
    g.fillStyle = gr; g.fillRect(-w, hz * .75, w * 3, hz * .4);
    ridge(hz * 1.1, hz * (smooth ? .1 : .18), smooth ? 2.2 : 3.6, 9, .6, land[2], false);
    if (set === 'forest') { const tw = w * .045, off = cx * .6, first = Math.floor(off / tw) - 1;
      for (let i = first; i < first + Math.ceil(w / tw) + 3; i++) { const x = i * tw - off, th = hz * (.12 + rnd(i) * .1), y = hz * 1.08 - cy * .18;
        g.fillStyle = land[2]; g.beginPath(); g.moveTo(x, y - th); g.lineTo(x - tw * .6, y); g.lineTo(x + tw * .6, y); g.closePath(); g.fill(); } }
    ridge(h * (h > w ? .86 : .9), h * .04, 1.3, 13, 1, set === 'desert' ? (tm === 'day' ? '#d9a35f' : land[3]) : land[3], false);
  }
  if (tm !== 'night' && set !== 'space') for (let i = 0; i < 5; i++) {
    const bx = ((rnd(i + 20) * w + t * (40 + rnd(i) * 30) - cx * .2) % (w * 1.4) + w * 1.4) % (w * 1.4) - w * .2, by = hz * (.2 + rnd(i + 30) * .3), fl = Math.sin(t * 9 + i * 2) * U * .9, s = U * (1.4 + rnd(i) * .8);
    g.strokeStyle = 'rgba(20,16,32,.75)'; g.lineWidth = U * .32; g.beginPath(); g.moveTo(bx - s, by - fl); g.quadraticCurveTo(bx - s * .4, by - fl * .3, bx, by); g.quadraticCurveTo(bx + s * .4, by - fl * .3, bx + s, by - fl); g.stroke();
  }
  g.restore();
  return h > w ? h * .86 : h * .9;
}
// A 2D actor drawn on the world canvas: walks, runs, waves, jumps, talks, sits.
function paintActor(g, x, ground, t, k, act, talking, dir, size) {
  const s = size / 200, step = act === 'run' ? 11 : 7, moving = act === 'walk' || act === 'run';
  const ph = moving ? t * step : 0, bob = moving ? Math.abs(Math.sin(ph)) * 8 : Math.sin(t * 2.4) * 3;
  const hop = act === 'jump' ? Math.max(0, Math.sin(((k % 1.4) / 1.4) * Math.PI)) * 120 : 0;
  g.save(); g.translate(x, ground); g.scale(s * dir, s);
  g.fillStyle = 'rgba(0,0,0,.3)'; g.beginPath(); g.ellipse(0, 0, 60 * (1 - hop / 300), 10, 0, 0, 7); g.fill();
  g.translate(0, -hop - bob);
  g.lineCap = 'round'; g.strokeStyle = T.c; g.lineWidth = 16;
  if (act !== 'sit') { const l = Math.sin(ph) * (act === 'run' ? 34 : 24);
    g.beginPath(); g.moveTo(-22, -40); g.lineTo(-22 + l, 0); g.stroke(); g.beginPath(); g.moveTo(22, -40); g.lineTo(22 - l, 0); g.stroke(); }
  else { g.beginPath(); g.moveTo(-22, -30); g.lineTo(10, -20); g.stroke(); g.beginPath(); g.moveTo(22, -30); g.lineTo(44, -18); g.stroke(); }
  const by = act === 'sit' ? -20 : -40;
  const grd = g.createLinearGradient(-80, by - 200, 80, by); grd.addColorStop(0, T.a); grd.addColorStop(1, T.c);
  const sw = Math.sin(ph) * 30, wave = act === 'wave' ? -120 + Math.sin(t * 9) * 25 : 0;
  g.beginPath(); g.moveTo(-70, by - 90); g.quadraticCurveTo(-100, by - 60 - sw * .6, -98, by - 30 - sw); g.stroke();
  g.beginPath(); g.moveTo(70, by - 90); if (wave) g.quadraticCurveTo(120, by - 120, 110 + Math.sin(t * 9) * 18, by - 170 + wave * .1); else g.quadraticCurveTo(100, by - 60 + sw * .6, 98, by - 30 + sw); g.stroke();
  g.fillStyle = grd; g.beginPath(); g.roundRect(-80, by - 190, 160, 180, 80); g.fill();
  const blink = (t % 3.3) > 3.15 ? .12 : 1;
  g.fillStyle = '#fff'; [-30, 30].forEach(ex => { g.beginPath(); g.ellipse(ex, by - 125, 13, 16 * blink, 0, 0, 7); g.fill(); });
  g.fillStyle = '#141020'; [-27, 33].forEach(ex => { g.beginPath(); g.arc(ex + 3, by - 121, 7 * blink, 0, 7); g.fill(); });
  g.fillStyle = 'rgba(255,255,255,.28)'; [-52, 52].forEach(ex => { g.beginPath(); g.ellipse(ex, by - 95, 11, 6, 0, 0, 7); g.fill(); });
  const open = talking ? 5 + 13 * Math.abs(Math.sin(t * 21)) : 2;
  g.fillStyle = '#141020'; g.beginPath(); g.ellipse(0, by - 80, 20, open, 0, 0, Math.PI); g.fill();
  g.restore();
}
const CAM = (cam, k) => ({push: {zoom: 1 + .16 * k}, pull: {zoom: 1.16 - .16 * k}, 'pan-left': {camX: -k * 600}, 'pan-right': {camX: k * 600},
  rise: {camY: -k * 260, zoom: 1.04}, still: {zoom: 1.02}}[cam] || {zoom: 1 + .12 * k});
const sceneCanvas = el => { const cv = mk('canvas', 'world'); cv.width = W; cv.height = H; el.appendChild(cv); return cv.getContext('2d'); };
B.cinematic = (el, d) => {
  el.classList.add('cine');
  if (d.image) { const im = mk('div', 'cimg'); im.innerHTML = '<img src="' + esc(d.image) + '">'; el.appendChild(im); }
  else el._g = sceneCanvas(el);
  el.appendChild(mk('div', 'cshade'));
  const box = mk('div', 'cbox ' + (d.align === 'center' ? 'mid' : 'low'));
  box.innerHTML = (d.text ? '<div class="ckick">' + esc(d.text) + '</div>' : '') +
    '<div class="crow"><i></i><div class="ctitle disp">' + esc(d.title || d.say || '') + '</div><i></i></div>' + (d.subtitle ? '<div class="csub">' + esc(d.subtitle) + '</div>' : '');
  el.appendChild(box);
  fit(box.querySelector('.ctitle'), d.title || d.say, PORT ? 9 : 7.5, 4);
};
Up.cinematic = (el, d, t, sc) => {
  const k = clamp((t - sc.start) / Math.max(sc.end - sc.start, 1)), lt = t - sc.start;
  if (el._g) paintWorld(el._g, W, H, t, Object.assign({setting: d.setting, time: d.time}, CAM(d.camera, k)));
  const img = el.querySelector('.cimg img');
  if (img) { const c = CAM(d.camera, k); img.style.transform = `scale(${(c.zoom || 1.1) + .06}) translate(${-(c.camX || 0) / 60}%, ${-(c.camY || 0) / 60}%)`; }
  const tt = el.querySelector('.ctitle'), p = ease((lt - .5) / 1.4);
  tt.style.opacity = p; tt.style.filter = `blur(${(1 - p) * 14}px)`; tt.style.letterSpacing = (.42 - .24 * ease((lt - .4) / 2.4)) + 'em';
  tt.style.backgroundPosition = (120 - 140 * clamp((lt - 1.2) / 1.6)) + '% 0';
  el.querySelectorAll('.crow i').forEach(r => { r.style.width = (ease((lt - .9) / 1) * 9 * U) + 'px'; });
  const kk = el.querySelector('.ckick'); if (kk) kk.style.opacity = ease((lt - .2) / .8) * .9;
  const s = el.querySelector('.csub'); if (s) { const q = ease((lt - 1.4) / .9); s.style.opacity = q * .9; s.style.transform = `translateY(${(1 - q) * 2 * U}px)`; }
};
B.animation = (el, d) => {
  el.classList.add('anim'); el._g = sceneCanvas(el);
  const top = mk('div', 'atop');
  top.innerHTML = (d.title ? '<div class="ttl disp">' + esc(d.title) + '</div>' : '') + (d.text ? '<div class="bubble">' + words(d.text) + '</div>' : '');
  el.appendChild(top);
};
Up.animation = (el, d, t, sc) => {
  const lt = t - sc.start, dur = Math.max(sc.end - sc.start, 1), k = clamp(lt / dur), act = d.action || 'walk';
  const moving = act === 'walk' || act === 'run', dir = d.camera === 'pan-left' ? -1 : 1;
  const travel = moving ? (act === 'run' ? 900 : 520) * k : 0;
  const cam = Object.assign({}, CAM(d.camera || (moving ? 'pan-right' : 'still'), k));
  if (moving) cam.camX = dir * travel;
  const ground = paintWorld(el._g, W, H, t, Object.assign({setting: d.setting, time: d.time}, cam));
  if (d.actor !== 'none') {
    const talking = sc.words.some(w => t >= w.s && t < w.e);
    const enterK = ease(lt / .9), x = W * (moving ? .5 - dir * .18 * (1 - enterK) : .5) + (moving ? 0 : 0);
    el._g.save(); const z = cam.zoom || 1; el._g.translate(W / 2, H * .55); el._g.scale(z, z); el._g.translate(-W / 2, -H * .55);
    paintActor(el._g, x, ground, t, lt, act, talking, dir, Math.min(W, H) * (PORT ? .3 : .26));
    el._g.restore();
  }
  const tt = el.querySelector('.ttl'); if (tt) popIn(tt, t, sc.start + .2, 2);
  const b = el.querySelector('.bubble'); if (b) { popIn(b, t, sc.start + .5, 3);
    b.querySelectorAll('.w').forEach((w, i) => { const at = sc.words[i] ? sc.words[i].s - .05 : sc.start + .6 + i * .14; w.style.opacity = .2 + .8 * clamp((t - at) / .2); }); }
};

const stage = document.getElementById('stage');
const els = P.scenes.map((sc, i) => { const el = mk('div', 'sc'); el.id = 'sc' + i; try { (B[sc.type] || B.kinetic)(el, sc.data, sc); } catch (e) { (window.__hinaErrors || []).push('scene ' + i + ': ' + e); } stage.appendChild(el); return el; });
if (C.brand) document.body.appendChild(mk('div', 'brand grad', esc(C.brand)));
// ---------------------------------------------------------------- the look
// "cinematic": letterbox, teal-and-orange grade, film grain, a drifting light
// leak and a vignette over every scene.
let drawLook = () => {};
if (C.look === 'cinematic') {
  const lk = mk('div', 'look'); document.body.appendChild(lk);
  const bh = PORT ? H * .06 : Math.max(0, (H - W / 2.39) / 2), bars = [mk('div', 'lb'), mk('div', 'lb')];
  bars.forEach((b, i) => { b.style.height = bh + 'px'; b.style[i ? 'bottom' : 'top'] = 0; lk.appendChild(b); });
  lk.appendChild(mk('div', 'tone')); const leak = mk('div', 'leak'); lk.appendChild(leak); lk.appendChild(mk('div', 'vig'));
  const gc = mk('canvas', 'grain'); gc.width = 240; gc.height = Math.round(240 * H / W); lk.appendChild(gc); const gx = gc.getContext('2d');
  const img = gx.createImageData(gc.width, gc.height);
  stage.style.filter = 'contrast(1.08) saturate(1.12)';
  drawLook = t => {
    const f = Math.floor(t * 24); let s = (f * 9301 + 49297) % 233280;
    for (let i = 0; i < img.data.length; i += 4) { s = (s * 9301 + 49297) % 233280; const v = s / 233280 * 255; img.data[i] = img.data[i + 1] = img.data[i + 2] = v; img.data[i + 3] = 255; }
    gx.putImageData(img, 0, 0);
    const k = ease(t / .9); bars.forEach((b, i) => { b.style.transform = `translateY(${(i ? 1 : -1) * (1 - k) * 100}%)`; });
    leak.style.opacity = .16 + .1 * Math.sin(t * .7);
    leak.style.background = `radial-gradient(circle at ${20 + 60 * (.5 + .5 * Math.sin(t * .23))}% ${30 + 20 * Math.cos(t * .31)}%, rgba(255,150,70,.9), rgba(255,80,60,0) 45%)`;
  };
}


// Transitions overlap 0.35 s: the next scene comes in while the last one leaves.
const TIN = .45, TOUT = .35;
const enter = (el, kind, p) => {
  if (kind === 'zoom') { el.style.transform = `scale(${.8 + .2 * p})`; el.style.filter = ''; el.style.clipPath = ''; }
  else if (kind === 'wipe') { el.style.clipPath = `inset(0 ${100 - p * 100}% 0 0)`; el.style.transform = ''; el.style.filter = ''; }
  else if (kind === 'blur') { el.style.filter = `blur(${(1 - p) * 24}px)`; el.style.transform = `scale(${1.08 - .08 * p})`; el.style.clipPath = ''; }
  else if (kind === 'slide') { el.style.transform = `translateX(${(1 - p) * 14 * U}px)`; el.style.filter = ''; el.style.clipPath = ''; }
  else { el.style.transform = ''; el.style.filter = ''; el.style.clipPath = ''; }
};
const leave = (el, kind, q) => {
  if (q <= 0) return;
  if (kind === 'zoom') el.style.transform = `scale(${1 + .25 * q})`;
  else if (kind === 'slide') el.style.transform = `translateX(${-q * 14 * U}px)`;
  else if (kind === 'blur') el.style.filter = `blur(${q * 24}px)`;
  else if (kind === 'wipe') el.style.clipPath = `inset(0 0 0 ${q * 100}%)`;
};

const g = document.getElementById('bg').getContext('2d');
const N = 110, pts = Array.from({length: N}, (_, i) => ({x: (i * 397.13) % W, y: (i * 233.7) % H, r: 1 + (i % 5) * .7, v: 8 + (i % 7) * 5, h: i % 3}));
const hexA = (hex, a) => { let h = hex.replace('#', ''); if (h.length === 3) h = h.split('').map(c => c + c).join(''); const n = parseInt(h, 16); return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`; };
const tones = [T.a, T.b, T.c];
const drawBg = t => {
  const grd = g.createRadialGradient(W * (.5 + .18 * Math.sin(t * .3)), H * .42, 10, W * .5, H * .5, Math.max(W, H) * .85);
  grd.addColorStop(0, T.bg1); grd.addColorStop(1, T.bg2); g.fillStyle = grd; g.fillRect(0, 0, W, H);
  if (C.bg === 'grid') {
    g.strokeStyle = hexA(T.fg, .07); g.lineWidth = 2; const s = 8 * U, off = (t * 2 * U) % s;
    for (let x = -s; x < W + s; x += s) { g.beginPath(); g.moveTo(x + off, 0); g.lineTo(x + off, H); g.stroke(); }
    for (let y = -s; y < H + s; y += s) { g.beginPath(); g.moveTo(0, y + off); g.lineTo(W, y + off); g.stroke(); }
  } else if (C.bg === 'waves') {
    for (let k = 0; k < 4; k++) { g.beginPath(); g.moveTo(0, H);
      for (let x = 0; x <= W; x += 20) g.lineTo(x, H * (.62 + k * .08) + Math.sin(x / (W / 3) + t * (.6 + k * .2) + k) * 4 * U);
      g.lineTo(W, H); g.closePath(); g.fillStyle = hexA(tones[k % 3], .08 + k * .02); g.fill(); }
  } else if (C.bg === 'bokeh') {
    pts.slice(0, 28).forEach((p, i) => { const r = (4 + (i % 6) * 3) * U, x = (p.x + Math.sin(t * .2 + i) * 6 * U), y = (p.y + Math.cos(t * .17 + i) * 6 * U);
      const gr = g.createRadialGradient(x, y, 0, x, y, r); gr.addColorStop(0, hexA(tones[i % 3], .22)); gr.addColorStop(1, hexA(tones[i % 3], 0)); g.fillStyle = gr; g.fillRect(x - r, y - r, 2 * r, 2 * r); });
  } else if (C.bg === 'particles') {
    for (const p of pts) { const y = ((p.y - t * p.v) % H + H) % H; g.fillStyle = hexA(tones[p.h], .25 + .25 * Math.sin(t * 2 + p.x));
      g.beginPath(); g.arc(p.x + Math.sin(t + p.y) * 2 * U, y, p.r * U / 6, 0, 7); g.fill(); }
  }
};

window.hinaSeek = t => {
  drawBg(t);
  stage.style.transform = `scale(${1.02 + .02 * Math.sin(t * .25)}) translate(${Math.sin(t * .18) * .4}%, ${Math.cos(t * .21) * .3}%)`;
  P.scenes.forEach((sc, i) => {
    const el = els[i], next = P.scenes[i + 1];
    const a = sc.start - (i === 0 ? 0 : TIN * .5), b = next ? next.start + TOUT * .3 : sc.end + 9;
    if (t < a - .01 || t > b + TOUT) { el.style.opacity = 0; el.style.visibility = 'hidden'; return; }
    el.style.visibility = 'visible';
    if (!el._fitted) { el._fitted = 1; try { refit(el); } catch (e) {} }
    const p = i === 0 ? clamp((t + .3) / .3) : ease((t - a) / TIN), q = ease((t - b) / TOUT);
    enter(el, sc.transition, p); leave(el, next ? next.transition : sc.transition, q);
    el.style.opacity = Math.min(p, 1 - q);
    try { (Up[sc.type] || Up.kinetic)(el, sc.data, t, sc); } catch (e) { (window.__hinaErrors || []).push('scene ' + i + ': ' + e); }
  });
  drawLook(t);
};
})();
</script></body></html>
"""
