"""Observable YouTube Trend Discovery & Explainable Ranking (Phases 59-64)."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import math
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..tools.workspace_coding_tools import _sanitized_command_env

logger = logging.getLogger("hinaa.trendclip.discovery")


@dataclass
class TrendCandidate:
    video_id: str
    title: str
    url: str
    channel: str
    view_count: int | None
    duration_seconds: float | None
    upload_date: str | None
    thumbnail_url: str | None
    observable_score: float
    score_breakdown: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _trendclip_subprocess_env(use_chrome_cookies: bool = False) -> dict[str, str]:
    """Build sanitized env while preserving Windows system paths for FFmpeg/yt-dlp."""
    env = _sanitized_command_env()
    for key in ("SystemRoot", "WINDIR"):
        if os.environ.get(key) and key not in env:
            env[key] = os.environ[key]
    if use_chrome_cookies:
        for key in ("LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME"):
            if os.environ.get(key):
                env[key] = os.environ[key]
    return env


def _ytdlp_executable() -> list[str] | None:
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    which = shutil.which("yt-dlp")
    if which:
        return [which]
    return None


def _ffmpeg_executable() -> str | None:
    return shutil.which("ffmpeg")


def _ffprobe_executable() -> str | None:
    return shutil.which("ffprobe")


def trendclip_doctor() -> dict[str, Any]:
    """Probe local TrendClip toolchain availability honestly without side effects."""
    yt_cmd = _ytdlp_executable()
    yt_ver = None
    yt_ok = False
    if yt_cmd:
        try:
            proc = subprocess.run(
                [*yt_cmd, "--version"],
                env=_trendclip_subprocess_env(),
                capture_output=True,
                text=True,
                timeout=8,
                shell=False,
            )
            yt_ok = proc.returncode == 0
            yt_ver = (proc.stdout or "").strip().splitlines()[0] if yt_ok and proc.stdout else None
        except Exception:
            yt_ok = False

    fw_ok = False
    fw_ver = None
    try:
        import importlib.metadata
        fw_ver = importlib.metadata.version("faster-whisper")
        fw_ok = True
    except Exception:
        fw_ok = False

    ffmpeg_path = _ffmpeg_executable()
    ffprobe_path = _ffprobe_executable()
    chrome_profile_exists = any(
        p.exists()
        for p in (
            Path.home() / "AppData" / "Local" / "Google" / "Chrome" / "User Data",
            Path.home() / ".config" / "google-chrome",
            Path.home() / "Library" / "Application Support" / "Google" / "Chrome",
        )
    )
    return {
        "ok": yt_ok and bool(ffmpeg_path) and bool(ffprobe_path),
        "checks": {
            "python": {"available": True, "version": sys.version.split()[0]},
            "yt_dlp": {"available": yt_ok, "version": yt_ver},
            "ffmpeg": {"available": bool(ffmpeg_path), "path": ffmpeg_path},
            "ffprobe": {"available": bool(ffprobe_path), "path": ffprobe_path},
            "faster_whisper": {"available": fw_ok, "version": fw_ver, "optional": True},
            "chrome_session_profile": {"available": chrome_profile_exists},
        },
    }


def _compute_observable_score(
    *,
    view_count: int | None,
    duration_s: float | None,
    upload_date: str | None,
    rank_index: int,
) -> tuple[float, dict[str, Any]]:
    """Transparent scoring strictly from observable YouTube metadata."""
    views = max(0, int(view_count)) if isinstance(view_count, (int, float)) and view_count >= 0 else 0
    views_log = round(min(45.0, math.log10(views + 1) * 6.5), 2) if views > 0 else 0.0

    age_days: int | None = None
    recency_bonus = 0.0
    if upload_date and len(upload_date) == 8 and upload_date.isdigit():
        try:
            dt = datetime.strptime(upload_date, "%Y%m%d").replace(tzinfo=timezone.utc)
            age_days = max(1, (datetime.now(timezone.utc) - dt).days)
            recency_bonus = round(max(0.0, 25.0 - math.log2(age_days) * 3.0), 2)
        except Exception:
            age_days = None

    views_per_day = round(views / age_days, 1) if views > 0 and age_days else None
    duration_bonus = 0.0
    if isinstance(duration_s, (int, float)) and 45 <= duration_s <= 1800:
        duration_bonus = 12.0
    elif isinstance(duration_s, (int, float)) and duration_s > 0:
        duration_bonus = 5.0

    search_relevance = round(max(2.0, 18.0 - rank_index * 1.5), 2)
    total = round(views_log + recency_bonus + duration_bonus + search_relevance, 2)
    return total, {
        "views_observed": view_count,
        "views_component": views_log,
        "age_days": age_days,
        "views_per_day": views_per_day,
        "recency_component": recency_bonus,
        "duration_fit_component": duration_bonus,
        "search_rank_component": search_relevance,
        "total": total,
    }


def parse_ytdlp_search_entries(entries: list[dict[str, Any]], max_results: int = 10) -> list[TrendCandidate]:
    """Convert raw yt-dlp playlist/search entries into scored TrendCandidate items."""
    candidates: list[TrendCandidate] = []
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        vid = str(entry.get("id") or "").strip()
        title = str(entry.get("title") or "").strip()
        url = str(entry.get("webpage_url") or entry.get("url") or "").strip()
        if not url and vid:
            url = f"https://www.youtube.com/watch?v={vid}"
        if not title or not url:
            continue
        if not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={vid or url}"

        views_raw = entry.get("view_count")
        views = int(views_raw) if isinstance(views_raw, (int, float)) else None
        dur_raw = entry.get("duration")
        dur_s = float(dur_raw) if isinstance(dur_raw, (int, float)) else None
        upload_date = str(entry.get("upload_date") or "").strip() or None
        channel = str(entry.get("uploader") or entry.get("channel") or "Unknown").strip()
        thumb = entry.get("thumbnail")
        if not thumb and isinstance(entry.get("thumbnails"), list) and entry["thumbnails"]:
            last = entry["thumbnails"][-1]
            if isinstance(last, dict):
                thumb = last.get("url")

        score, breakdown = _compute_observable_score(
            view_count=views,
            duration_s=dur_s,
            upload_date=upload_date,
            rank_index=idx,
        )
        candidates.append(
            TrendCandidate(
                video_id=vid or f"yt_{idx + 1}",
                title=title,
                url=url,
                channel=channel,
                view_count=views,
                duration_seconds=dur_s,
                upload_date=upload_date,
                thumbnail_url=str(thumb) if thumb else None,
                observable_score=score,
                score_breakdown=breakdown,
            )
        )

    candidates.sort(key=lambda c: c.observable_score, reverse=True)
    return candidates[:max(1, max_results)]


async def discover_youtube_trends(
    query: str,
    *,
    max_results: int = 8,
    use_chrome_cookies: bool = False,
) -> dict[str, Any]:
    """Query live observable YouTube metadata via yt-dlp without synthetic score padding."""
    clean_query = " ".join((query or "").split()).strip()
    if not clean_query:
        return {"ok": False, "code": "INVALID_QUERY", "error": "Search query cannot be empty.", "stories": []}

    yt_cmd = _ytdlp_executable()
    if not yt_cmd:
        return {"ok": False, "code": "YT_DLP_UNAVAILABLE", "error": "yt-dlp is not installed.", "stories": []}

    limit = max(1, min(int(max_results), 20))
    argv = [
        *yt_cmd,
        "--flat-playlist",
        "--dump-single-json",
        "--no-warnings",
        "--ignore-errors",
    ]
    if use_chrome_cookies:
        # Ephemeral cookie read in subprocess only; never logged or stored
        argv.extend(["--cookies-from-browser", "chrome"])
    argv.append(f"ytsearch{limit}:{clean_query}")

    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            env=_trendclip_subprocess_env(use_chrome_cookies=use_chrome_cookies),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=35.0)
    except asyncio.TimeoutError:
        return {
            "ok": False,
            "code": "DISCOVERY_TIMEOUT",
            "error": f"YouTube metadata discovery timed out for '{clean_query}'.",
            "stories": [],
        }
    except Exception as exc:
        return {"ok": False, "code": "DISCOVERY_FAILED", "error": str(exc), "stories": []}

    raw_out = stdout_b.decode("utf-8", errors="replace").strip()
    if proc.returncode != 0 and not raw_out:
        err_txt = stderr_b.decode("utf-8", errors="replace").strip()[-350:]
        return {
            "ok": False,
            "code": "DISCOVERY_FAILED",
            "error": err_txt or "yt-dlp returned no results.",
            "stories": [],
        }

    try:
        payload = json.loads(raw_out)
        entries = payload.get("entries", []) if isinstance(payload, dict) else []
    except json.JSONDecodeError:
        entries = []

    candidates = parse_ytdlp_search_entries(entries, max_results=limit)
    return {
        "ok": True,
        "query": clean_query,
        "source_mode": "yt_dlp_observable",
        "chrome_cookies_requested": bool(use_chrome_cookies),
        "count": len(candidates),
        "stories": [c.to_dict() for c in candidates],
    }
