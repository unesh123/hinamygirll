"""Web search, page reading, reference recall, brand kit extraction, and image proxy for apps/web-v2.

Ports HINAAUPDTESSD's web/brand tooling into apps/api with SSRF protection and local JSON
reference storage (replacing Supabase hina_references).
"""

from __future__ import annotations

import asyncio
import base64
import html as html_lib
import ipaddress
import json
import math
import os
import re
import socket
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlparse

import httpx
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from ..config import Settings, get_settings

_LOCK = threading.Lock()
_MAX_BYTES = 3_000_000
_MAX_IMAGE_BYTES = 8_000_000
_UA = "Mozilla/5.0 (compatible; HINA-Research/1.0; +https://hina.local)"
_BLOCKED_HOST_RE = re.compile(r"(^|\.)(localhost|local|internal|intranet|lan|home|corp)$", re.I)
_IMAGE_MIME_RE = re.compile(r"^image/(png|jpe?g|webp|gif|avif|svg\+xml|x-icon|vnd\.microsoft\.icon|bmp)$", re.I)
_GENERIC_FONT_RE = re.compile(
    r"^(inherit|initial|unset|revert|sans-serif|serif|monospace|cursive|fantasy|system-ui|"
    r"ui-sans-serif|ui-serif|ui-monospace|ui-rounded|-apple-system|blinkmacsystemfont|"
    r"segoe ui|segoe ui emoji|segoe ui symbol|apple color emoji|noto color emoji|"
    r"helvetica|helvetica neue|arial|roboto|sf mono|sf pro|sf pro display|sf pro text|"
    r"times|times new roman|georgia|courier|courier new|menlo|monaco|consolas|"
    r"verdana|tahoma|var\(.*|emoji|math|fangsong)$",
    re.I,
)


class WebToolError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _refs_path(settings: Settings) -> Path:
    base = Path(os.environ.get("HINAA_WEB_V2_STORAGE_DIR") or Path(__file__).resolve().parents[3] / "data")
    base.mkdir(parents=True, exist_ok=True)
    return base / "hina_references.json"


