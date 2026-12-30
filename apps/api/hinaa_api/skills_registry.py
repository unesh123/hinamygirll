"""Built-in + Internet-Imported Universal Craft Skills Registry for HINA.

Combines:
1. Built-in craft skills from `skills/` (copied into production Docker images)
2. User/Internet-imported skills persisted under `<DATA_DIR>/custom_skills/`

Supports importing from ANY format on the internet:
- GitHub repo URLs (`https://github.com/owner/repo`) -> probes `SKILL.md` / `README.md`
- GitHub blob URLs (`.../blob/main/path.md`) -> auto-converts to `raw.githubusercontent.com`
- Direct raw Markdown / text / JSON URLs (SSRF-guarded, 12s timeout, <= 200 KB)
- Raw pasted Markdown / instructions / JSON skill specs

Every imported skill immediately invalidates cache and injects directly into
`motion_code_step`, `build_agent_step`, `game`, and `director_step`!
"""

from __future__ import annotations

from functools import lru_cache
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from .runtime_paths import project_root

MAX_SKILL_BYTES = 200_000
_SLUG_RE = re.compile(r"[^a-z0-9]+")

_TASK_SKILLS: dict[str, tuple[str, ...]] = {
    "motion": (
        "MOTION_RULES.md",
        "pop-art-kinetic-60fps/SKILL.md",
        "curated-studio-resources/SKILL.md",
        "cinema-video-director-craft/SKILL.md",
        "hina-sakuga-director/SKILL.md",
        "remotion-official/SKILL.md",
        "3d-webgl-game-craft/SKILL.md",
        "perfection-level/SKILL.md",
    ),
    "build": (
        "frontier-ui-design-craft/SKILL.md",
        "deslop-ui/SKILL.md",
        "curated-studio-resources/SKILL.md",
        "3d-webgl-game-craft/SKILL.md",
        "perfection-level/SKILL.md",
        "hina-devsecops-auditor/SKILL.md",
    ),
    "game": (
        "3d-webgl-game-craft/SKILL.md",
        "perfection-level/SKILL.md",
        "frontier-ui-design-craft/SKILL.md",
        "deslop-ui/SKILL.md",
    ),
    "director": (
        "perfection-level/SKILL.md",
        "pop-art-kinetic-60fps/SKILL.md",
        "curated-studio-resources/SKILL.md",
        "deslop-ui/SKILL.md",
        "hina-zero-hallucination-rag/SKILL.md",
        "cinema-video-director-craft/SKILL.md",
        "frontier-ui-design-craft/SKILL.md",
    ),
}


def _skills_root() -> Path:
    return project_root() / "skills"


def _custom_skills_root() -> Path:
    data_dir = (os.getenv("DATA_DIR") or os.getenv("HINAA_DATA_DIR") or "").strip()
    base = Path(data_dir) if data_dir else (Path(__file__).resolve().parents[1] / "data")
    p = base / "custom_skills"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _safe_slug(name: str) -> str:
    s = _SLUG_RE.sub("-", (name or "custom-skill").lower()).strip("-")
    return (s or "custom-skill")[:64]


def _is_public_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return False
        host = parsed.hostname.strip().lower()
        if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
            return False
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                return False
        return True
    except Exception:
        return False


