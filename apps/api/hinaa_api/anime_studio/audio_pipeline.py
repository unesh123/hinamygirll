"""Untouched audio extraction, URL download (yt-dlp), stream-copy muxing & MD5 verification."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _run(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _ffmpeg_bin() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def audio_stream_md5(media_path: str | Path, timeout: int = 120) -> dict[str, Any]:
    """Return the exact MD5 hash of the first audio stream (`-map 0:a:0 -f md5 -`)."""
    p = Path(media_path)
    if not p.exists():
        return {"ok": False, "error": f"File not found: {p}", "md5": None}

    proc = _run(
        [_ffmpeg_bin(), "-v", "error", "-i", str(p), "-map", "0:a:0", "-f", "md5", "-"],
        timeout=timeout,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        return {
            "ok": False,
            "error": err or "No audio stream found or ffmpeg failed.",
            "md5": None,
        }

    md5_val = ""
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("MD5="):
            md5_val = line.split("=", 1)[1].strip().lower()
            break
    if not md5_val:
        return {"ok": False, "error": "ffmpeg did not emit an MD5 digest.", "md5": None}

    return {"ok": True, "md5": md5_val, "path": str(p)}


def extract_audio_stream(
    source_path: str | Path,
    out_path: str | Path,
    *,
    mode: str = "copy",
    timeout: int = 180,
) -> dict[str, Any]:
    """Extract the audio track from a video/media file.

    `mode`:
      - "copy": lossless stream copy (`-c:a copy`), preserves exact codec & MD5.
      - "mp3":  192k MP3 for waveform/transcription/analysis pipelines.
      - "wav":  16kHz mono PCM WAV for ASR / RMS loudness analysis.
    """
    src = Path(source_path)
    dst = Path(out_path)
    if not src.exists():
        return {"ok": False, "error": f"Source not found: {src}"}
    dst.parent.mkdir(parents=True, exist_ok=True)

    cmd = [_ffmpeg_bin(), "-v", "error", "-y", "-i", str(src), "-vn"]
    if mode == "copy":
        cmd += ["-map", "0:a:0", "-c:a", "copy", str(dst)]
    elif mode == "mp3":
        cmd += ["-map", "0:a:0", "-c:a", "libmp3lame", "-q:a", "2", str(dst)]
    elif mode == "wav":
        cmd += ["-map", "0:a:0", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)]
    else:
        return {"ok": False, "error": f"Unsupported extract mode: {mode}"}

    proc = _run(cmd, timeout=timeout)
    if proc.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        return {
            "ok": False,
            "error": (proc.stderr or proc.stdout or "ffmpeg audio extraction failed").strip(),
        }

    result: dict[str, Any] = {
        "ok": True,
        "mode": mode,
        "source_path": str(src),
        "output_path": str(dst),
        "size_bytes": dst.stat().st_size,
    }
    if mode == "copy":
        src_md5 = audio_stream_md5(src)
        dst_md5 = audio_stream_md5(dst)
        result["source_audio_md5"] = src_md5.get("md5")
        result["output_audio_md5"] = dst_md5.get("md5")
        result["audio_md5_match"] = bool(
            src_md5.get("ok") and dst_md5.get("ok") and src_md5["md5"] == dst_md5["md5"]
        )
    else:
        h = hashlib.md5(dst.read_bytes()).hexdigest()
        result["file_md5"] = h
    return result


def mux_original_audio_with_md5_check(
    video_path: str | Path,
    audio_source_path: str | Path,
    output_path: str | Path,
    *,
    timeout: int = 240,
) -> dict[str, Any]:
    """Mux the original untouched audio stream onto a rendered video (`-c copy`) and verify MD5 match."""
    vid = Path(video_path)
    aud = Path(audio_source_path)
    out = Path(output_path)
    if not vid.exists():
        return {"ok": False, "error": f"Video not found: {vid}", "audio_md5_match": False}
    if not aud.exists():
        return {"ok": False, "error": f"Audio source not found: {aud}", "audio_md5_match": False}
    out.parent.mkdir(parents=True, exist_ok=True)

    src_hash = audio_stream_md5(aud, timeout=timeout)
    if not src_hash.get("ok"):
        return {
            "ok": False,
            "error": f"Audio source has no readable audio stream: {src_hash.get('error')}",
            "audio_md5_match": False,
        }

    cmd = [
        _ffmpeg_bin(),
        "-v", "error",
        "-y",
        "-i", str(vid),
        "-i", str(aud),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c", "copy",
        "-movflags", "+faststart",
        str(out),
    ]
    proc = _run(cmd, timeout=timeout)
    if proc.returncode != 0 or not out.exists() or out.stat().st_size == 0:
        return {
            "ok": False,
            "error": (proc.stderr or proc.stdout or "ffmpeg stream-copy mux failed").strip(),
            "audio_md5_match": False,
        }

    out_hash = audio_stream_md5(out, timeout=timeout)
    matched = bool(out_hash.get("ok") and out_hash["md5"] == src_hash["md5"])
    return {
        "ok": matched,
        "output_path": str(out),
        "size_bytes": out.stat().st_size,
        "source_audio_md5": src_hash["md5"],
        "output_audio_md5": out_hash.get("md5"),
        "audio_md5_match": matched,
        "error": None if matched else "Output audio MD5 does not match original source audio MD5.",
    }


def download_media_audio(
    url: str,
    out_dir: str | Path,
    *,
    audio_only: bool = False,
    timeout: int = 180,
) -> dict[str, Any]:
    """Download a reel/video or its audio via `yt-dlp`, failing honestly if blocked or missing."""
    clean_url = (url or "").strip()
    if not clean_url.startswith(("http://", "https://")):
        return {"ok": False, "error": "URL must start with http:// or https://"}

    try:
        import yt_dlp  # type: ignore[import-untyped]
    except Exception:
        return {
            "ok": False,
            "error": "yt-dlp is not installed in the backend Python environment.",
        }

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(target_dir / "%(id)s.%(ext)s")

    ydl_opts: dict[str, Any] = {
        "outtmpl": out_tmpl,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": min(timeout, 60),
    }
    if audio_only:
        ydl_opts["format"] = "bestaudio/best"
    else:
        ydl_opts["format"] = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/best"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)
            filename = ydl.prepare_filename(info)
    except Exception as exc:
        return {
            "ok": False,
            "url": clean_url,
            "error": f"yt-dlp download failed: {exc}",
        }

    downloaded = Path(filename)
    if not downloaded.exists():
        # Handle extension change after merge
        matches = list(target_dir.glob(f"{info.get('id', '*')}.*")) if isinstance(info, dict) else []
        if matches:
            downloaded = max(matches, key=lambda p: p.stat().st_mtime)
    if not downloaded.exists():
        return {"ok": False, "url": clean_url, "error": "Download finished but output file was not found."}

    md5_info = audio_stream_md5(downloaded)
    return {
        "ok": True,
        "url": clean_url,
        "output_path": str(downloaded),
        "title": info.get("title") if isinstance(info, dict) else None,
        "duration_sec": info.get("duration") if isinstance(info, dict) else None,
        "size_bytes": downloaded.stat().st_size,
        "audio_md5": md5_info.get("md5"),
        "has_audio": bool(md5_info.get("ok")),
    }
