"""Safe Video Ingest & Ephemeral Cookie Pass-Through Downloader (Phases 65-69)."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .discovery import _trendclip_subprocess_env, _ytdlp_executable

logger = logging.getLogger("hinaa.trendclip.downloader")

_SLUG_CLEAN_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def sanitize_project_slug(raw: str) -> str:
    slug = _SLUG_CLEAN_RE.sub("_", (raw or "").strip().lower()).strip("_")
    return slug[:64] or "clip_project"


def validate_media_url(url: str) -> str:
    clean = (url or "").strip()
    parsed = urlparse(clean)
    if parsed.scheme not in ("https", "http"):
        raise ValueError("Source URL must use http:// or https://.")
    if not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("Invalid media host or embedded credentials in URL.")
    host = (parsed.hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Loopback URLs are blocked for media downloads.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("Private/local IP addresses are blocked for media downloads.")
    except ValueError as err:
        if "blocked" in str(err):
            raise
    return clean


async def download_source_video(
    url: str,
    project_dir: Path,
    *,
    source_basename: str = "source",
    max_height: int = 1080,
    use_chrome_cookies: bool = False,
    download_subtitles: bool = True,
    timeout_seconds: float = 300.0,
) -> dict[str, Any]:
    """Download video into project_dir retaining `<source_basename>_source.mp4`.

    When `use_chrome_cookies` is True, passes `--cookies-from-browser chrome`
    solely in memory to the yt-dlp subprocess and never stores or logs cookie values.
    """
    try:
        clean_url = validate_media_url(url)
    except ValueError as err:
        return {"ok": False, "code": "INVALID_URL", "error": str(err)}

    yt_cmd = _ytdlp_executable()
    if not yt_cmd:
        return {"ok": False, "code": "YT_DLP_UNAVAILABLE", "error": "yt-dlp is not available in Python environment."}

    project_dir.mkdir(parents=True, exist_ok=True)
    safe_base = sanitize_project_slug(source_basename).rstrip("_source")
    out_template = str(project_dir / f"{safe_base}_source.%(ext)s")
    target_mp4 = project_dir / f"{safe_base}_source.mp4"

    h = max(360, min(int(max_height), 2160))
    fmt_selector = f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/b[height<={h}][ext=mp4]/bv*[height<={h}]+ba/b"
    argv = [
        *yt_cmd,
        "--no-playlist",
        "--merge-output-format",
        "mp4",
        "-f",
        fmt_selector,
        "-o",
        out_template,
        "--no-warnings",
    ]
    if download_subtitles:
        argv.extend(["--write-auto-subs", "--write-subs", "--sub-langs", "en.*,en", "--sub-format", "srt/vtt"])
    if use_chrome_cookies:
        argv.extend(["--cookies-from-browser", "chrome"])
    argv.append(clean_url)

    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(project_dir),
            env=_trendclip_subprocess_env(use_chrome_cookies=use_chrome_cookies),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        return {"ok": False, "code": "DOWNLOAD_TIMEOUT", "error": f"Download timed out after {timeout_seconds}s"}
    except Exception as exc:
        return {"ok": False, "code": "DOWNLOAD_FAILED", "error": str(exc)}

    if proc.returncode != 0:
        err_msg = stderr_b.decode("utf-8", errors="replace").strip()[-450:]
        return {
            "ok": False,
            "code": "DOWNLOAD_FAILED",
            "error": err_msg or "yt-dlp download failed.",
        }

    resolved_source: Path | None = target_mp4 if target_mp4.is_file() else None
    if resolved_source is None:
        for cand in sorted(project_dir.glob(f"{safe_base}_source.*")):
            if cand.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"} and cand.is_file():
                resolved_source = cand
                break

    if resolved_source is None or resolved_source.stat().st_size == 0:
        return {"ok": False, "code": "SOURCE_MISSING", "error": "Downloaded source video file not found or empty."}

    subtitle_files = [
        str(p)
        for p in sorted(project_dir.glob(f"{safe_base}_source.*"))
        if p.suffix.lower() in {".srt", ".vtt"}
    ]
    return {
        "ok": True,
        "source_path": str(resolved_source.resolve()),
        "file_size_bytes": resolved_source.stat().st_size,
        "subtitle_files": subtitle_files,
        "chrome_cookies_used": bool(use_chrome_cookies),
        "url": clean_url,
    }
