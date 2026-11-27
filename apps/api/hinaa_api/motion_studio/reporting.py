"""Truthful render receipt construction, FFmpeg loudnorm parsing, and factual summaries.

Every field reported in a `MotionRenderReceipt` and returned by `summarize_receipt()`
is strictly derived from measured ffprobe/FFmpeg/QC outputs and never inferred.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

_LOUDNORM_BLOCK_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)


def _finite_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return round(parsed, 2)


class LoudnessMeasurement(BaseModel):
    """Measured EBU R128 loudness values extracted from FFmpeg loudnorm stderr JSON."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    integrated_lufs: float
    true_peak_db: float | None = None
    lra_lu: float | None = None
    target_lufs: float = -14.0


class AudioReceipt(BaseModel):
    """Measured audio stream metadata and optional measured loudness."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    codec: str | None = None
    channels: int = Field(0, ge=0)
    sample_rate_hz: int | None = Field(None, ge=1)
    source_kind: Literal["none", "file", "preset"] = "none"
    preset_name: str | None = None
    loudness: LoudnessMeasurement | None = None


class MotionRenderReceipt(BaseModel):
    """Machine-readable verifiable receipt for a local render artifact."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    schema_version: Literal[1] = 1
    rendered: bool
    renderer: str
    asset_id: str | None = None
    mp4_path: str | None = None
    download_url: str | None = None
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    fps: float = Field(gt=0)
    duration_s: float = Field(ge=0)
    frame_count: int = Field(ge=0)
    video_codec: str | None = None
    size_bytes: int = Field(ge=0)
    sha256: str
    audio: AudioReceipt | None = None
    beats_count: int = Field(0, ge=0)
    bpm: float | None = Field(None, gt=0)
    warnings: list[str] = Field(default_factory=list)
    render_seconds: float | None = Field(None, ge=0)
    ffprobe_verified: bool = False
    created_at: str


def parse_loudnorm_json(
    ffmpeg_stderr: str,
    *,
    target_lufs: float = -14.0,
) -> dict[str, float] | None:
    """Parse FFmpeg `loudnorm=...:print_format=json` stderr block into finite metrics.

    Returns `None` if no JSON summary block was printed or integrated output LUFS is non-finite
    (for example `-inf` on completely silent tracks).
    """
    if not ffmpeg_stderr:
        return None
    matches = _LOUDNORM_BLOCK_RE.findall(ffmpeg_stderr)
    for raw in reversed(matches):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        out_i = _finite_float(payload.get("output_i"))
        if out_i is None:
            continue
        result: dict[str, float] = {
            "integrated_lufs": out_i,
            "target_lufs": round(float(target_lufs), 2),
        }
        out_tp = _finite_float(payload.get("output_tp"))
        if out_tp is not None:
            result["true_peak_db"] = out_tp
        out_lra = _finite_float(payload.get("output_lra"))
        if out_lra is not None:
            result["lra_lu"] = out_lra
        return result
    return None


def _extract_audio_sample_rate(probe: dict[str, Any]) -> int | None:
    streams = (probe.get("ffprobe_output") or {}).get("streams") or []
    for stream in streams:
        if isinstance(stream, dict) and stream.get("codec_type") == "audio":
            try:
                sr = int(stream.get("sample_rate") or 0)
            except (TypeError, ValueError):
                return None
            return sr if sr > 0 else None
    return None


def build_render_receipt(
    *,
    renderer: str,
    probe: dict[str, Any],
    asset_id: str | None = None,
    mp4_path: str | None = None,
    download_url: str | None = None,
    frame_count: int = 0,
    audio_source_kind: Literal["none", "file", "preset"] = "none",
    audio_preset: str | None = None,
    beats_count: int = 0,
    bpm: float | None = None,
    warnings: list[str] | None = None,
    render_seconds: float | None = None,
    created_at: str | None = None,
) -> MotionRenderReceipt:
    """Construct a verified `MotionRenderReceipt` from measured probe and pipeline outputs."""
    channels = int(probe.get("audio_channels") or 0)
    audio_codec = probe.get("audio_codec")
    loudnorm_raw = probe.get("loudnorm") if isinstance(probe.get("loudnorm"), dict) else None
    audio_receipt: AudioReceipt | None = None
    if channels > 0 or audio_codec:
        loudness_obj = LoudnessMeasurement.model_validate(loudnorm_raw) if loudnorm_raw else None
        audio_receipt = AudioReceipt(
            codec=str(audio_codec) if audio_codec else None,
            channels=max(0, channels),
            sample_rate_hz=_extract_audio_sample_rate(probe),
            source_kind=audio_source_kind,
            preset_name=audio_preset if audio_source_kind == "preset" else None,
            loudness=loudness_obj,
        )

    clean_bpm = float(bpm) if (bpm is not None and math.isfinite(float(bpm)) and float(bpm) > 0) else None
    return MotionRenderReceipt(
        rendered=bool(probe.get("size_bytes", 0) > 0 and probe.get("video_codec")),
        renderer=renderer,
        asset_id=asset_id,
        mp4_path=mp4_path,
        download_url=download_url,
        width=int(probe.get("width") or 0),
        height=int(probe.get("height") or 0),
        fps=float(probe.get("fps") or 0.0),
        duration_s=round(float(probe.get("duration_sec") or 0.0), 3),
        frame_count=max(0, int(frame_count)),
        video_codec=probe.get("video_codec"),
        size_bytes=int(probe.get("size_bytes") or 0),
        sha256=str(probe.get("checksum_sha256") or ""),
        audio=audio_receipt,
        beats_count=max(0, int(beats_count)),
        bpm=round(clean_bpm, 2) if clean_bpm is not None else None,
        warnings=list(warnings or []),
        render_seconds=round(float(render_seconds), 2) if render_seconds is not None else None,
        ffprobe_verified=bool(probe.get("ffprobe_output")),
        created_at=created_at or datetime.now(timezone.utc).isoformat(),
    )


def summarize_receipt(receipt: MotionRenderReceipt) -> str:
    """Format a strictly factual summary from measured fields only.

    Never emits audio codec/channel/LUFS strings unless measured on the output stream,
    never claims beat-sync unless beats_count > 0, and never fabricates missing fields.
    """
    codec_label = (receipt.video_codec or "unknown").upper()
    parts = [
        f"Rendered {receipt.width}x{receipt.height} {codec_label} MP4",
        f"{receipt.duration_s:.2f}s ({receipt.frame_count} frames @ {receipt.fps:g} fps)",
        f"{receipt.size_bytes} bytes",
    ]
    if receipt.audio and receipt.audio.codec:
        audio_desc = f"audio {receipt.audio.codec.upper()} {receipt.audio.channels}ch"
        if receipt.audio.loudness is not None:
            audio_desc += f" ({receipt.audio.loudness.integrated_lufs:.2f} LUFS)"
        parts.append(audio_desc)
    else:
        parts.append("no audio stream")

    if receipt.beats_count > 0:
        beat_note = f"{receipt.beats_count} beat markers"
        if receipt.bpm is not None:
            beat_note += f" (~{receipt.bpm:g} BPM)"
        parts.append(beat_note)

    if receipt.render_seconds is not None:
        parts.append(f"render time {receipt.render_seconds:.2f}s")

    if receipt.mp4_path:
        parts.append(f"file={receipt.mp4_path}")

    summary = "; ".join(parts) + "."
    if receipt.warnings:
        summary += f" Warnings ({len(receipt.warnings)}): " + " | ".join(receipt.warnings)
    return summary
