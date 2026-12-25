"""Offline Media Transcription & Subtitle Ingestion (Phases 70-74)."""
from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..tools.workspace_coding_tools import _sanitized_command_env
from .discovery import _ffmpeg_executable, _ffprobe_executable

logger = logging.getLogger("hinaa.trendclip.transcriber")

_SRT_TIME_RE = re.compile(r"(\d{1,2}:)?(\d{2}):(\d{2})[,.](\d{3})")


@dataclass
class TranscriptSegment:
    start_s: float
    end_s: float
    text: str
    confidence: float = 0.85
    source: str = "unknown"

    @property
    def words_per_sec(self) -> float:
        dur = max(0.25, self.end_s - self.start_s)
        words = len([w for w in self.text.split() if w.strip()])
        return round(words / dur, 2)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["words_per_sec"] = self.words_per_sec
        return d


def _parse_timestamp_seconds(ts: str) -> float | None:
    m = _SRT_TIME_RE.search(ts.strip())
    if not m:
        return None
    hrs = int(m.group(1)[:-1]) if m.group(1) else 0
    mins = int(m.group(2))
    secs = int(m.group(3))
    ms = int(m.group(4))
    return round(hrs * 3600 + mins * 60 + secs + ms / 1000.0, 3)


def parse_subtitle_file(sub_path: Path) -> list[TranscriptSegment]:
    """Parse local .srt or .vtt transcript files into normalized segments."""
    if not sub_path.is_file():
        return []
    raw = sub_path.read_text(encoding="utf-8", errors="replace")
    segments: list[TranscriptSegment] = []
    blocks = re.split(r"\r?\n\s*\r?\n", raw)
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        arrow_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), -1)
        if arrow_idx < 0:
            continue
        parts = lines[arrow_idx].split("-->")
        if len(parts) < 2:
            continue
        t_start = _parse_timestamp_seconds(parts[0])
        t_end = _parse_timestamp_seconds(parts[1])
        if t_start is None or t_end is None or t_end <= t_start:
            continue
        text_lines = [re.sub(r"<[^>]+>", "", ln).strip() for ln in lines[arrow_idx + 1 :]]
        text = " ".join(ln for ln in text_lines if ln).strip()
        if text:
            segments.append(TranscriptSegment(start_s=t_start, end_s=t_end, text=text, confidence=0.9, source="subtitle"))
    return segments


def probe_media_duration(media_path: Path) -> float:
    """Measure exact media duration in seconds using ffprobe."""
    ffprobe = _ffprobe_executable()
    if not ffprobe or not media_path.is_file():
        return 0.0
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            env=_sanitized_command_env(),
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
        )
        return max(0.0, float((proc.stdout or "0").strip() or 0.0))
    except Exception:
        return 0.0


def probe_audio_silence_peaks(media_path: Path, duration_s: float) -> list[tuple[float, float]]:
    """Detect active audio regions via FFmpeg silencedetect when no Whisper model is present."""
    ffmpeg = _ffmpeg_executable()
    if not ffmpeg or not media_path.is_file() or duration_s <= 0:
        return []
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(media_path), "-af", "silencedetect=noise=-32dB:d=0.6", "-f", "null", "-"],
            env=_sanitized_command_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            shell=False,
        )
        log = proc.stderr or ""
    except Exception:
        return []

    silences: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in log.splitlines():
        if "silence_start:" in line:
            try:
                cur_start = float(line.split("silence_start:")[-1].strip().split()[0])
            except Exception:
                cur_start = None
        elif "silence_end:" in line and cur_start is not None:
            try:
                s_end = float(line.split("silence_end:")[-1].strip().split("|")[0].strip())
                silences.append((cur_start, s_end))
                cur_start = None
            except Exception:
                cur_start = None

    if not silences:
        return [(0.0, duration_s)]
    active: list[tuple[float, float]] = []
    cursor = 0.0
    for s_start, s_end in silences:
        if s_start - cursor > 1.0:
            active.append((round(cursor, 2), round(s_start, 2)))
        cursor = max(cursor, s_end)
    if duration_s - cursor > 1.0:
        active.append((round(cursor, 2), round(duration_s, 2)))
    return active or [(0.0, duration_s)]


def transcribe_media(
    media_path: Path,
    *,
    subtitle_files: list[str] | None = None,
    prefer_whisper: bool = True,
    whisper_model_size: str = "base",
) -> dict[str, Any]:
    """Transcribe local media using faster-whisper, existing subtitles, or FFmpeg audio segmentation."""
    duration_s = probe_media_duration(media_path)

    for sub in subtitle_files or []:
        segs = parse_subtitle_file(Path(sub))
        if segs:
            return {
                "ok": True,
                "engine": "subtitle_track",
                "duration_seconds": duration_s,
                "segments": [s.to_dict() for s in segs],
            }

    if prefer_whisper:
        try:
            from faster_whisper import WhisperModel  # type: ignore
            from ..voice.multilingual import MultilingualNormalizer, STT_INITIAL_PROMPT

            model = WhisperModel(whisper_model_size, device="cpu", compute_type="int8")
            raw_segs, _info = model.transcribe(
                str(media_path),
                vad_filter=True,
                initial_prompt=STT_INITIAL_PROMPT,
            )
            segs = [
                TranscriptSegment(
                    start_s=round(float(s.start), 2),
                    end_s=round(float(s.end), 2),
                    text=MultilingualNormalizer.normalize_transcript(str(s.text or "").strip())
                    or str(s.text or "").strip(),
                    confidence=0.92,
                    source="faster_whisper",
                )
                for s in raw_segs
                if str(s.text or "").strip()
            ]
            if segs:
                return {
                    "ok": True,
                    "engine": f"faster_whisper:{whisper_model_size}",
                    "duration_seconds": duration_s,
                    "segments": [s.to_dict() for s in segs],
                }
        except Exception as exc:
            logger.info("faster-whisper offline/unavailable (%s); falling back to acoustic segmentation.", exc)

    active_spans = probe_audio_silence_peaks(media_path, duration_s)
    acoustic_segs = [
        TranscriptSegment(
            start_s=start,
            end_s=end,
            text=f"High-activity segment {idx + 1} ({start:.1f}s - {end:.1f}s)",
            confidence=0.65,
            source="ffmpeg_silencedetect",
        )
        for idx, (start, end) in enumerate(active_spans)
    ]
    return {
        "ok": True,
        "engine": "ffmpeg_silencedetect",
        "duration_seconds": duration_s,
        "segments": [s.to_dict() for s in acoustic_segs],
    }
