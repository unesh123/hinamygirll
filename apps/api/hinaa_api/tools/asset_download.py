"""Safe streaming asset downloader with SSRF protection, size limits, and MIME sniffing (P24)."""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import ipaddress
import json
import os
import re
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urljoin, urlparse

import httpx
from pydantic import BaseModel, Field

from ..runtime_paths import project_root
from .registry import RiskTier, ToolDefinition, ToolEffect, registry

_CHUNK_SIZE = 65_536  # 64 KiB
_DEFAULT_MAX_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB
_MAX_REDIRECTS = 5

_BLOCKED_HOSTS = frozenset({
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "100.100.100.200",
    "0.0.0.0",
    "::",
    "::1",
})

_PLATFORM_HOST_SUFFIXES = (
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "tiktok.com",
    "twitch.tv",
    "x.com",
    "twitter.com",
    "instagram.com",
    "soundcloud.com",
    "dailymotion.com",
)

_EXT_TO_EXPECTED_MIME_PREFIXES: dict[str, tuple[str, ...]] = {
    ".mp4": ("video/mp4",),
    ".m4v": ("video/mp4",),
    ".mov": ("video/quicktime", "video/mp4"),
    ".webm": ("video/webm", "video/x-matroska"),
    ".mkv": ("video/x-matroska", "video/webm"),
    ".mp3": ("audio/mpeg",),
    ".wav": ("audio/wav", "audio/x-wav"),
    ".ogg": ("audio/ogg", "application/ogg"),
    ".flac": ("audio/flac",),
    ".m4a": ("audio/mp4", "video/mp4"),
    ".png": ("image/png",),
    ".jpg": ("image/jpeg",),
    ".jpeg": ("image/jpeg",),
    ".gif": ("image/gif",),
    ".webp": ("image/webp",),
    ".pdf": ("application/pdf",),
    ".zip": ("application/zip",),
}


class AssetDownloadParams(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048, description="Public HTTP(S) asset or media URL to download.")
    filename: str | None = Field(None, max_length=180, description="Optional filename override (sanitized basename only).")
    max_bytes: int = Field(
        _DEFAULT_MAX_BYTES,
        ge=1,
        le=_DEFAULT_MAX_BYTES,
        description="Maximum allowed file size in bytes (default 2 GiB).",
    )
    allow_ytdlp: bool = Field(
        True,
        description="Allow optional yt-dlp fallback for platform/HTML media pages when installed.",
    )


def _downloads_dir(dest_dir: Path | None = None) -> Path:
    base = dest_dir if dest_dir is not None else (project_root() / "apps" / "data" / "downloads")
    base.mkdir(parents=True, exist_ok=True)
    return base.resolve()


def _sanitize_filename(name: str | None, url: str) -> str:
    candidate = (name or "").strip()
    if not candidate:
        parsed = urlparse(url)
        tail = unquote(parsed.path.rstrip("/").split("/")[-1])
        candidate = tail or "asset.bin"
    candidate = Path(candidate).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", candidate).strip("._")
    if not cleaned:
        return "asset.bin"
    return cleaned[:120]


def _is_blocked_ip(ip_text: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_text)
    except ValueError:
        return False
    mapped = getattr(ip_obj, "ipv4_mapped", None)
    if mapped is not None and _is_blocked_ip(str(mapped)):
        return True
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
    )


def _check_public_url(url: str, *, skip_dns_when_mocked: bool = False) -> str | None:
    """Validate URL scheme, egress allowlist, and block private/loopback/metadata targets."""
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return "invalid URL syntax"
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        return "only absolute http(s) URLs are allowed"
    host = parsed.hostname.lower().strip(".")
    allowlist_raw = os.environ.get("HINAA_LOOP_EGRESS_ALLOWLIST", "").strip()
    if allowlist_raw:
        allowed = [item.strip().lower() for item in allowlist_raw.split(",") if item.strip()]
        if allowed and not any(host == dom or host.endswith("." + dom) for dom in allowed):
            return f"egress blocked: host {host!r} not in HINAA_LOOP_EGRESS_ALLOWLIST"
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        return f"ssrf blocked: host {host!r} is restricted"
    if _is_blocked_ip(host):
        return f"ssrf blocked: address {host!r} is private or link-local"
    if skip_dns_when_mocked:
        return None
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return None
    for info in infos:
        resolved_ip = info[4][0]
        if _is_blocked_ip(resolved_ip):
            return f"ssrf blocked: {host!r} resolves to private/link-local address {resolved_ip}"
    return None


