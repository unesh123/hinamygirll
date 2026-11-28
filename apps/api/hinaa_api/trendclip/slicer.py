"""Direct FFmpeg Batch Slicer, 9:16 Vertical Reframe, & Caption Burner (Phases 80-87)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

from ..tools.workspace_coding_tools import _sanitized_command_env
from .discovery import _ffmpeg_executable, _ffprobe_executable
from .moments import ClipMoment

logger = logging.getLogger("hinaa.trendclip.slicer")

_SAFE_CLIP_SLUG_RE = re.compile(r"[^a-zA-Z0-9_-]+")


@dataclass
class BatchSliceConfig:
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    reframe_mode: Literal["crop", "pillarbox"] = "crop"
    normalize_audio: bool = True
    burn_captions: bool = False
    fps: int = 25
    preset: str = "veryfast"
    crf: int = 20


@dataclass
class SlicedClipResult:
    index: int
    filename: str
    path: str
    start_s: float
    end_s: float
    duration_s: float
    width: int
    height: int
    fps: float
    file_size_bytes: int
    title: str
    score: float
    transcript_excerpt: str
    captions_burned: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _probe_stream_info(media_path: Path) -> dict[str, Any]:
    ffprobe = _ffprobe_executable()
    if not ffprobe or not media_path.is_file():
        return {"duration": 0.0, "width": 0, "height": 0, "has_audio": False, "fps": 0.0}
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,width,height,r_frame_rate",
                "-of",
                "json",
                str(media_path),
            ],
            env=_sanitized_command_env(),
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
        )
        data = json.loads(proc.stdout or "{}")
        fmt_dur = float((data.get("format") or {}).get("duration") or 0.0)
        width = 0
        height = 0
        has_audio = False
        fps = 0.0
        for st in data.get("streams") or []:
            ctype = st.get("codec_type")
            if ctype == "video":
                width = int(st.get("width") or 0)
                height = int(st.get("height") or 0)
                rfr = str(st.get("r_frame_rate") or "0/1")
                if "/" in rfr:
                    num, den = rfr.split("/", 1)
                    if float(den or 1) > 0:
                        fps = round(float(num or 0) / float(den or 1), 2)
            elif ctype == "audio":
                has_audio = True
        return {"duration": round(fmt_dur, 2), "width": width, "height": height, "has_audio": has_audio, "fps": fps}
    except Exception:
        return {"duration": 0.0, "width": 0, "height": 0, "has_audio": False, "fps": 0.0}


def _slug_filename(idx: int, title: str, prefix: str = "") -> str:
    clean = _SAFE_CLIP_SLUG_RE.sub("_", (title or f"clip_{idx:02d}").lower()).strip("_")[:42]
    if prefix:
        p = _SAFE_CLIP_SLUG_RE.sub("_", prefix.lower()).strip("_")[:18]
        return f"{idx:02d}_{p}_{clean or 'moment'}.mp4"
    return f"{idx:02d}_{clean or 'moment'}.mp4"


def _write_clip_ass_subtitles(
    ass_path: Path,
    moment: ClipMoment,
    segments: list[dict[str, Any]],
    width: int,
    height: int,
) -> bool:
    """Create a styled ASS subtitle file re-based to clip start_s."""
    clip_segs = [
        s
        for s in segments
        if float(s.get("end_s", 0)) > moment.start_s and float(s.get("start_s", 0)) < moment.end_s
    ]
    if not clip_segs:
        return False

    def _fmt_ass(t: float) -> str:
        t = max(0.0, t)
        hrs = int(t // 3600)
        mins = int((t % 3600) // 60)
        secs = int(t % 60)
        cs = int(round((t - int(t)) * 100))
        return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"

    font_size = 54 if height > width else 42
    margin_v = int(height * 0.14)
    header = "\n".join([
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Arial,{font_size},&H00FFFFFF,&H0000FFFF,&H00101218,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,48,48,{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])
    lines = [header]
    for s in clip_segs:
        st = max(0.0, float(s.get("start_s", 0.0)) - moment.start_s)
        en = min(moment.duration_s, float(s.get("end_s", 0.0)) - moment.start_s)
        if en <= st + 0.05:
            continue
        txt = str(s.get("text", "")).replace("\n", " ").replace("{", "").replace("}", "").strip()
        if txt:
            lines.append(f"Dialogue: 0,{_fmt_ass(st)},{_fmt_ass(en)},Default,,0,0,0,,{txt}")

    if len(lines) <= 1:
        return False
    ass_path.write_text("\n".join(lines), encoding="utf-8")
    return True


def _escape_ffmpeg_filter_path(path: Path) -> str:
    # Escape backslashes and drive colons cleanly for Windows FFmpeg filter args
    raw = str(path.resolve()).replace("\\", "/")
    return raw.replace(":", r"\:").replace("'", r"\'")


async def slice_clips_batch(
    source_path: Path,
    output_dir: Path,
    moments: list[ClipMoment],
    *,
    config: BatchSliceConfig | None = None,
    segments: list[dict[str, Any]] | None = None,
    clip_prefix: str = "",
    on_progress: Callable[[int, str], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    """Slice all selected ClipMoment windows into universal H.264/AAC MP4 files."""
    ffmpeg = _ffmpeg_executable()
    if not ffmpeg:
        return {"ok": False, "code": "FFMPEG_UNAVAILABLE", "error": "ffmpeg executable not found.", "clips": []}
    if not source_path.is_file():
        return {"ok": False, "code": "SOURCE_MISSING", "error": f"Source video not found: {source_path}", "clips": []}
    if not moments:
        return {"ok": False, "code": "NO_MOMENTS", "error": "No highlight moments selected to slice.", "clips": []}

    cfg = config or BatchSliceConfig()
    output_dir.mkdir(parents=True, exist_ok=True)
    src_info = _probe_stream_info(source_path)
    out_w, out_h = (1080, 1920) if cfg.aspect_ratio == "9:16" else (1920, 1080)

    results: list[SlicedClipResult] = []
    errors: list[str] = []
    total = len(moments)

    for idx, moment in enumerate(moments, start=1):
        fname = _slug_filename(idx, moment.title, prefix=clip_prefix)
        out_file = output_dir / fname
        ass_file = output_dir / f".tmp_{idx:02d}.ass"
        burned = False
        if cfg.burn_captions and segments:
            burned = _write_clip_ass_subtitles(ass_file, moment, segments, out_w, out_h)

        if cfg.aspect_ratio == "9:16" and cfg.reframe_mode == "pillarbox":
            vf = (
                f"split=2[bg][fg];"
                f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},gblur=sigma=24[bgb];"
                f"[fg]scale={out_w}:-2:force_original_aspect_ratio=decrease[fgs];"
                f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,fps={cfg.fps},setsar=1"
            )
        else:
            vf = (
                f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
                f"crop={out_w}:{out_h},fps={cfg.fps},setsar=1"
            )

        if burned and ass_file.is_file():
            vf = f"{vf},ass='{_escape_ffmpeg_filter_path(ass_file)}'"

        argv = [
            ffmpeg,
            "-y",
            "-ss",
            f"{moment.start_s:.2f}",
            "-i",
            str(source_path),
            "-t",
            f"{moment.duration_s:.2f}",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            cfg.preset,
            "-crf",
            str(cfg.crf),
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
        if src_info.get("has_audio"):
            if cfg.normalize_audio:
                argv.extend(["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"])
            argv.extend(["-c:a", "aac", "-b:a", "192k", "-ar", "48000"])
        else:
            argv.append("-an")
        argv.append(str(out_file))

        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                env=_sanitized_command_env(),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=180.0)
        finally:
            if ass_file.is_file():
                ass_file.unlink(missing_ok=True)

        if proc.returncode != 0 or not out_file.is_file() or out_file.stat().st_size == 0:
            err = stderr_b.decode("utf-8", errors="replace").strip()[-300:]
            errors.append(f"Clip {idx} ({fname}) failed: {err}")
            continue

        out_meta = _probe_stream_info(out_file)
        results.append(
            SlicedClipResult(
                index=idx,
                filename=fname,
                path=str(out_file.resolve()),
                start_s=moment.start_s,
                end_s=moment.end_s,
                duration_s=out_meta.get("duration") or moment.duration_s,
                width=out_meta.get("width") or out_w,
                height=out_meta.get("height") or out_h,
                fps=out_meta.get("fps") or float(cfg.fps),
                file_size_bytes=out_file.stat().st_size,
                title=moment.title,
                score=moment.score,
                transcript_excerpt=moment.transcript_excerpt,
                captions_burned=burned,
            )
        )
        if on_progress:
            pct = int(round((idx / total) * 100))
            await on_progress(pct, f"Rendered clip {idx}/{total}: {fname}")

    return {
        "ok": len(results) > 0,
        "rendered_count": len(results),
        "failed_count": len(errors),
        "errors": errors,
        "clips": [c.to_dict() for c in results],
    }
