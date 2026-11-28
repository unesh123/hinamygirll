"""Google Maps Scraper Execution, Normalization, Deduplication & Export Engine."""
from __future__ import annotations

import asyncio
import csv
import json
import logging
import re
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from ..cognitive.workspace_continuity import get_workspace_continuity_store
from ..tools.workspace_coding_tools import _sanitized_command_env
from ..trendclip.downloader import sanitize_project_slug

logger = logging.getLogger("hinaa.scraper.engine")

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PLACE_FIELDS = [
    "place_id",
    "title",
    "category",
    "address",
    "phone",
    "website",
    "emails",
    "rating",
    "review_count",
    "latitude",
    "longitude",
    "maps_url",
    "source_engine",
]


def _find_scraper_binary(workspace_root: Path | None = None) -> str | None:
    for name in ("google-maps-scraper", "google-maps-scraper.exe"):
        found = shutil.which(name)
        if found:
            return found
    if workspace_root:
        for rel in (
            "google-maps-scraper/google-maps-scraper.exe",
            "google-maps-scraper/google-maps-scraper",
            "bin/google-maps-scraper.exe",
            "bin/google-maps-scraper",
        ):
            cand = workspace_root / rel
            if cand.is_file():
                return str(cand)
    return None


def maps_scraper_doctor(workspace_root: Path | None = None) -> dict[str, Any]:
    """Inspect local availability of gosom/google-maps-scraper CLI, Docker, Go, and Playwright."""
    binary = _find_scraper_binary(workspace_root)
    docker_bin = shutil.which("docker")
    docker_daemon = False
    if docker_bin:
        try:
            proc = subprocess.run(
                [docker_bin, "info", "--format", "{{.ServerVersion}}"],
                env=_sanitized_command_env(),
                capture_output=True,
                text=True,
                timeout=4,
                shell=False,
            )
            docker_daemon = proc.returncode == 0
        except Exception:
            docker_daemon = False

    go_bin = shutil.which("go")
    playwright_ready = False
    try:
        import importlib.util
        playwright_ready = importlib.util.find_spec("playwright") is not None
    except Exception:
        playwright_ready = False

    mode = "gosom_binary" if binary else ("docker" if docker_daemon else ("playwright_structured" if playwright_ready else "unavailable"))
    return {
        "ok": binary is not None or docker_daemon or playwright_ready,
        "recommended_mode": mode,
        "checks": {
            "gosom_binary": {"available": bool(binary), "path": binary},
            "docker_cli": {"available": bool(docker_bin), "path": docker_bin, "daemon_running": docker_daemon},
            "go_toolchain": {"available": bool(go_bin), "path": go_bin},
            "playwright_fallback": {"available": playwright_ready},
        },
    }


def _safe_float(val: Any) -> float | None:
    try:
        if val is None or val == "":
            return None
        return round(float(val), 6)
    except Exception:
        return None


def _safe_int(val: Any) -> int | None:
    try:
        if val is None or val == "":
            return None
        return int(float(str(val).replace(",", "")))
    except Exception:
        return None


def normalize_place_record(raw: dict[str, Any], *, source_engine: str = "gosom") -> dict[str, Any]:
    """Normalize gosom/google-maps-scraper or DOM extraction dicts into canonical schema."""
    emails_raw = raw.get("emails") or raw.get("email") or []
    if isinstance(emails_raw, str):
        emails_list = sorted(set(_EMAIL_RE.findall(emails_raw)))
    elif isinstance(emails_raw, list):
        emails_list = sorted({str(e).strip() for e in emails_raw if str(e).strip()})
    else:
        emails_list = []

    title = str(raw.get("title") or raw.get("name") or "").strip()
    raw_addr = raw.get("address")
    if isinstance(raw_addr, str) and raw_addr.strip():
        address = raw_addr.strip()
    elif isinstance(raw.get("complete_address"), dict):
        ca = raw["complete_address"]
        address = ", ".join(
            str(ca.get(k) or "").strip()
            for k in ("street", "city", "state", "postal_code", "country")
            if ca.get(k)
        )
    else:
        address = str(raw_addr or "").strip() if raw_addr and not isinstance(raw_addr, dict) else ""

    return {
        "place_id": str(raw.get("place_id") or raw.get("cid") or "").strip(),
        "title": title,
        "category": str(raw.get("category") or (raw.get("categories") or [""])[0] if isinstance(raw.get("categories"), list) else raw.get("category") or "").strip(),
        "address": address,
        "phone": str(raw.get("phone") or "").strip(),
        "website": str(raw.get("web_site") or raw.get("website") or "").strip(),
        "emails": emails_list,
        "rating": _safe_float(raw.get("review_rating") if "review_rating" in raw else raw.get("rating")),
        "review_count": _safe_int(raw.get("review_count") if "review_count" in raw else raw.get("reviews_count")),
        "latitude": _safe_float(raw.get("latitude") if "latitude" in raw else raw.get("lat")),
        "longitude": _safe_float(raw.get("longitude") if "longitude" in raw else raw.get("lng") or raw.get("lon")),
        "maps_url": str(raw.get("link") or raw.get("maps_url") or raw.get("url") or "").strip(),
        "source_engine": source_engine,
    }