def _is_platform_media_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower().strip(".")
    return any(host == suffix or host.endswith("." + suffix) for suffix in _PLATFORM_HOST_SUFFIXES)


def detect_mime_from_magic(header: bytes, declared_content_type: str = "") -> str:
    """Detect payload MIME type using magic byte signatures before trusting headers."""
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        return "audio/wav"
    if header.startswith(b"OggS"):
        return "audio/ogg"
    if header.startswith(b"fLaC"):
        return "audio/flac"
    if header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        return "audio/mpeg"
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12]
        if brand.startswith(b"qt"):
            return "video/quicktime"
        if brand.startswith((b"M4A", b"M4B")):
            return "audio/mp4"
        return "video/mp4"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"
    if header.startswith(b"%PDF-"):
        return "application/pdf"
    if header.startswith(b"PK\x03\x04"):
        return "application/zip"
    stripped = header.lstrip().lower()
    if stripped.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        return "text/html"
    ct = (declared_content_type or "").split(";", 1)[0].strip().lower()
    if ct:
        return ct
    return "application/octet-stream"


def _extension_warning(filename: str, detected_mime: str) -> str | None:
    ext = Path(filename).suffix.lower()
    expected = _EXT_TO_EXPECTED_MIME_PREFIXES.get(ext)
    if not expected:
        return None
    if detected_mime in expected:
        return None
    return f"extension_mime_mismatch: filename {ext!r} claims {expected[0]}, magic bytes indicate {detected_mime}"


def _append_manifest(target_dir: Path, entry: dict[str, Any]) -> Path:
    manifest_path = target_dir / "manifest.jsonl"
    with manifest_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return manifest_path


def _try_ytdlp_download_sync(
    url: str,
    target_dir: Path,
    max_bytes: int,
    ytdlp_module: Any,
) -> dict[str, Any]:
    out_template = str(target_dir / "%(id)s.%(ext)s")
    opts = {
        "outtmpl": out_template,
        "max_filesize": max_bytes,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "restrictfilenames": True,
    }
    try:
        with ytdlp_module.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if not info:
                return {
                    "status": "error",
                    "code": "unsupported_html_page",
                    "url": url,
                    "error": "No downloadable media stream found on HTML page",
                }
            raw_path = Path(ydl.prepare_filename(info))
    except Exception as exc:
        return {
            "status": "error",
            "code": "unsupported_html_page",
            "url": url,
            "error": f"yt-dlp could not extract media from URL: {exc}",
        }
    if not raw_path.exists():
        return {"status": "error", "code": "download_failed", "error": "yt-dlp finished without writing an output file"}
    payload_bytes = raw_path.read_bytes()
    if len(payload_bytes) > max_bytes:
        raw_path.unlink(missing_ok=True)
        return {"status": "error", "code": "file_too_large", "error": f"Downloaded file exceeds max_bytes={max_bytes}"}
    digest = hashlib.sha256(payload_bytes).hexdigest()
    final_name = f"{digest[:12]}-{_sanitize_filename(raw_path.name, url)}"
    final_path = (target_dir / final_name).resolve()
    raw_path.replace(final_path)
    detected = detect_mime_from_magic(payload_bytes[:4096])
    warning = _extension_warning(final_name, detected)
    return {
        "status": "success",
        "path": str(final_path),
        "filename": final_name,
        "sha256": digest,
        "size_bytes": len(payload_bytes),
        "detected_mime": detected,
        "content_type": detected,
        "warning": warning,
        "extractor": "yt-dlp",
    }


