"""Persistent SQLite Shot Example Library with keyword/tag retrieval.

High-scoring verified motion-code shots (QA >= 8.5) are saved here and retrieved
as concrete few-shot references for future generations, compounding quality over time.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from ..config import DATA_DIR

_LOCK = threading.Lock()
_SEEDED = False

_SEED_EXAMPLES: list[dict[str, Any]] = [
    {
        "title": "Devanagari Beat-Synced Lyric Reveal (9:16 HFX)",
        "prompt": "vertical Nepali kinetic typography lyric reveal with halation glow, grain, spring rise, and safe lower-third",
        "aspect": "9:16",
        "duration": 8.0,
        "script_lang": "devanagari",
        "anim_type": "cluster-rise",
        "energy": "high",
        "qa_score": 9.1,
        "tags": "devanagari nepali hindi lyric kinetic typography 9:16 vertical hfx spring halation",
        "code": """function render(k, t, s) {
  const { W, H } = k;
  const ctx = k.ctx;
  const fx = window.HFX;
  const bgGrad = ctx.createLinearGradient(0, 0, W * 0.4, H);
  bgGrad.addColorStop(0, '#0D1021');
  bgGrad.addColorStop(0.55, '#1D1433');
  bgGrad.addColorStop(1, '#2D1426');
  ctx.fillStyle = bgGrad;
  ctx.fillRect(0, 0, W, H);
  const pulse = fx ? fx.beatPulse(t, 92, 0.22) : 0;
  ctx.save();
  ctx.globalAlpha = 0.24 + pulse * 0.2;
  const halo = ctx.createRadialGradient(W * 0.5, H * 0.42, 40, W * 0.5, H * 0.42, W * 0.65);
  halo.addColorStop(0, '#FF7A59');
  halo.addColorStop(1, 'rgba(255,122,89,0)');
  ctx.fillStyle = halo;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();
  if (fx) {
    fx.lightCone(ctx, { x: W * 0.5, y: 0, angle: Math.PI / 2, spread: 0.42, length: H * 0.9, color: '#FFD8A8', opacity: 0.16, t });
    fx.drawKineticText(ctx, 'बादलपारि उज्यालो', {
      x: W * 0.5, y: H * 0.42, maxW: W * 0.78,
      font: '700 84px "Noto Sans Devanagari", sans-serif',
      color: '#FFF7ED', stroke: 'rgba(13,16,33,0.72)', strokeW: 6,
      mode: 'cluster-rise', t, start: 0.2, duration: 7.4, align: 'center', role: 'hero',
    });
    fx.halation(ctx, { threshold: 0.72, strength: 0.28, color: '#FF9E7A' });
    fx.grain(ctx, t, { amount: 0.05 });
  }
}""",
    },
    {
        "title": "Editorial Kinetic Title Card (16:9 HFX Whip)",
        "prompt": "editorial launch film kinetic typography with high contrast serif headline, accent sweep, and beat pulse",
        "aspect": "16:9",
        "duration": 10.0,
        "script_lang": "latin",
        "anim_type": "word-rise",
        "energy": "medium",
        "qa_score": 8.9,
        "tags": "english editorial launch title typography 16:9 kinetic hfx contrast minimal",
        "code": """function render(k, t, s) {
  const { W, H } = k;
  const ctx = k.ctx;
  const fx = window.HFX;
  ctx.fillStyle = '#0C0D10';
  ctx.fillRect(0, 0, W, H);
  const p = fx ? fx.spring(t - 0.15, { stiffness: 190, damping: 18 }) : Math.min(1, t);
  ctx.save();
  ctx.fillStyle = '#FF5A36';
  ctx.fillRect(W * 0.09, H * 0.34, Math.max(8, W * 0.14 * Math.min(1, p)), 6);
  ctx.restore();
  if (fx) {
    fx.drawKineticText(ctx, 'Built in motion.', {
      x: W * 0.09, y: H * 0.48, maxW: W * 0.82,
      font: '700 104px "Inter", sans-serif',
      color: '#F5F3EE', mode: 'word-rise',
      t, start: 0.25, duration: 9.2, align: 'left', role: 'hero',
    });
    fx.grain(ctx, t, { amount: 0.035 });
  }
}""",
    },
]


def _db_path() -> Path:
    return DATA_DIR / "shot_examples.db"


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS shot_examples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            prompt TEXT NOT NULL,
            aspect TEXT NOT NULL DEFAULT '9:16',
            duration REAL NOT NULL DEFAULT 10.0,
            script_lang TEXT NOT NULL DEFAULT 'mixed',
            anim_type TEXT NOT NULL DEFAULT 'kinetic',
            energy TEXT NOT NULL DEFAULT 'medium',
            qa_score REAL NOT NULL,
            tags TEXT NOT NULL DEFAULT '',
            code TEXT NOT NULL,
            created_at REAL NOT NULL,
            UNIQUE(title, code)
        )
        """
    )
    conn.commit()
    return conn