def deduplicate_places(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse duplicates preferring strong place_id matches or normalized title+address."""
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for rec in records:
        pid = str(rec.get("place_id") or "").strip().lower()
        title = " ".join(str(rec.get("title") or "").lower().split())
        addr = " ".join(str(rec.get("address") or "").lower().split())
        if not title:
            continue
        pid_key = f"pid:{pid}" if pid else f"ta:{title}|{addr}"
        ta_key = f"ta:{title}|{addr}" if addr else ""
        if pid_key in seen or (ta_key and ta_key in seen):
            continue
        seen.add(pid_key)
        if ta_key:
            seen.add(ta_key)
        unique.append(rec)
    return unique


def parse_gosom_jsonl(raw_text: str, *, source_engine: str = "gosom") -> list[dict[str, Any]]:
    """Parse newline-delimited or JSON-array output produced by gosom/google-maps-scraper."""
    text = (raw_text or "").strip()
    if not text:
        return []
    raw_items: list[dict[str, Any]] = []
    if text.startswith("["):
        try:
            loaded = json.loads(text)
            if isinstance(loaded, list):
                raw_items = [x for x in loaded if isinstance(x, dict)]
        except json.JSONDecodeError:
            raw_items = []
    else:
        for line in text.splitlines():
            ln = line.strip()
            if not ln:
                continue
            try:
                item = json.loads(ln)
                if isinstance(item, dict):
                    raw_items.append(item)
            except json.JSONDecodeError:
                continue
    return deduplicate_places([normalize_place_record(r, source_engine=source_engine) for r in raw_items])


def _upsert_leads_sqlite(db_path: Path, project_slug: str, query: str, records: list[dict[str, Any]]) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scraped_places (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_slug TEXT NOT NULL,
                query TEXT NOT NULL,
                dedup_key TEXT NOT NULL,
                place_id TEXT,
                title TEXT NOT NULL,
                category TEXT,
                address TEXT,
                phone TEXT,
                website TEXT,
                emails_json TEXT,
                rating REAL,
                review_count INTEGER,
                latitude REAL,
                longitude REAL,
                maps_url TEXT,
                source_engine TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(project_slug, dedup_key)
            )
            """
        )
        now = datetime.now(timezone.utc).isoformat()
        for r in records:
            pid = (r.get("place_id") or "").strip().lower()
            dedup = f"pid:{pid}" if pid else f"ta:{r['title'].lower()}|{(r.get('address') or '').lower()}"
            conn.execute(
                """
                INSERT INTO scraped_places (
                    project_slug, query, dedup_key, place_id, title, category, address,
                    phone, website, emails_json, rating, review_count, latitude, longitude,
                    maps_url, source_engine, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_slug, dedup_key) DO UPDATE SET
                    phone = COALESCE(NULLIF(excluded.phone, ''), scraped_places.phone),
                    website = COALESCE(NULLIF(excluded.website, ''), scraped_places.website),
                    emails_json = excluded.emails_json,
                    rating = COALESCE(excluded.rating, scraped_places.rating),
                    review_count = COALESCE(excluded.review_count, scraped_places.review_count)
                """,
                (
                    project_slug,
                    query,
                    dedup,
                    r.get("place_id") or "",
                    r["title"],
                    r.get("category") or "",
                    r.get("address") or "",
                    r.get("phone") or "",
                    r.get("website") or "",
                    json.dumps(r.get("emails") or []),
                    r.get("rating"),
                    r.get("review_count"),
                    r.get("latitude"),
                    r.get("longitude"),
                    r.get("maps_url") or "",
                    r.get("source_engine") or "gosom",
                    now,
                ),
            )
        conn.commit()