def _load_refs(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return list(raw) if isinstance(raw, list) else []
    except Exception:
        return []


def _save_refs(path: Path, rows: list[dict[str, Any]]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _is_private_ip(raw_ip: str) -> bool:
    clean = raw_ip.strip("[]").split("%")[0]
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        return True
    if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_reserved or addr.is_unspecified:
        return True
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return _is_private_ip(str(addr.ipv4_mapped))
    # RFC 6598 CGNAT 100.64.0.0/10
    if isinstance(addr, ipaddress.IPv4Address):
        octets = [int(x) for x in str(addr).split(".")]
        if octets[0] == 100 and 64 <= octets[1] <= 127:
            return True
    return False


async def assert_public_url(raw: str, *, resolve_dns: bool = True) -> str:
    try:
        u = urlparse(raw.strip())
    except Exception as exc:
        raise WebToolError("That isn't a valid web address.", 400) from exc
    if u.scheme not in ("http", "https"):
        raise WebToolError("Only http and https pages can be read.", 400)
    if u.username or u.password:
        raise WebToolError("Addresses with embedded logins are not allowed.", 400)
    if u.port is not None and u.port not in (80, 443):
        raise WebToolError("Only standard web ports are allowed.", 400)
    host = (u.hostname or "").lower().rstrip(".")
    if not host or "." not in host or _BLOCKED_HOST_RE.search(host):
        raise WebToolError("Private network addresses are blocked.", 400)
    # Direct IP literal check
    try:
        ipaddress.ip_address(host.strip("[]"))
        if _is_private_ip(host):
            raise WebToolError("Private network addresses are blocked.", 400)
        return u.geturl()
    except ValueError:
        pass
    if resolve_dns:
        try:
            infos = await asyncio.to_thread(socket.getaddrinfo, host, None, proto=socket.IPPROTO_TCP)
        except OSError as exc:
            raise WebToolError("That website could not be found.", 404) from exc
        ips = [item[4][0] for item in infos if item[4]]
        if not ips:
            raise WebToolError("That website could not be found.", 404)
        if any(_is_private_ip(ip) for ip in ips):
            raise WebToolError("Private network addresses are blocked.", 400)
    return u.geturl()


def _playwright_render_spa(url: str) -> dict[str, Any] | None:
    """Render JS-heavy SPA / WebGL game sites when static HTML has almost no text."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1280, "height": 720})
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(1800)
            info = page.evaluate(
                """() => {
                    const txt = (document.body?.innerText || '').trim().slice(0, 12000);
                    const canvases = document.querySelectorAll('canvas').length;
                    const scripts = Array.from(document.querySelectorAll('script[src]')).map(s => s.src).slice(0, 12);
                    const hasWebGL = !!document.querySelector('canvas') && (() => {
                        try { const c = document.querySelector('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch { return false; }
                    })();
                    const html = document.documentElement.outerHTML.toLowerCase();
                    const tech = [];
                    if (canvases > 0) tech.push(`canvas(${canvases})`);
                    if (hasWebGL) tech.push('webgl');
                    for (const [k, label] of [['three', 'Three.js'], ['phaser', 'Phaser'], ['pixi', 'PixiJS'], ['babylon', 'Babylon.js'], ['unity', 'Unity'], ['react', 'React'], ['next', 'Next.js'], ['vite', 'Vite']]) {
                        if (html.includes(k) || scripts.some(s => s.toLowerCase().includes(k))) tech.push(label);
                    }
                    const bg = getComputedStyle(document.body).backgroundColor;
                    return { title: document.title || '', text: txt, tech, scripts, bg };
                }"""
            )
            browser.close()
            return info if isinstance(info, dict) else None
    except Exception:
        return None


async def _safe_fetch(
    raw: str,
    *,
    method: str = "GET",
    data: str | None = None,
    headers: dict[str, str] | None = None,
    accept: str = "text/html,application/xhtml+xml,text/plain,application/json;q=0.9,*/*;q=0.5",
    timeout_s: float = 15.0,
    max_bytes: int = _MAX_BYTES,
) -> tuple[int, dict[str, str], bytes, str]:
    url = await assert_public_url(raw)
    req_headers = {
        "User-Agent": _UA,
        "Accept": accept,
        "Accept-Language": "en;q=0.9,*;q=0.5",
        **(headers or {}),
    }
    async with httpx.AsyncClient(follow_redirects=False, timeout=timeout_s) as client:
        for _hop in range(5):
            async with client.stream(method, url, headers=req_headers, content=data) as res:
                if 300 <= res.status_code < 400:
                    loc = res.headers.get("location")
                    if not loc:
                        raise WebToolError("The page redirected without a destination.", 502)
                    url = await assert_public_url(urljoin(url, loc))
                    method = "GET"
                    data = None
                    continue
                buf = bytearray()
                async for chunk in res.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) >= max_bytes:
                        del buf[max_bytes:]
                        break
                norm_headers = {k.lower(): v for k, v in res.headers.items()}
                return res.status_code, norm_headers, bytes(buf), url
    raise WebToolError("Too many redirects.", 502)


def _decode_bytes(raw: bytes, content_type: str) -> str:
    m = re.search(r"charset=([\w-]+)", content_type, re.I)
    encoding = m.group(1) if m else "utf-8"
    try:
        return raw.decode(encoding, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]*>", " ", s))).strip()


def _abs_url(href: str, base_url: str) -> str:
    try:
        out = urljoin(base_url, html_lib.unescape(href.strip()))
        p = urlparse(out)
        return out if p.scheme in ("http", "https") else ""
    except Exception:
        return ""


def extract_page(html_text: str, base_url: str) -> dict[str, Any]:
    title_m = re.search(r"<title[^>]*>([\s\S]*?)</title>", html_text, re.I)
    h1_m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", html_text, re.I)
    title = _strip_tags(title_m.group(1)) if title_m else (_strip_tags(h1_m.group(1)) if h1_m else "")

    desc_m = re.search(
        r"""<meta[^>]+(?:name|property)=["'](?:description|og:description)["'][^>]*content=["']([^"']*)["']""",
        html_text,
        re.I,
    )
    description = html_lib.unescape(desc_m.group(1)).strip() if desc_m else ""

    links: list[dict[str, str]] = []
    seen: set[str] = set()
    for m in re.finditer(r"""<a\b[^>]*href=["']([^"'#]+)["'][^>]*>([\s\S]*?)</a>""", html_text, re.I):
        u = _abs_url(m.group(1), base_url)
        txt = _strip_tags(m.group(2))[:100]
        if not u or not txt or u in seen:
            continue
        seen.add(u)
        links.append({"text": txt, "url": u})
        if len(links) >= 40:
            break

    images: list[str] = []
    for m in re.finditer(r"""<img\b[^>]*src=["']([^"']+)["']""", html_text, re.I):
        u = _abs_url(m.group(1), base_url)
        if u and u not in images:
            images.append(u)
        if len(images) >= 16:
            break

    main_m = re.search(r"<(main|article)\b[^>]*>([\s\S]*?)</\1>", html_text, re.I)
    body = main_m.group(2) if main_m and len(main_m.group(2)) > 500 else html_text
    body = re.sub(r"<(script|style|noscript|svg|template|iframe|nav|footer|form)\b[\s\S]*?</\1>", " ", body, flags=re.I)
    body = re.sub(r"<!--[\s\S]*?-->", " ", body)
    body = re.sub(r"<(br|hr)\b[^>]*>", "\n", body, flags=re.I)
    body = re.sub(r"</(p|div|section|article|li|tr|h[1-6]|blockquote|pre|table|ul|ol|header|main)>", "\n", body, flags=re.I)
    body = re.sub(r"<h([1-6])\b[^>]*>", lambda mm: "\n" + "#" * int(mm.group(1)) + " ", body, flags=re.I)
    body = re.sub(r"<li\b[^>]*>", "\n- ", body, flags=re.I)
    body = re.sub(r"<[^>]*>", " ", body)
    lines = [re.sub(r"[ \t\f\v\u00a0]+", " ", ln).strip() for ln in html_lib.unescape(body).split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(ln for ln in lines if len(ln) > 1))
    return {"title": title, "description": description, "text": text, "links": links, "images": images}


def _tag_attrs(tag: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in re.finditer(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", tag):
        out[m.group(1).lower()] = html_lib.unescape(m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4) or ""))
    return out


def _tags(html_text: str, name: str) -> list[dict[str, str]]:
    return [_tag_attrs(m.group(0)) for m in re.finditer(rf"<{name}\b[^>]*>", html_text, re.I)]


def _gamma(x: float) -> float:
    return 12.92 * x if x <= 0.0031308 else 1.055 * (max(0.0, x) ** (1.0 / 2.4)) - 0.055


def _to_hex(raw: str) -> str | None:
    s = raw.strip().lower()
    m = re.match(r"^#([0-9a-f]{3,8})$", s)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c + c for c in h)
        if len(h) == 8 and int(h[6:], 16) < 128:
            return None
        return "#" + h[:6] if len(h) >= 6 else None
    m = re.match(
        r"^(rgba?|hsla?|oklch|lch|oklab|lab)\(\s*([-\d.]+%?)(?:deg)?[,\s]+([-\d.]+%?)[,\s]+([-\d.]+%?)(?:deg)?(?:\s*[,/]\s*([\d.]+%?))?\s*\)$",
        s,
    )
    if not m:
        return None

    def _num(val: str, pct_of: float = 1.0) -> float:
        return (float(val[:-1]) / 100.0) * pct_of if val.endswith("%") else float(val)

    try:
        alpha = _num(m.group(5)) if m.group(5) else 1.0
        if alpha < 0.5:
            return None
        fn = m.group(1)
        if fn.startswith("rgb"):
            rgb = [_num(m.group(2), 255) / 255.0, _num(m.group(3), 255) / 255.0, _num(m.group(4), 255) / 255.0]
        elif fn.startswith("hsl"):
            h = float(m.group(2))
            sv = _num(m.group(3) if m.group(3).endswith("%") else m.group(3) + "%")
            lv = _num(m.group(4) if m.group(4).endswith("%") else m.group(4) + "%")
            av = sv * min(lv, 1.0 - lv)
            rgb = [lv - av * max(-1.0, min(((n + h / 30.0) % 12.0) - 3.0, 9.0 - ((n + h / 30.0) % 12.0), 1.0)) for n in (0, 8, 4)]
        elif fn in ("oklch", "oklab"):
            Lv = _num(m.group(2))
            if Lv > 1:
                Lv /= 100.0
            if fn == "oklch":
                c_val = _num(m.group(3), 0.4)
                hue = math.radians(float(m.group(4)))
                a_val, b_val = c_val * math.cos(hue), c_val * math.sin(hue)
            else:
                a_val, b_val = _num(m.group(3), 0.4), _num(m.group(4), 0.4)
            l_ = (Lv + 0.3963377774 * a_val + 0.2158037573 * b_val) ** 3
            m_ = (Lv - 0.1055613458 * a_val - 0.0638541728 * b_val) ** 3
            s_ = (Lv - 0.0894841775 * a_val - 1.291485548 * b_val) ** 3
            rgb = [
                _gamma(4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_),
                _gamma(-1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_),
                _gamma(-0.0041960863 * l_ - 0.7034186147 * m_ + 1.707614701 * s_),
            ]
        else:
            Lv = _num(m.group(2), 100.0)
            if fn == "lch":
                c_val = _num(m.group(3), 150.0)
                hue = math.radians(float(m.group(4)))
                a_val, b_val = c_val * math.cos(hue), c_val * math.sin(hue)
            else:
                a_val, b_val = _num(m.group(3), 125.0), _num(m.group(4), 125.0)
            fy = (Lv + 16.0) / 116.0
            fx = fy + a_val / 500.0
            fz = fy - b_val / 200.0
            inv = lambda t: t**3 if t**3 > 0.008856 else (t - 16.0 / 116.0) / 7.787
            x, y, z = 0.96422 * inv(fx), inv(fy), 0.82521 * inv(fz)
            rgb = [
                _gamma(3.1338561 * x - 1.6168667 * y - 0.4906146 * z),
                _gamma(-0.9787684 * x + 1.9161415 * y + 0.033454 * z),
                _gamma(0.0719453 * x - 0.2289914 * y + 1.4052427 * z),
            ]
        if any(not math.isfinite(v) for v in rgb):
            return None
        return "#" + "".join(f"{int(round(max(0.0, min(1.0, v)) * 255)):02x}" for v in rgb)
    except Exception:
        return None


def _rgb_of(hex_color: str) -> tuple[int, int, int]:
    n = int(hex_color[1:], 16)
    return (n >> 16) & 255, (n >> 8) & 255, n & 255


def _lum(hex_color: str) -> float:
    r, g, b = ((c / 255.0) / 12.92 if c / 255.0 <= 0.03928 else ((c / 255.0 + 0.055) / 1.055) ** 2.4 for c in _rgb_of(hex_color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _sat(hex_color: str) -> float:
    r, g, b = (c / 255.0 for c in _rgb_of(hex_color))
    mx, mn = max(r, g, b), min(r, g, b)
    return 0.0 if mx == 0 else (mx - mn) / mx


def _clean_family(raw: str) -> str:
    f = raw.strip().strip("\"'").strip()
    next_m = re.match(r"^__(.+?)_[0-9a-f]{5,8}$", f, re.I)
    if next_m:
        f = next_m.group(1).replace("_", " ")
    if re.search(r"fallback|icon|awesome|material symbols|glyph", f, re.I):
        return ""
    if not re.match(r"^[A-Za-z][A-Za-z0-9 \-]{1,39}$", f) or _GENERIC_FONT_RE.match(f):
        return ""
    return f


def extract_brand_from_html_css(html_text: str, css_extra: str, final_url: str, screenshot: str | None = None) -> dict[str, Any]:
    metas = _tags(html_text, "meta")

    def meta(*keys: str) -> str:
        for k in keys:
            for a in metas:
                if (a.get("name") or a.get("property") or "").lower() == k and (a.get("content") or "").strip():
                    return a["content"].strip()
        return ""

    links = _tags(html_text, "link")
    inline_css = "\n".join(m.group(1) for m in re.finditer(r"<style\b[^>]*>([\s\S]*?)</style>", html_text, re.I))
    style_attrs = "\n".join(f"x{{{m.group(1)}}}" for m in list(re.finditer(r"""\sstyle=["']([^"']{1,400})["']""", html_text, re.I))[:400])
    css = "\n".join([inline_css, style_attrs, css_extra])

    color_re = re.compile(r"#[0-9a-f]{3,8}\b|(?:rgba?|hsla?|oklch|lch|oklab|lab)\([^)]{5,60}\)", re.I)
    score: dict[str, int] = {}
    bg_score: dict[str, int] = {}
    ink_score: dict[str, int] = {}

    def bump(bucket: dict[str, int], key: str, weight: int) -> None:
        bucket[key] = bucket.get(key, 0) + weight

    theme = _to_hex(meta("theme-color", "msapplication-tilecolor"))
    if theme:
        bump(score, theme, 25)

    for rule in re.finditer(r"([^{}]{1,400})\{([^{}]{1,4000})\}", css):
        sel = rule.group(1).lower()
        root = bool(re.search(r"(^|[\s,])(:root|html|body)\b", sel))
        for decl in rule.group(2).split(";"):
            if ":" not in decl:
                continue
            prop, val = decl.split(":", 1)
            prop = prop.strip().lower()
            for cm in color_re.finditer(val):
                hx = _to_hex(cm.group(0))
                if not hx:
                    continue
                brandy = bool(re.search(r"^--.*(primary|brand|accent|highlight|cta)", prop) or re.search(r"(btn|button|cta|primary|accent)", sel))
                bump(score, hx, 6 if brandy else 1)
                if re.match(r"^background(-color)?$", prop):
                    bump(bg_score, hx, 30 if root else 1)
                if prop == "color":
                    bump(ink_score, hx, 30 if root else 1)
                if re.match(r"^--.*(background|bg|surface)", prop):
                    bump(bg_score, hx, 8 if root else 1)
                if re.match(r"^--.*(foreground|text|ink)", prop):
                    bump(ink_score, hx, 8 if root else 1)

    ranked = lambda m: sorted(m.items(), key=lambda kv: kv[1], reverse=True)
    bg = ranked(bg_score)[0][0] if bg_score else "#0b0b0d"
    inks = [h for h, _ in ranked(ink_score) if _contrast(h, bg) >= 4.5]
    ink = next((h for h in inks if _sat(h) < 0.25), inks[0] if inks else ("#111111" if _lum(bg) > 0.4 else "#f5f5f5"))
    vivid = [(h, w) for h, w in ranked(score) if _sat(h) > 0.28 and 0.03 < _lum(h) < 0.9]
    accent = (theme if theme and _sat(theme) > 0.28 else None) or next((h for h, _ in vivid if _contrast(h, bg) >= 2.0), None) or (vivid[0][0] if vivid else "#3b82f6")
    colors = [{"hex": h, "weight": w} for h, w in ranked(score)[:10]]

    fam_score: dict[str, int] = {}
    display: str | None = None
    google: list[str] = []
    for gm in re.finditer(r"""fonts\.googleapis\.com/css2?\?([^"')\s>]+)""", html_text + "\n" + css):
        for fm in re.finditer(r"family=([^:&;]+)", html_lib.unescape(gm.group(1))):
            fam = _clean_family(unquote(fm.group(1).replace("+", " ")))
            if fam and fam not in google:
                google.append(fam)

    for rule in re.finditer(r"([^{}]{1,400})\{([^{}]{1,4000})\}", css):
        if re.search(r"@font-face", rule.group(1), re.I):
            continue
        fam_m = re.search(r"font-family\s*:\s*([^;]+)", rule.group(2), re.I)
        if not fam_m:
            continue
        first = next((c for c in (_clean_family(x) for x in fam_m.group(1).split(",")) if c), "")
        if not first:
            continue
        heading_sel = bool(re.search(r"\b(h1|h2|hero|heading|title|display)\b", rule.group(1), re.I))
        bump(fam_score, first, 3 if heading_sel else 1)
        if heading_sel and not display:
            display = first

    for vm in re.finditer(r"--[\w-]*font-?(?:family|sans|serif|display|heading|title|body|text|primary|brand)[\w-]*\s*:\s*([^;}]+)", css, re.I):
        first = next((c for c in (_clean_family(x) for x in vm.group(1).split(",")) if c), "")
        if first:
            bump(fam_score, first, 2)
    for g in google:
        bump(fam_score, g, 4)

    all_fonts = [f for f, _ in ranked(fam_score)][:6]
    body_font = all_fonts[0] if all_fonts else None

    logos: list[str] = []

    def add_logo(u: str) -> None:
        if u and not re.search(r"%22|%5c|\\", u, re.I) and u not in logos:
            logos.append(u)

    for sm in re.finditer(r"<svg\b[^>]*>[\s\S]*?</svg>", html_text, re.I):
        idx = sm.start()
        before = html_text[max(0, idx - 400):idx].lower()
        open_tag = sm.group(0)[:300].lower()
        if len(sm.group(0)) > 60000:
            continue
        if not ("logo" in open_tag or "brand" in open_tag or re.search(r"""logo|brand|href=["']/["'][^>]*>\s*$""", before[-200:])):
            continue
        svg = sm.group(0)
        if "xmlns=" not in svg:
            svg = re.sub(r"<svg\b", '<svg xmlns="http://www.w3.org/2000/svg"', svg, count=1, flags=re.I)
        svg = re.sub(r"<script\b[\s\S]*?</script>", "", svg, flags=re.I)
        svg = re.sub(r"""\son\w+\s*=\s*("[^"]*"|'[^']*')""", "", svg, flags=re.I)
        add_logo("data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii"))
        if len(logos) >= 2:
            break

    for im in _tags(html_text, "img"):
        hay = f"{im.get('src', '')} {im.get('alt', '')} {im.get('class', '')} {im.get('id', '')}".lower()
        if ("logo" in hay or "brand" in hay) and im.get("src") and not im["src"].startswith("data:"):
            add_logo(_abs_url(im["src"], final_url))
        if len(logos) >= 4:
            break

    icon_candidates = []
    for l in links:
        if re.search(r"icon", l.get("rel", ""), re.I) and l.get("href"):
            sizes = [int(s) for s in re.split(r"\s+", l.get("sizes", "")) if s.isdigit()]
            icon_candidates.append({
                "href": _abs_url(l["href"], final_url),
                "size": max(sizes or [0]),
                "apple": 1 if re.search(r"apple", l.get("rel", ""), re.I) else 0,
                "svg": 1 if re.search(r"\.svg(\?|$)", l["href"], re.I) else 0,
            })
    icon_candidates.sort(key=lambda x: (x["svg"], x["apple"], x["size"]), reverse=True)
    for ic in icon_candidates[:2]:
        add_logo(ic["href"])
    if not logos:
        add_logo(urljoin(final_url, "/favicon.ico"))

    page = extract_page(html_text, final_url)
    images: list[str] = []
    og = meta("og:image", "og:image:url", "twitter:image", "twitter:image:src")
    if og:
        og_abs = _abs_url(og, final_url)
        if og_abs:
            images.append(og_abs)
    for img_u in page["images"]:
        if len(images) < 6 and img_u not in images and img_u not in logos and not re.search(r"sprite|pixel|tracking|%22|\.gif(\?|$)", img_u, re.I):
            images.append(img_u)

    headlines_raw = [_strip_tags(hm.group(2)) for hm in re.finditer(r"<h([1-3])\b[^>]*>([\s\S]*?)</h\1>", html_text, re.I)]
    headlines: list[str] = []
    for h in headlines_raw:
        h = re.sub(r"^(.{3,}?)\s+\1$", r"\1", h)
        if 3 <= len(h) <= 140 and h not in headlines:
            headlines.append(h)
        if len(headlines) >= 8:
            break

    title_parts = [s.strip() for s in re.split(r"\s[|\-\u2013\u2014:\\/]\s", page["title"]) if s.strip() and not re.match(r"^(home|welcome|homepage)$", s.strip(), re.I)]
    host = (urlparse(final_url).hostname or "").replace("www.", "")
    picked_part = title_parts[1] if len(title_parts) > 1 and len(title_parts[0]) > 30 else (title_parts[0] if title_parts else "")
    name = meta("og:site_name", "application-name") or picked_part or host

    return {
        "url": final_url,
        "name": name[:80],
        "tagline": (meta("og:description", "description", "twitter:description") or (headlines[1] if len(headlines) > 1 else ""))[:300],
        "headlines": headlines,
        "colors": colors,
        "palette": {"bg": bg, "ink": ink, "accent": accent},
        "fonts": {"display": display or body_font, "body": body_font, "all": all_fonts, "google": google[:6]},
        "logos": [u for u in logos if u][:4],
        "images": [u for u in images if u][:6],
        "screenshot": screenshot,
    }


def _passage(text: str, terms: list[str], size: int = 1400) -> str:
    lower = text.lower()
    at = -1
    floor = min(400, len(lower) // 4)
    for t in terms:
        i = lower.find(t, floor)
        if i >= 0 and (at < 0 or i < at):
            at = i
    start = max(0, at - 300)
    return text[start : start + size]


class WebSearchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    query: str = Field(..., min_length=1, max_length=300)


class WebReadIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = Field(..., min_length=1, max_length=2000)
    save: bool = True
    query: str = Field(default="", max_length=300)


class WebRecallIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    query: str = Field(default="", max_length=300)


class WebBrandIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = Field(..., min_length=1, max_length=2000)


class WebAssetIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = Field(..., min_length=1, max_length=4000)


def create_web_tools_router(settings: Settings | None = None) -> APIRouter:
    router = APIRouter(tags=["web-tools"])
    active_settings = settings or get_settings()

    @router.post("/api/v1/web/search")
    @router.post("/v1/web/search")
    async def web_search(body: WebSearchIn) -> dict[str, Any]:
        q = body.query.strip()
        if not q:
            raise HTTPException(status_code=400, detail="Give a search query.")
        _SPAM_DOMAIN_RE = re.compile(
            r"(xnxx|xhamster|pornhub|xvideos|redtube|sexu\.tv|tube2000|desikahani|kamuktasex|mohakkisse|onlyfans|desihole|dodi-repacks|lotterysambad)",
            re.I,
        )

        def _is_clean_hit(u: str, title: str) -> bool:
            return not _SPAM_DOMAIN_RE.search(f"{u} {title}")

        try:
            # 0. Firecrawl Search (cleanest enterprise results when FIRECRAWL_API_KEY is configured)
            fc_key = (os.getenv("FIRECRAWL_API_KEY") or "").strip()
            if fc_key:
                try:
                    async with httpx.AsyncClient(timeout=12.0) as client:
                        fc_res = await client.post(
                            "https://api.firecrawl.dev/v1/search",
                            headers={"Authorization": f"Bearer {fc_key}", "Content-Type": "application/json"},
                            json={"query": q, "limit": 8},
                        )
                        if fc_res.status_code == 200:
                            fc_data = fc_res.json()
                            fc_hits = [
                                {
                                    "title": str(item.get("title") or item.get("url") or "")[:160],
                                    "url": str(item.get("url") or ""),
                                    "snippet": str(item.get("description") or item.get("markdown") or "")[:280],
                                }
                                for item in (fc_data.get("data") or [])
                                if isinstance(item, dict)
                                and str(item.get("url") or "").startswith(("http://", "https://"))
                                and _is_clean_hit(str(item.get("url") or ""), str(item.get("title") or ""))
                            ]
                            if fc_hits:
                                return {"engine": "Firecrawl", "results": fc_hits[:8]}
                except Exception:
                    pass

            # 1. DuckDuckGo HTML
            try:
                status, hdrs, raw, _ = await _safe_fetch(
                    "https://html.duckduckgo.com/html/",
                    method="POST",
                    data="q=" + quote(q) + "&kl=wt-wt",
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                if 200 <= status < 300:
                    doc = _decode_bytes(raw, hdrs.get("content-type", ""))
                    hits: list[dict[str, str]] = []
                    for blk in doc.split('class="result results_links')[1:]:
                        am = re.search(r'class="result__a"[^>]*href="([^"]+)"[^>]*>([\s\S]*?)</a>', blk)
                        if not am:
                            continue
                        href = html_lib.unescape(am.group(1))
                        ud = re.search(r"[?&]uddg=([^&]+)", href)
                        if ud:
                            href = unquote(ud.group(1))
                        if href.startswith("//"):
                            href = "https:" + href
                        if not re.match(r"^https?://", href) or "duckduckgo.com/y.js" in href:
                            continue
                        sm = re.search(r'class="result__snippet"[^>]*>([\s\S]*?)</(a|div)>', blk)
                        hits.append({
                            "title": _strip_tags(am.group(2))[:160],
                            "url": href,
                            "snippet": _strip_tags(sm.group(1) if sm else "")[:320],
                        })
                        if len(hits) >= 8:
                            break
                    if hits:
                        return {"engine": "DuckDuckGo", "results": hits}
            except WebToolError:
                raise
            except Exception:
                pass

            # 2. Bing HTML fallback (SafeSearch strict + NSFW/spam domain + query-relevance filter)
            try:
                _SPAM_HOSTS = (
                    "zhihu.com", "baidu.com", "zhidao.baidu.com", "steamcommunity.com",
                    "chessdelta.com", "ibmbjb.com", "ccm.net", "outlook.com", "megacalc.org",
                    "unitconverters.net",
                )
                _q_words = [
                    w for w in re.findall(r"[a-z0-9]{3,}", q.lower())
                    if w not in {"the", "and", "for", "with", "official", "website", "site", "from", "about", "what", "how"}
                ]
                def _is_relevant_bing(u: str, t: str, sn: str) -> bool:
                    ul = u.lower()
                    if any(h in ul for h in _SPAM_HOSTS):
                        return False
                    blob = f"{t} {sn} {ul}".lower()
                    if "pound" in blob and "force" in blob and "force" not in q.lower():
                        return False
                    if not _q_words:
                        return True
                    matches = sum(1 for w in _q_words[:6] if w in blob)
                    return matches >= (2 if len(_q_words) >= 3 else 1)

                status, hdrs, raw, _ = await _safe_fetch(f"https://www.bing.com/search?adlt=strict&setlang=en&count=12&q={quote(q)}")
                if 200 <= status < 300:
                    doc = _decode_bytes(raw, hdrs.get("content-type", ""))
                    hits = []
                    for blk in doc.split('<li class="b_algo"')[1:]:
                        am = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>([\s\S]*?)</a>', blk)
                        if not am:
                            continue
                        href = html_lib.unescape(am.group(1))
                        enc = re.search(r"[?&]u=a1([^&]+)", href)
                        if enc:
                            try:
                                pad = "=" * (-len(enc.group(1)) % 4)
                                href = base64.urlsafe_b64decode(enc.group(1) + pad).decode("utf-8", errors="ignore")
                            except Exception:
                                continue
                        if not re.match(r"^https?://", href):
                            continue
                        title = _strip_tags(am.group(2))[:160]
                        if not _is_clean_hit(href, title):
                            continue
                        sm = re.search(r"<p[^>]*>([\s\S]*?)</p>", blk)
                        snip = _strip_tags(sm.group(1) if sm else "")[:320]
                        if not _is_relevant_bing(href, title, snip):
                            continue
                        hits.append({
                            "title": title,
                            "url": href,
                            "snippet": snip,
                        })
                        if len(hits) >= 8:
                            break
                    if hits:
                        return {"engine": "Bing", "results": hits}
            except WebToolError:
                raise
            except Exception:
                pass

            # 3. Wikipedia API fallback
            status, hdrs, raw, _ = await _safe_fetch(
                f"https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=6&srsearch={quote(q)}",
                accept="application/json",
            )
            if 200 <= status < 300:
                payload = json.loads(_decode_bytes(raw, hdrs.get("content-type", "")))
                rows = payload.get("query", {}).get("search", []) if isinstance(payload, dict) else []
                wiki_hits = [
                    {
                        "title": str(r["title"]),
                        "url": "https://en.wikipedia.org/wiki/" + quote(str(r["title"]).replace(" ", "_")),
                        "snippet": _strip_tags(str(r.get("snippet") or "")),
                    }
                    for r in rows
                    if isinstance(r, dict) and isinstance(r.get("title"), str)
                ]
                return {"engine": "Wikipedia", "results": wiki_hits}
            return {"engine": "Wikipedia", "results": []}
        except WebToolError as exc:
            raise HTTPException(status_code=exc.status, detail={"error": "web_error", "message": exc.message}) from exc

    @router.post("/api/v1/web/read")
    @router.post("/v1/web/read")
    async def web_read(body: WebReadIn) -> dict[str, Any]:
        try:
            status, hdrs, raw, final_url = await _safe_fetch(body.url)
            if status >= 400:
                raise WebToolError(f"The site answered with an error ({status}).", 502)
            ctype = hdrs.get("content-type", "").lower()
            if ctype and not re.search(r"(text/|html|xml|json)", ctype):
                raise WebToolError(f"That address is a file ({ctype.split(';')[0]}), not a readable page.", 415)
            text_body = _decode_bytes(raw, ctype)
            if re.search(r"html|xml", ctype) or re.match(r"^\s*<", text_body):
                extracted = extract_page(text_body, final_url)
                body_text = extracted["text"][:60000]
                spa_tech: list[str] = []
                spa_rendered = False
                if len(body_text.strip()) < 250 and "html" in (ctype or "html"):
                    spa = await asyncio.to_thread(_playwright_render_spa, final_url)
                    if spa:
                        spa_rendered = True
                        spa_tech = list(spa.get("tech") or [])
                        rendered_txt = str(spa.get("text") or "").strip()
                        tech_note = f"\n[Detected tech/graphics stack: {', '.join(spa_tech) or 'unknown'} | bg={spa.get('bg')}]"
                        scripts_note = (
                            f"\n[Scripts: {', '.join(str(s) for s in (spa.get('scripts') or [])[:6])}]"
                            if spa.get("scripts")
                            else ""
                        )
                        body_text = (rendered_txt + tech_note + scripts_note)[:60000]
                        if not extracted["title"] and spa.get("title"):
                            extracted["title"] = str(spa["title"])
                page = {
                    "url": final_url,
                    "title": extracted["title"],
                    "description": extracted["description"],
                    "text": body_text,
                    "links": extracted["links"],
                    "images": extracted["images"],
                    "contentType": ctype,
                    "renderedWithPlaywright": spa_rendered,
                    "detectedTech": spa_tech,
                }
            else:
                parsed_u = urlparse(final_url)
                page = {
                    "url": final_url,
                    "title": (parsed_u.hostname or "") + parsed_u.path,
                    "description": "",
                    "text": text_body[:60000],
                    "links": [],
                    "images": [],
                    "contentType": ctype,
                }
            saved_id: str | None = None
            if body.save and str(page["text"]).strip():
                excerpt = re.sub(r"\s+", " ", str(page["description"] or page["text"]))[:600]
                now_iso = datetime.now(timezone.utc).isoformat()
                path = _refs_path(active_settings)
                with _LOCK:
                    rows = _load_refs(path)
                    existing = next((r for r in rows if r.get("url") == page["url"]), None)
                    if existing:
                        saved_id = str(existing["id"])
                        existing.update({
                            "title": str(page["title"])[:300],
                            "excerpt": excerpt,
                            "content": str(page["text"])[:60000],
                            "query": body.query[:300],
                            "created_at": now_iso,
                        })
                    else:
                        saved_id = f"ref_{uuid.uuid4().hex[:12]}"
                        rows.insert(0, {
                            "id": saved_id,
                            "url": str(page["url"])[:2000],
                            "title": str(page["title"])[:300],
                            "excerpt": excerpt,
                            "content": str(page["text"])[:60000],
                            "query": body.query[:300],
                            "created_at": now_iso,
                        })
                    _save_refs(path, rows[:200])
            return {**page, "savedId": saved_id}
        except WebToolError as exc:
            raise HTTPException(status_code=exc.status, detail={"error": "web_error", "message": exc.message}) from exc

    @router.post("/api/v1/web/recall")
    @router.post("/v1/web/recall")
    def web_recall(body: WebRecallIn) -> dict[str, Any]:
        terms = [t.lower() for t in re.findall(r"[A-Za-z0-9]{3,}", body.query)]
        path = _refs_path(active_settings)
        with _LOCK:
            rows = _load_refs(path)
        if terms:
            scored: list[tuple[int, dict[str, Any]]] = []
            for r in rows:
                hay = f"{r.get('title', '')} {r.get('url', '')} {r.get('content', '')}".lower()
                hits = sum(1 for t in terms if t in hay)
                if hits:
                    scored.append((hits, r))
            scored.sort(key=lambda pair: (pair[0], str(pair[1].get("created_at", ""))), reverse=True)
            matched = [r for _, r in scored[:5]]
        else:
            matched = rows[:5]
        return {
            "results": [
                {
                    "id": str(r.get("id", "")),
                    "url": str(r.get("url", "")),
                    "title": str(r.get("title", "")),
                    "passage": _passage(str(r.get("content", "")), terms),
                }
                for r in matched
            ]
        }

    @router.get("/api/v1/web/references")
    @router.get("/v1/web/references")
    def list_web_references(q: str = Query(default="", max_length=200)) -> dict[str, Any]:
        terms = [t.lower() for t in re.findall(r"[A-Za-z0-9]{2,}", q)]
        path = _refs_path(active_settings)
        with _LOCK:
            rows = _load_refs(path)
        filtered = []
        for r in rows:
            if terms:
                hay = f"{r.get('title', '')} {r.get('url', '')} {r.get('excerpt', '')} {r.get('content', '')}".lower()
                if not all(t in hay for t in terms):
                    continue
            filtered.append({
                "id": str(r.get("id", "")),
                "url": str(r.get("url", "")),
                "title": str(r.get("title", "")),
                "excerpt": str(r.get("excerpt", "")),
                "created_at": str(r.get("created_at", "")),
            })
            if len(filtered) >= 60:
                break
        return {"items": filtered}

    @router.delete("/api/v1/web/references/{ref_id}")
    @router.delete("/v1/web/references/{ref_id}")
    def delete_web_reference(ref_id: str) -> dict[str, Any]:
        path = _refs_path(active_settings)
        with _LOCK:
            rows = _load_refs(path)
            next_rows = [r for r in rows if str(r.get("id")) != ref_id]
            if len(next_rows) == len(rows):
                raise HTTPException(status_code=404, detail="Reference not found.")
            _save_refs(path, next_rows)
        return {"deleted": ref_id}

    @router.post("/api/v1/web/brand")
    @router.post("/v1/web/brand")
    async def web_brand(body: WebBrandIn) -> dict[str, Any]:
        try:
            status, hdrs, raw, final_url = await _safe_fetch(body.url)
            if status >= 400:
                raise WebToolError(f"The site answered with an error ({status}).", 502)
            html_text = _decode_bytes(raw, hdrs.get("content-type", ""))
            links = _tags(html_text, "link")
            sheets = [
                _abs_url(l["href"], final_url)
                for l in links
                if re.search(r"\bstylesheet\b", l.get("rel", ""), re.I) and l.get("href")
            ]
            sheets = [s for s in sheets if s][:5]

            async def _fetch_css(css_url: str) -> str:
                try:
                    st, hd, b, _ = await _safe_fetch(css_url, accept="text/css,*/*;q=0.1")
                    return _decode_bytes(b, hd.get("content-type", ""))[:1_500_000] if st < 400 else ""
                except Exception:
                    return ""

            async def _screenshot_of(page_url: str) -> str | None:
                try:
                    api_u = (
                        "https://api.microlink.io/?screenshot=true&meta=false"
                        "&viewport.width=1440&viewport.height=900&viewport.deviceScaleFactor=1&url="
                        + quote(page_url, safe="")
                    )
                    st, hd, b, _ = await _safe_fetch(api_u, accept="application/json", timeout_s=30.0)
                    if st >= 400:
                        return None
                    payload = json.loads(_decode_bytes(b, hd.get("content-type", "")))
                    u = payload.get("data", {}).get("screenshot", {}).get("url")
                    return u if isinstance(u, str) and u.startswith("https://") else None
                except Exception:
                    return None

            css_parts, shot = await asyncio.gather(
                asyncio.gather(*(_fetch_css(s) for s in sheets)),
                _screenshot_of(final_url),
            )
            return extract_brand_from_html_css(html_text, "\n".join(css_parts), final_url, screenshot=shot)
        except WebToolError as exc:
            raise HTTPException(status_code=exc.status, detail={"error": "web_error", "message": exc.message}) from exc

    @router.post("/api/v1/web/asset")
    @router.post("/v1/web/asset")
    @router.post("/api/v1/web/fetch-image")
    @router.post("/v1/web/fetch-image")
    async def web_asset(body: WebAssetIn) -> Response:
        try:
            status, hdrs, raw, _ = await _safe_fetch(
                body.url,
                accept="image/avif,image/webp,image/png,image/svg+xml,image/*;q=0.8",
                max_bytes=_MAX_IMAGE_BYTES,
            )
            if status >= 400:
                raise WebToolError(f"The image answered with an error ({status}).", 502)
            ctype = hdrs.get("content-type", "").split(";")[0].strip().lower()
            if not ctype and re.search(r"\.ico(\?|$)", body.url, re.I):
                ctype = "image/x-icon"
            if not _IMAGE_MIME_RE.match(ctype):
                raise WebToolError("That address is not an image.", 415)
            if not raw:
                raise WebToolError("The image was empty.", 502)
            return Response(
                content=raw,
                media_type=ctype,
                headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
            )
        except WebToolError as exc:
            raise HTTPException(status_code=exc.status, detail={"error": "web_error", "message": exc.message}) from exc

    return router