def _ensure_seeded(conn: sqlite3.Connection) -> None:
    global _SEEDED
    if _SEEDED:
        return
    count = conn.execute("SELECT COUNT(*) FROM shot_examples").fetchone()[0]
    if count == 0:
        now = time.time()
        for ex in _SEED_EXAMPLES:
            conn.execute(
                """
                INSERT OR IGNORE INTO shot_examples
                    (title, prompt, aspect, duration, script_lang, anim_type, energy, qa_score, tags, code, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ex["title"],
                    ex["prompt"],
                    ex["aspect"],
                    ex["duration"],
                    ex["script_lang"],
                    ex["anim_type"],
                    ex["energy"],
                    ex["qa_score"],
                    ex["tags"],
                    ex["code"],
                    now,
                ),
            )
        conn.commit()
    _SEEDED = True


def _detect_script_lang(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "devanagari"
    return "latin"


def save_shot_example(
    *,
    title: str,
    prompt: str,
    code: str,
    qa_score: float,
    aspect: str = "9:16",
    duration: float = 10.0,
    anim_type: str = "kinetic",
    energy: str = "medium",
    tags: str = "",
) -> dict[str, Any] | None:
    """Persist a verified high-scoring shot (qa_score >= 8.5)."""
    if qa_score < 8.5 or not code.strip() or "render" not in code:
        return None
    if len(code) > 40000:
        return None
    script_lang = _detect_script_lang(f"{title} {prompt} {code[:2000]}")
    auto_tags = f"{script_lang} {aspect} {anim_type} {energy} {tags}".strip().lower()
    with _LOCK:
        try:
            conn = _connect()
            try:
                _ensure_seeded(conn)
                cur = conn.execute(
                    """
                    INSERT OR REPLACE INTO shot_examples
                        (title, prompt, aspect, duration, script_lang, anim_type, energy, qa_score, tags, code, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        (title or "Untitled Shot")[:120],
                        (prompt or "")[:2000],
                        (aspect or "9:16")[:16],
                        float(duration or 10.0),
                        script_lang,
                        (anim_type or "kinetic")[:40],
                        (energy or "medium")[:24],
                        round(float(qa_score), 2),
                        auto_tags[:500],
                        code,
                        time.time(),
                    ),
                )
                conn.commit()
                return {"id": cur.lastrowid, "title": title[:120], "qaScore": round(float(qa_score), 2), "scriptLang": script_lang}
            finally:
                conn.close()
        except Exception:
            return None


def retrieve_shot_examples(
    query: str,
    *,
    aspect: str | None = None,
    k: int = 2,
) -> list[dict[str, Any]]:
    """Rank saved shots by keyword overlap, Devanagari/Latin match, aspect, and QA score."""
    if k <= 0:
        return []
    q = (query or "").lower()
    q_tokens = set(re.findall(r"[a-z0-9\u0900-\u097f]{2,}", q))
    want_devanagari = _detect_script_lang(query or "") == "devanagari" or any(
        w in q for w in ("nepali", "hindi", "devanagari", "lok geet", "lyric", "song")
    )
    with _LOCK:
        try:
            conn = _connect()
            try:
                _ensure_seeded(conn)
                rows = conn.execute(
                    "SELECT id, title, prompt, aspect, duration, script_lang, anim_type, energy, qa_score, tags, code FROM shot_examples ORDER BY qa_score DESC, created_at DESC LIMIT 80"
                ).fetchall()
            finally:
                conn.close()
        except Exception:
            return []

    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        item = dict(r)
        hay = f"{item['title']} {item['prompt']} {item['tags']} {item['anim_type']}".lower()
        tokens = set(re.findall(r"[a-z0-9\u0900-\u097f]{2,}", hay))
        overlap = len(q_tokens & tokens)
        score = float(item["qa_score"]) + overlap * 0.7
        if aspect and item["aspect"] == aspect:
            score += 1.2
        if want_devanagari and item["script_lang"] == "devanagari":
            score += 2.0
        scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:k]]


def format_examples_block(query: str, *, aspect: str | None = None, k: int = 2) -> str:
    hits = retrieve_shot_examples(query, aspect=aspect, k=k)
    if not hits:
        return ""
    blocks = [
        "\n\nPROVEN HIGH-SCORING SHOT EXAMPLES (study craft, pacing, contrast & HFX patterns — write fresh original code for this brief):"
    ]
    for i, ex in enumerate(hits, 1):
        blocks.append(
            f"### Example {i}: {ex['title']} ({ex['aspect']}, {ex['duration']:.0f}s, QA {ex['qa_score']}/10)\n"
            f"```js\n{str(ex['code'])[:3200]}\n```"
        )
    return "\n".join(blocks)


def list_shot_examples(limit: int = 30) -> list[dict[str, Any]]:
    with _LOCK:
        try:
            conn = _connect()
            try:
                _ensure_seeded(conn)
                rows = conn.execute(
                    "SELECT id, title, prompt, aspect, duration, script_lang, anim_type, energy, qa_score, tags, created_at FROM shot_examples ORDER BY qa_score DESC, created_at DESC LIMIT ?",
                    (max(1, min(100, int(limit))),),
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()
        except Exception:
            return []
