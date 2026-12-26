"""HINA One-Brain tools for Anime Lip-Sync Studio (`anime_lipsync_render`, `audio_extract_verify`)."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..anime_studio import (
    audio_stream_md5,
    check_image_edit_capability,
    download_media_audio,
    extract_audio_stream,
    mux_original_audio_with_md5_check,
    render_anime_lipsync_video,
    separate_vocal_stem,
    transcribe_word_timestamps,
)
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class AudioExtractVerifyParams(BaseModel):
    action: Literal["extract", "md5", "mux_verify", "download"] = Field(
        "extract",
        description="extract: strip audio from video; md5: hash audio stream; mux_verify: copy original audio onto rendered video + verify MD5; download: fetch reel/audio via yt-dlp.",
    )
    source_path: str | None = Field(None, max_length=500, description="Source video/audio path.")
    video_path: str | None = Field(None, max_length=500, description="Rendered video path (for mux_verify).")
    output_path: str | None = Field(None, max_length=500, description="Output path or directory (for download).")
    url: str | None = Field(None, max_length=1000, description="HTTP(S) URL for yt-dlp download.")
    mode: Literal["copy", "mp3", "wav"] = Field("copy", description="Audio extraction mode.")
    audio_only: bool = Field(False, description="Download audio only when action=download.")


class AnimeLipsyncRenderParams(BaseModel):
    rig_dir: str = Field(..., max_length=500, description="Directory containing 3-state face rigs (<id>_cl, <id>_op, <id>_bl).")
    audio_source_path: str = Field(..., max_length=500, description="Original audio/video source whose audio stream is copied untouched (-c copy + MD5 check).")
    shots_spec: list[dict[str, Any]] = Field(..., description="List of shots: {kind: 'talk'|'clip', face_id?, clip_path?, speaker?, start, end, shout?, wild?}.")
    words: list[list[Any]] = Field(default_factory=list, description="Timed caption/lip-sync words: [[text, start_sec, end_sec, speaker], ...].")
    duration_sec: float = Field(..., gt=0.5, le=300.0, description="Total reel duration in seconds.")
    output_mp4: str = Field(..., max_length=500, description="Destination MP4 file path.")
    refs_dir: str | None = Field(None, max_length=500, description="Optional canonical character reference directory (refs/).")
    title: str | None = Field(None, max_length=120, description="Optional white title above the picture frame (omit when not requested).")
    ring_times: list[float] | None = Field(None, description="Optional timestamps (sec) for white ring flash + impact flash.")
    shake_times: list[float] | None = Field(None, description="Optional timestamps (sec) for short screen shake.")
    heart_time: float | None = Field(None, description="Optional timestamp (sec) to draw the pink neon heart.")
    petals_enabled: bool = Field(True, description="Enable floating pink petals.")
    fps: int = Field(30, ge=24, le=60)
    auto_transcribe: bool = Field(False, description="When words is empty, auto-generate word timings via faster-whisper.")
    language: str | None = Field(None, max_length=16, description="Optional ISO language code (e.g. hi, en) for auto_transcribe.")
    whisper_model: str = Field("tiny", max_length=32, description="faster-whisper model size when auto_transcribe=True.")


async def audio_extract_verify_handler(params: AudioExtractVerifyParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = AudioExtractVerifyParams.model_validate(params)
    if params.action == "md5":
        if not params.source_path:
            return {"ok": False, "error": "source_path is required for action=md5"}
        return await asyncio.to_thread(audio_stream_md5, params.source_path)
    if params.action == "extract":
        if not params.source_path or not params.output_path:
            return {"ok": False, "error": "source_path and output_path are required for action=extract"}
        return await asyncio.to_thread(
            extract_audio_stream, params.source_path, params.output_path, mode=params.mode
        )
    if params.action == "mux_verify":
        if not params.video_path or not params.source_path or not params.output_path:
            return {"ok": False, "error": "video_path, source_path (audio), and output_path are required for action=mux_verify"}
        return await asyncio.to_thread(
            mux_original_audio_with_md5_check, params.video_path, params.source_path, params.output_path
        )
    if params.action == "download":
        if not params.url or not params.output_path:
            return {"ok": False, "error": "url and output_path (directory) are required for action=download"}
        return await asyncio.to_thread(
            download_media_audio, params.url, params.output_path, audio_only=params.audio_only
        )
    return {"ok": False, "error": f"Unknown action: {params.action}"}


async def anime_lipsync_render_handler(params: AnimeLipsyncRenderParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = AnimeLipsyncRenderParams.model_validate(params)
    return await asyncio.to_thread(
        render_anime_lipsync_video,
        rig_dir=params.rig_dir,
        audio_source_path=params.audio_source_path,
        shots_spec=params.shots_spec,
        words=params.words,
        duration_sec=params.duration_sec,
        output_mp4=params.output_mp4,
        refs_dir=params.refs_dir,
        title=params.title,
        ring_times=params.ring_times,
        shake_times=params.shake_times,
        heart_time=params.heart_time,
        petals_enabled=params.petals_enabled,
        fps=params.fps,
        auto_transcribe=params.auto_transcribe,
        language=params.language,
        whisper_model=params.whisper_model,
    )


registry.register(
    ToolDefinition(
        name="audio_extract_verify",
        display_name="Audio: Extract, Download & Verify MD5",
        description=(
            "Extract untouched audio from video (-c:a copy, mp3, or wav), download reel/video audio via yt-dlp, "
            "compute exact audio-stream MD5 hashes, or mux original untouched audio onto a rendered video with MD5 verification."
        ),
        parameters={
            "action": {"type": "string", "enum": ["extract", "md5", "mux_verify", "download"]},
            "source_path": {"type": "string"},
            "video_path": {"type": "string"},
            "output_path": {"type": "string"},
            "url": {"type": "string"},
            "mode": {"type": "string", "enum": ["copy", "mp3", "wav"]},
            "audio_only": {"type": "boolean"},
        },
        required_parameters=["action"],
        is_read_only=False,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        is_long_running=True,
        timeout_seconds=240,
    ),
    audio_extract_verify_handler,
)

registry.register(
    ToolDefinition(
        name="anime_lipsync_render",
        display_name="Anime Studio: 3-State Lip-Sync Reel Renderer",
        description=(
            "Render a vertical 1080x1920 @ 30fps 2D anime lip-sync reel (1080x1350 inner picture at y=285) "
            "using 3-state face rigs (_cl/_op/_bl, zero ghost mouths), Devanagari/English phoneme + RMS lip-sync, "
            "Mukta-Bold speaker-colored captions (Chromium HarfBuzz shaped), petals/flash/shake/heart, and untouched original audio (-c copy + MD5 match). "
            f"Image-edit capability: {check_image_edit_capability()['image_edit_configured']}."
        ),
        parameters={
            "rig_dir": {"type": "string"},
            "audio_source_path": {"type": "string"},
            "shots_spec": {"type": "array"},
            "words": {"type": "array"},
            "duration_sec": {"type": "number"},
            "output_mp4": {"type": "string"},
            "refs_dir": {"type": "string"},
            "title": {"type": "string"},
            "ring_times": {"type": "array"},
            "shake_times": {"type": "array"},
            "heart_time": {"type": "number"},
            "petals_enabled": {"type": "boolean"},
            "fps": {"type": "integer"},
        },
        required_parameters=["rig_dir", "audio_source_path", "shots_spec", "duration_sec", "output_mp4"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        is_long_running=True,
        timeout_seconds=600,
    ),
    anime_lipsync_render_handler,
)


class AudioTranscribeParams(BaseModel):
    media_path: str = Field(..., max_length=500, description="Audio or video file path.")
    language: str | None = Field(None, max_length=16, description="Optional ISO language code (e.g. hi, en).")
    model_size: str = Field("small", max_length=32, description="faster-whisper model size (tiny, base, small, medium, large-v3).")
    default_speaker: str = Field("r", max_length=8)


class AudioSeparateParams(BaseModel):
    media_path: str = Field(..., max_length=500, description="Audio or video file path.")
    out_dir: str = Field(..., max_length=500, description="Output directory for separated stems.")
    model: str = Field("htdemucs", max_length=32)


async def audio_transcribe_words_handler(params: AudioTranscribeParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = AudioTranscribeParams.model_validate(params)
    return await asyncio.to_thread(
        transcribe_word_timestamps,
        params.media_path,
        language=params.language,
        model_size=params.model_size,
        default_speaker=params.default_speaker,
    )


async def audio_separate_stems_handler(params: AudioSeparateParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = AudioSeparateParams.model_validate(params)
    return await asyncio.to_thread(
        separate_vocal_stem,
        params.media_path,
        params.out_dir,
        model=params.model,
    )


registry.register(
    ToolDefinition(
        name="audio_transcribe_words",
        display_name="Audio: Word-Level Timestamps (faster-whisper)",
        description="Transcribe Hindi/English/multilingual audio or video into exact word-level timestamps [[word, start, end, speaker], ...] for lip-sync and captions.",
        parameters={
            "media_path": {"type": "string"},
            "language": {"type": "string"},
            "model_size": {"type": "string"},
            "default_speaker": {"type": "string"},
        },
        required_parameters=["media_path"],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="media",
        is_long_running=True,
        timeout_seconds=300,
    ),
    audio_transcribe_words_handler,
)

registry.register(
    ToolDefinition(
        name="audio_separate_stems",
        display_name="Audio: Separate Vocals & Music (Demucs)",
        description="Separate vocals and accompaniment stems from audio/video using Meta Demucs (htdemucs) so lip-sync runs on clean speech.",
        parameters={
            "media_path": {"type": "string"},
            "out_dir": {"type": "string"},
            "model": {"type": "string"},
        },
        required_parameters=["media_path", "out_dir"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        is_long_running=True,
        timeout_seconds=300,
    ),
    audio_separate_stems_handler,
)