def export_places_artifacts(
    records: list[dict[str, Any]],
    *,
    output_dir: Path,
    project_name: str,
    query: str,
    workspace_root: Path | None = None,
    session_id: str = "default",
) -> dict[str, Any]:
    """Deduplicate places and write CSV (UTF-8 BOM), JSONL, SUMMARY.md, and SQLite records."""
    deduped = deduplicate_places(records)
    output_dir.mkdir(parents=True, exist_ok=True)
    slug = sanitize_project_slug(project_name or query or "maps_leads")

    jsonl_path = output_dir / "leads.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for rec in deduped:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    csv_path = output_dir / "leads.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=_PLACE_FIELDS)
        writer.writeheader()
        for rec in deduped:
            row = {k: rec.get(k, "") for k in _PLACE_FIELDS}
            if isinstance(row.get("emails"), list):
                row["emails"] = "; ".join(row["emails"])
            writer.writerow(row)

    md_lines = [
        f"# Google Maps Lead Export — {project_name or query}",
        "",
        f"- **Query**: {query}",
        f"- **Deduplicated Records**: {len(deduped)}",
        f"- **CSV Export**: `{csv_path.name}`",
        f"- **JSONL Export**: `{jsonl_path.name}`",
        "",
        "| # | Business | Category | Rating | Reviews | Phone | Website | Address |",
        "|---:|---|---|---:|---:|---|---|---|",
    ]
    for idx, rec in enumerate(deduped[:100], start=1):
        md_lines.append(
            f"| {idx} | {str(rec.get('title') or '').replace('|', '/')} | "
            f"{str(rec.get('category') or '').replace('|', '/')} | "
            f"{rec.get('rating') if rec.get('rating') is not None else '-'} | "
            f"{rec.get('review_count') if rec.get('review_count') is not None else '-'} | "
            f"{rec.get('phone') or '-'} | {rec.get('website') or '-'} | "
            f"{str(rec.get('address') or '').replace('|', '/')[:60]} |"
        )
    summary_path = output_dir / "SUMMARY.md"
    summary_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    db_path = (workspace_root / ".hina" / "maps_leads.db") if workspace_root else (output_dir / "maps_leads.db")
    _upsert_leads_sqlite(db_path, slug, query, deduped)

    if workspace_root:
        store = get_workspace_continuity_store(workspace_root)
        store.record_artifact(
            session_id,
            path=str(csv_path.resolve()),
            kind="leads_csv",
            label=f"{slug} leads ({len(deduped)} rows)",
            topic=query,
        )

    return {
        "ok": True,
        "project": slug,
        "count": len(deduped),
        "csv_path": str(csv_path.resolve()),
        "jsonl_path": str(jsonl_path.resolve()),
        "summary_path": str(summary_path.resolve()),
        "db_path": str(db_path.resolve()),
        "records": deduped,
    }


def _contains_bot_challenge(html_or_url: str) -> bool:
    low = (html_or_url or "").lower()
    return any(
        marker in low
        for marker in (
            "unusual traffic",
            "g-recaptcha",
            "recaptcha",
            "/sorry/",
            "verify you are human",
            "turnstile",
        )
    )