def _candidate_raw_urls(url: str) -> list[str]:
    clean = (url or "").strip()
    # GitHub blob URL -> raw.githubusercontent.com
    m_blob = re.match(r"^https?://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$", clean, re.I)
    if m_blob:
        owner, repo, branch, path = m_blob.groups()
        return [f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"]
    # GitHub repo root -> probe SKILL.md & README.md across main/master
    m_repo = re.match(r"^https?://github\.com/([^/]+)/([^/#?]+)/?$", clean, re.I)
    if m_repo:
        owner, repo = m_repo.groups()
        repo = repo[:-4] if repo.endswith(".git") else repo
        return [
            f"https://raw.githubusercontent.com/{owner}/{repo}/main/SKILL.md",
            f"https://raw.githubusercontent.com/{owner}/{repo}/master/SKILL.md",
            f"https://raw.githubusercontent.com/{owner}/{repo}/main/README.md",
            f"https://raw.githubusercontent.com/{owner}/{repo}/master/README.md",
        ]
    return [clean]


async def fetch_skill_from_url(url: str) -> tuple[str, str, str]:
    """Download a skill safely from GitHub or any public URL. Returns (name, content, resolved_url)."""
    candidates = _candidate_raw_urls(url)
    last_err = "Could not download skill URL."
    async with httpx.AsyncClient(timeout=12.0, follow_redirects=False) as client:
        for cand in candidates:
            if not _is_public_http_url(cand):
                last_err = "URL blocked by SSRF safety guard (must be a public http/https URL)."
                continue
            try:
                r = await client.get(cand, headers={"User-Agent": "HINA-SkillImporter/1.0"})
                if r.status_code != 200:
                    last_err = f"HTTP {r.status_code} from {cand}"
                    continue
                raw = r.content[:MAX_SKILL_BYTES]
                text = raw.decode("utf-8", errors="ignore").strip()
                if not text:
                    last_err = "Downloaded skill file was empty."
                    continue
                # If HTML page was returned, strip tags cleanly into readable markdown-ish text
                if "<html" in text[:400].lower() or "<!doctype html" in text[:400].lower():
                    text = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", text, flags=re.I)
                    text = re.sub(r"<[^>]+>", "\n", text)
                    text = re.sub(r"\n{3,}", "\n\n", text).strip()
                # If JSON, pretty-print or extract instruction fields
                if cand.lower().endswith(".json") or text.startswith("{"):
                    try:
                        obj = json.loads(text)
                        if isinstance(obj, dict):
                            body = obj.get("instructions") or obj.get("content") or obj.get("prompt") or json.dumps(obj, indent=2)
                            inferred = str(obj.get("name") or obj.get("title") or "").strip()
                            text = str(body).strip()
                            if inferred:
                                return inferred, text[:MAX_SKILL_BYTES], cand
                    except Exception:
                        pass
                # Infer name from URL
                m_gh = re.match(r"^https?://raw\.githubusercontent\.com/[^/]+/([^/]+)/", cand, re.I)
                inferred_name = m_gh.group(1) if m_gh else (Path(urlparse(cand).path).stem or "imported-skill")
                return inferred_name, text[:MAX_SKILL_BYTES], cand
            except Exception as exc:
                last_err = str(exc)
    raise ValueError(last_err)


@lru_cache(maxsize=1)
def _load_all_skills_cached() -> dict[str, str]:
    out: dict[str, str] = {}
    root = _skills_root()
    if root.is_dir():
        for md in sorted(root.rglob("*.md")):
            try:
                rel = md.relative_to(root).as_posix()
                text = md.read_text(encoding="utf-8", errors="ignore").strip()
                if text:
                    out[rel] = text
            except OSError:
                continue
    return out


def _load_custom_skills() -> dict[str, dict[str, Any]]:
    croot = _custom_skills_root()
    out: dict[str, dict[str, Any]] = {}
    for d in sorted(croot.iterdir()):
        if not d.is_dir():
            continue
        md = d / "SKILL.md"
        if not md.is_file():
            continue
        try:
            text = md.read_text(encoding="utf-8", errors="ignore").strip()
            meta_p = d / "meta.json"
            meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {}
            out[d.name] = {
                "slug": d.name,
                "name": str(meta.get("name") or d.name),
                "sourceUrl": str(meta.get("sourceUrl") or ""),
                "tasks": meta.get("tasks") if isinstance(meta.get("tasks"), list) else ["build", "motion", "game", "director"],
                "importedAt": str(meta.get("importedAt") or ""),
                "active": bool(meta.get("active", True)),
                "content": text,
            }
        except Exception:
            continue
    return out


def clear_skills_cache() -> None:
    _load_all_skills_cached.cache_clear()


def save_custom_skill(
    *,
    name: str,
    content: str,
    source_url: str = "",
    tasks: list[str] | None = None,
) -> dict[str, Any]:
    clean_content = (content or "").strip()[:MAX_SKILL_BYTES]
    if len(clean_content) < 20:
        raise ValueError("Skill content is too short (minimum 20 characters).")
    slug = _safe_slug(name)
    target_dir = _custom_skills_root() / slug
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "SKILL.md").write_text(clean_content, encoding="utf-8")
    valid_tasks = [t for t in (tasks or ["build", "motion", "game", "director"]) if t in {"build", "motion", "game", "director"}]
    if not valid_tasks:
        valid_tasks = ["build", "motion", "game", "director"]
    meta = {
        "name": (name or slug).strip()[:100],
        "sourceUrl": (source_url or "").strip()[:400],
        "tasks": valid_tasks,
        "importedAt": datetime.now(timezone.utc).isoformat(),
        "active": True,
    }
    (target_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    clear_skills_cache()
    first_line = next((ln.strip().lstrip("# ").strip() for ln in clean_content.splitlines() if ln.strip() and not ln.strip().startswith("---")), meta["name"])
    return {
        "id": f"custom:{slug}",
        "slug": slug,
        "name": meta["name"],
        "source": "imported",
        "sourceUrl": meta["sourceUrl"],
        "tasks": valid_tasks,
        "active": True,
        "chars": len(clean_content),
        "summary": first_line[:160],
        "importedAt": meta["importedAt"],
    }


def delete_custom_skill(slug: str) -> bool:
    clean = _safe_slug(slug)
    target_dir = (_custom_skills_root() / clean).resolve()
    try:
        target_dir.relative_to(_custom_skills_root().resolve())
    except ValueError:
        return False
    if not target_dir.is_dir():
        return False
    for f in target_dir.iterdir():
        f.unlink(missing_ok=True)
    target_dir.rmdir()
    clear_skills_cache()
    return True


def list_builtin_skills() -> list[dict[str, Any]]:
    """Return metadata for every built-in AND imported custom skill."""
    items: list[dict[str, Any]] = []
    for rel, text in _load_all_skills_cached().items():
        name = rel.split("/")[0] if "/" in rel else rel.replace(".md", "")
        first_line = next(
            (ln.strip().lstrip("# ").strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("---")),
            name,
        )
        items.append({
            "id": rel,
            "name": name,
            "source": "builtin",
            "sourceUrl": "",
            "active": True,
            "chars": len(text),
            "summary": first_line[:160],
        })
    for slug, info in _load_custom_skills().items():
        text = info["content"]
        first_line = next(
            (ln.strip().lstrip("# ").strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("---")),
            info["name"],
        )
        items.append({
            "id": f"custom:{slug}",
            "slug": slug,
            "name": info["name"],
            "source": "imported",
            "sourceUrl": info["sourceUrl"],
            "tasks": info["tasks"],
            "active": info["active"],
            "chars": len(text),
            "summary": first_line[:160],
            "importedAt": info["importedAt"],
        })
    return items


def get_skill_content(skill_id: str) -> dict[str, Any] | None:
    sid = (skill_id or "").strip()
    if sid.startswith("custom:"):
        slug = sid[7:]
        info = _load_custom_skills().get(slug)
        if not info:
            return None
        return {"id": sid, "name": info["name"], "source": "imported", "sourceUrl": info["sourceUrl"], "content": info["content"]}
    text = _load_all_skills_cached().get(sid)
    if text is None:
        return None
    name = sid.split("/")[0] if "/" in sid else sid.replace(".md", "")
    return {"id": sid, "name": name, "source": "builtin", "sourceUrl": "", "content": text}


def load_craft_skills_for_task(task: str, *, query: str = "", max_chars: int = 8500) -> str:
    """Return a budgeted Markdown prompt block containing BOTH imported custom skills AND built-in skills."""
    key = (task or "director").strip().lower()
    chunks: list[str] = []
    used = 0

    # 1. Inject active user/internet-imported custom skills FIRST (highest priority!)
    for slug, info in _load_custom_skills().items():
        if not info.get("active", True):
            continue
        if key not in (info.get("tasks") or ["build", "motion", "game", "director"]):
            continue
        remaining = max_chars - used
        if remaining <= 200:
            break
        cap = min(remaining, 2500)
        snippet = info["content"][:cap].strip()
        chunks.append(f"### IMPORTED SKILL: {info['name']} ({slug})\n{snippet}")
        used += len(snippet) + 28

    # 2. Fill remaining budget with built-in craft skills
    all_skills = _load_all_skills_cached()
    ordered = list(_TASK_SKILLS.get(key, _TASK_SKILLS["director"]))
    q = (query or "").lower()
    if key == "motion" and not any(tok in q for tok in ("3d", "webgl", "three", "cube", "crystal", "orbit", "voxel", "grid")):
        ordered = [p for p in ordered if p != "3d-webgl-game-craft/SKILL.md"] + ["3d-webgl-game-craft/SKILL.md"]

    for rel in ordered:
        body = all_skills.get(rel)
        if not body:
            continue
        remaining = max_chars - used
        if remaining <= 200:
            break
        snippet = body[:remaining].strip()
        chunks.append(f"### SKILL: {rel}\n{snippet}")
        used += len(snippet) + 20

    if not chunks:
        return ""
    return "\n\nACTIVE CRAFT & IMPORTED SKILLS (apply strictly):\n" + "\n\n".join(chunks)


def builtin_skills_catalog_line() -> str:
    items = list_builtin_skills()
    if not items:
        return ""
    names = ", ".join(x["name"] for x in items)
    return f"\n\nActive craft & imported skills ({len(items)}): {names}."