async def asset_download(
    url: str,
    *,
    filename: str | None = None,
    max_bytes: int = _DEFAULT_MAX_BYTES,
    allow_ytdlp: bool = True,
    dest_dir: Path | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    ytdlp_loader: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Download a public URL safely using 64 KiB streaming, SSRF hop checks, and magic-byte sniffing."""
    clean_url = (url or "").strip()
    skip_dns = transport is not None
    ssrf_err = _check_public_url(clean_url, skip_dns_when_mocked=skip_dns)
    if ssrf_err:
        return {"status": "error", "code": "ssrf_blocked", "url": clean_url, "error": ssrf_err}

    target_dir = _downloads_dir(dest_dir)
    bounded_max = max(1, min(int(max_bytes), _DEFAULT_MAX_BYTES))

    def _load_ytdlp() -> Any | None:
        if ytdlp_loader is not None:
            return ytdlp_loader()
        try:
            return importlib.import_module("yt_dlp")
        except ImportError:
            return None

    if _is_platform_media_url(clean_url) and allow_ytdlp:
        ytdlp_mod = _load_ytdlp()
        if ytdlp_mod is None:
            return {
                "status": "error",
                "code": "missing_dependency",
                "dependency": "yt-dlp",
                "url": clean_url,
                "error": "yt-dlp is not installed; cannot extract media from platform URLs. Install yt-dlp or provide a direct media file URL.",
            }
        res = await asyncio.to_thread(_try_ytdlp_download_sync, clean_url, target_dir, bounded_max, ytdlp_mod)
        if res.get("status") == "success":
            entry = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "url": clean_url,
                "final_url": clean_url,
                "path": res["path"],
                "filename": res["filename"],
                "sha256": res["sha256"],
                "size_bytes": res["size_bytes"],
                "detected_mime": res["detected_mime"],
                "content_type": res["content_type"],
                "warning": res["warning"],
            }
            manifest_path = _append_manifest(target_dir, entry)
            res["manifest_path"] = str(manifest_path)
            res["url"] = clean_url
            res["final_url"] = clean_url
        return res

    current_url = clean_url
    redirects = 0
    async with httpx.AsyncClient(
        follow_redirects=False,
        timeout=httpx.Timeout(30.0, connect=10.0),
        transport=transport,
    ) as client:
        while True:
            ssrf_err = _check_public_url(current_url, skip_dns_when_mocked=skip_dns)
            if ssrf_err:
                return {"status": "error", "code": "ssrf_blocked", "url": current_url, "error": ssrf_err}

            async with client.stream("GET", current_url) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("location", "").strip()
                    if not location:
                        return {
                            "status": "error",
                            "code": "invalid_redirect",
                            "url": current_url,
                            "error": f"Redirect HTTP {resp.status_code} missing Location header",
                        }
                    redirects += 1
                    if redirects > _MAX_REDIRECTS:
                        return {
                            "status": "error",
                            "code": "too_many_redirects",
                            "url": current_url,
                            "error": f"Exceeded maximum redirect hops ({_MAX_REDIRECTS})",
                        }
                    next_url = urljoin(current_url, location)
                    hop_err = _check_public_url(next_url, skip_dns_when_mocked=skip_dns)
                    if hop_err:
                        return {
                            "status": "error",
                            "code": "ssrf_blocked",
                            "url": next_url,
                            "redirect_from": current_url,
                            "error": f"Redirect blocked: {hop_err}",
                        }
                    current_url = next_url
                    continue

                if resp.status_code >= 400:
                    return {
                        "status": "error",
                        "code": "http_error",
                        "http_status": resp.status_code,
                        "url": current_url,
                        "error": f"HTTP {resp.status_code} while downloading asset",
                    }

                raw_cl = resp.headers.get("content-length")
                if raw_cl is not None:
                    try:
                        if int(raw_cl) > bounded_max:
                            return {
                                "status": "error",
                                "code": "file_too_large",
                                "url": current_url,
                                "content_length": int(raw_cl),
                                "max_bytes": bounded_max,
                                "error": f"Content-Length ({raw_cl} bytes) exceeds max_bytes={bounded_max}",
                            }
                    except ValueError:
                        pass

                safe_name = _sanitize_filename(filename, current_url)
                temp_path = target_dir / f".part-{uuid.uuid4().hex[:12]}"
                hasher = hashlib.sha256()
                total_bytes = 0
                header_buf = bytearray()
                too_large = False
                try:
                    with temp_path.open("wb") as fh:
                        async for chunk in resp.aiter_bytes(chunk_size=_CHUNK_SIZE):
                            if not chunk:
                                continue
                            total_bytes += len(chunk)
                            if total_bytes > bounded_max:
                                too_large = True
                                break
                            if len(header_buf) < 4096:
                                needed = 4096 - len(header_buf)
                                header_buf.extend(chunk[:needed])
                            hasher.update(chunk)
                            fh.write(chunk)
                except Exception as exc:
                    temp_path.unlink(missing_ok=True)
                    return {"status": "error", "code": "stream_error", "url": current_url, "error": str(exc)}

                if too_large:
                    temp_path.unlink(missing_ok=True)
                    return {
                        "status": "error",
                        "code": "file_too_large",
                        "url": current_url,
                        "max_bytes": bounded_max,
                        "error": f"Stream exceeded max_bytes={bounded_max} during download",
                    }

                content_type = resp.headers.get("content-type", "")
                detected_mime = detect_mime_from_magic(bytes(header_buf), content_type)
                if detected_mime == "text/html" and allow_ytdlp:
                    temp_path.unlink(missing_ok=True)
                    ytdlp_mod = _load_ytdlp()
                    if ytdlp_mod is None:
                        return {
                            "status": "error",
                            "code": "missing_dependency",
                            "dependency": "yt-dlp",
                            "url": current_url,
                            "error": "URL returned an HTML page rather than direct media, and yt-dlp is not installed to extract streams.",
                        }
                    return await asyncio.to_thread(_try_ytdlp_download_sync, current_url, target_dir, bounded_max, ytdlp_mod)

                digest = hasher.hexdigest()
                final_filename = f"{digest[:12]}-{safe_name}"
                final_path = (target_dir / final_filename).resolve()
                temp_path.replace(final_path)
                warning = _extension_warning(safe_name, detected_mime)
                entry = {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "url": clean_url,
                    "final_url": current_url,
                    "path": str(final_path),
                    "filename": final_filename,
                    "sha256": digest,
                    "size_bytes": total_bytes,
                    "detected_mime": detected_mime,
                    "content_type": (content_type or detected_mime).split(";", 1)[0].strip().lower(),
                    "warning": warning,
                }
                manifest_path = _append_manifest(target_dir, entry)
                root_dir = project_root().resolve()
                try:
                    rel_path = str(final_path.relative_to(root_dir)).replace("\\", "/")
                except ValueError:
                    rel_path = str(final_path).replace("\\", "/")
                return {
                    "status": "success",
                    "url": clean_url,
                    "final_url": current_url,
                    "path": str(final_path),
                    "relative_path": rel_path,
                    "filename": final_filename,
                    "sha256": digest,
                    "size_bytes": total_bytes,
                    "detected_mime": detected_mime,
                    "content_type": entry["content_type"],
                    "warning": warning,
                    "manifest_path": str(manifest_path),
                }


async def asset_download_handler(params: AssetDownloadParams) -> dict[str, Any]:
    return await asset_download(
        url=params.url,
        filename=params.filename,
        max_bytes=params.max_bytes,
        allow_ytdlp=params.allow_ytdlp,
    )


registry.register(
    ToolDefinition(
        name="asset_download",
        display_name="Download Public Asset",
        description=(
            "Stream-download a public HTTP(S) asset to apps/data/downloads/ with SSRF hop checks, "
            "size caps, SHA-256 naming, magic-byte MIME sniffing, and optional yt-dlp extraction."
        ),
        parameters={
            "url": {"type": "string", "description": "Public HTTP(S) asset or media URL."},
            "filename": {"type": "string", "description": "Optional sanitized basename override."},
            "max_bytes": {"type": "integer", "description": "Maximum allowed bytes (default 2 GiB)."},
            "allow_ytdlp": {"type": "boolean", "description": "Allow yt-dlp fallback for platform/HTML media pages."},
        },
        required_parameters=["url"],
        is_read_only=False,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_2_EXTERNAL,
        risk_level="medium",
        tool_effect=ToolEffect.EXTERNAL_NETWORK,
        timeout_seconds=120,
    ),
    asset_download_handler,
)