async def _playwright_bounded_scrape(query: str, max_results: int = 20) -> dict[str, Any]:
    """Bounded structured Playwright fallback with zero anti-bot/CAPTCHA bypass."""
    from playwright.async_api import async_playwright

    search_url = f"https://www.google.com/maps/search/{quote_plus(query)}"
    extracted: list[dict[str, Any]] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 1280, "height": 800})
            await page.goto(search_url, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(2000)
            content = await page.content()
            if _contains_bot_challenge(page.url) or _contains_bot_challenge(content):
                return {
                    "ok": False,
                    "code": "BOT_CHALLENGE_DETECTED",
                    "error": "Google presented an automated traffic/CAPTCHA check. Stopping without bypassing.",
                    "records": [],
                }
            items = await page.evaluate(
                """(limit) => {
                    const out = [];
                    const cards = document.querySelectorAll('div[role="article"], a[href*="/maps/place/"]');
                    for (const el of cards) {
                        if (out.length >= limit) break;
                        const linkEl = el.tagName === 'A' ? el : el.querySelector('a[href*="/maps/place/"]');
                        const title = (el.getAttribute('aria-label') || linkEl?.getAttribute('aria-label') || el.querySelector('.fontHeadlineSmall')?.textContent || '').trim();
                        const href = linkEl?.getAttribute('href') || '';
                        const txt = (el.innerText || '').trim();
                        if (!title) continue;
                        out.push({ title, maps_url: href, raw_text: txt });
                    }
                    return out;
                }""",
                max(1, min(int(max_results), 50)),
            )
            for item in items or []:
                lines = [ln.strip() for ln in str(item.get("raw_text") or "").splitlines() if ln.strip()]
                phone = next((ln for ln in lines if re.search(r"(\+?\d[\d\s\-().]{6,})", ln)), "")
                rating = None
                rev_cnt = None
                for ln in lines[:4]:
                    m = re.search(r"(\d\.\d)\s*\(([\d,]+)\)", ln)
                    if m:
                        rating = _safe_float(m.group(1))
                        rev_cnt = _safe_int(m.group(2))
                        break
                extracted.append(
                    normalize_place_record(
                        {
                            "title": item.get("title"),
                            "maps_url": item.get("maps_url"),
                            "phone": phone,
                            "rating": rating,
                            "review_count": rev_cnt,
                            "address": lines[-1] if len(lines) > 1 else "",
                        },
                        source_engine="playwright_structured",
                    )
                )
        finally:
            await browser.close()

    return {"ok": True, "records": deduplicate_places(extracted), "engine": "playwright_structured"}


async def run_maps_scrape(
    *,
    queries: list[str],
    output_dir: Path,
    project_name: str,
    workspace_root: Path | None = None,
    lang: str = "en",
    extract_emails: bool = False,
    concurrency: int = 2,
    max_results: int = 30,
    geo: str | None = None,
    prefer_docker: bool = False,
    session_id: str = "default",
) -> dict[str, Any]:
    """Execute managed Google Maps scraping via gosom binary, Docker, or Playwright fallback."""
    clean_queries = [" ".join(q.split()).strip() for q in queries if str(q).strip()]
    if not clean_queries:
        return {"ok": False, "code": "INVALID_QUERIES", "error": "At least one non-empty query is required."}

    if geo:
        # Validate lat,lon formatting cleanly
        if not re.match(r"^-?\d+(\.\d+)?,\s*-?\d+(\.\d+)?$", geo.strip()):
            return {"ok": False, "code": "INVALID_GEO", "error": "geo must look like 'lat,lon' e.g. '27.7172,85.3240'."}

    output_dir.mkdir(parents=True, exist_ok=True)
    q_file = output_dir / "queries.txt"
    q_file.write_text("\n".join(clean_queries) + "\n", encoding="utf-8")
    raw_results_file = output_dir / "raw_gosom.jsonl"

    binary = _find_scraper_binary(workspace_root)
    doc = maps_scraper_doctor(workspace_root)
    records: list[dict[str, Any]] = []
    used_engine = "none"

    if binary:
        used_engine = "gosom_binary"
        argv = [
            binary,
            "-input",
            str(q_file),
            "-results",
            str(raw_results_file),
            "-json",
            "-lang",
            lang[:10],
            "-c",
            str(max(1, min(concurrency, 4))),
            "-exit-on-inactivity",
            "1m",
        ]
        if extract_emails:
            argv.append("-email")
        if geo:
            argv.extend(["-geo", geo.replace(" ", "")])

        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(output_dir),
            env=_sanitized_command_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=360.0)
        if raw_results_file.is_file():
            records = parse_gosom_jsonl(raw_results_file.read_text(encoding="utf-8", errors="replace"), source_engine="gosom_binary")
        elif proc.returncode != 0:
            return {"ok": False, "code": "SCRAPER_FAILED", "error": stderr_b.decode("utf-8", errors="replace")[-300:]}
    elif prefer_docker and doc["checks"]["docker_cli"]["daemon_running"]:
        used_engine = "gosom_docker"
        docker_bin = doc["checks"]["docker_cli"]["path"]
        argv = [
            docker_bin,
            "run",
            "--rm",
            "-v",
            f"{output_dir.resolve()}:/work",
            "gosom/google-maps-scraper",
            "-input",
            "/work/queries.txt",
            "-results",
            "/work/raw_gosom.jsonl",
            "-json",
            "-lang",
            lang[:10],
            "-c",
            str(max(1, min(concurrency, 4))),
            "-exit-on-inactivity",
            "1m",
        ]
        if extract_emails:
            argv.append("-email")
        proc = await asyncio.create_subprocess_exec(
            *argv,
            env=_sanitized_command_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=420.0)
        if raw_results_file.is_file():
            records = parse_gosom_jsonl(raw_results_file.read_text(encoding="utf-8", errors="replace"), source_engine="gosom_docker")
        elif proc.returncode != 0:
            return {"ok": False, "code": "DOCKER_SCRAPER_FAILED", "error": stderr_b.decode("utf-8", errors="replace")[-300:]}
    else:
        used_engine = "playwright_structured"
        for q in clean_queries[:5]:
            res = await _playwright_bounded_scrape(q, max_results=max_results)
            if not res.get("ok"):
                return res
            records.extend(res.get("records") or [])

    export_res = export_places_artifacts(
        records[:max_results],
        output_dir=output_dir,
        project_name=project_name,
        query=" | ".join(clean_queries),
        workspace_root=workspace_root,
        session_id=session_id,
    )
    export_res["engine"] = used_engine
    return export_res
