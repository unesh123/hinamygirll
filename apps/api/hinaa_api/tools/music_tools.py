"""HINA One-Brain tools for Phase 3 Music Synthesis, Beat/Drop Analysis, Extraction, and Mastering."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..errors import HinaaError
from ..music.pipeline import (
    analyze_music_track,
    generate_music_track,
    prepare_soundtrack,
)
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class MusicGenerateParams(BaseModel):
    prompt: str = Field("", max_length=2000, description="Mood, genre, energy, or optional BPM description (e.g. '128 BPM dark cyberpunk drive').")
    preset: str = Field("kinetic_pulse", max_length=40, description="DSP preset: kinetic_pulse, melodic_piano, cinematic_strings, cyber_bass, lofi_chill, phonk_drift, minimal_clean.")
    duration_seconds: float = Field(15.0, ge=1.0, le=90.0, description="Track duration in seconds (1..90).")
    bpm: float | None = Field(None, ge=55.0, le=190.0, description="Explicit tempo override in BPM.")
    key: str | None = Field(None, max_length=32, description="Optional musical key such as 'A minor' or 'C major'.")
    seed: int | None = Field(None, description="Deterministic random seed for reproducible variations.")
    output_format: Literal["mp3", "wav"] = Field("mp3", description="Output audio format: mp3 or wav.")
    normalize_lufs: bool = Field(True, description="Apply EBU R128 loudness mastering (-14 LUFS).")
    provider: Literal["auto", "local_dsp", "elevenlabs"] = Field("auto", description="Audio generator: auto/local_dsp (offline DSP) or elevenlabs (requires ELEVENLABS_API_KEY).")
    title: str | None = Field(None, max_length=120, description="Human-readable track title.")
    userId: str = Field("default_user", max_length=120)


class MusicAnalyzeParams(BaseModel):
    asset_id: str | None = Field(None, max_length=120, description="Creative asset_id of an audio or video file.")
    file_path: str | None = Field(None, max_length=500, description="Confined workspace/data path to audio (.mp3/.wav) or video (.mp4/.webm).")
    target_scenes: int = Field(4, ge=1, le=8, description="Number of target edit scenes for suggested beat-locked cut timestamps.")
    extract_video_audio_asset: bool = Field(False, description="If file is a video with audio, also store the extracted WAV as a creative asset.")
    userId: str = Field("default_user", max_length=120)


class MusicPrepareParams(BaseModel):
    music_asset_id: str | None = Field(None, max_length=120, description="Source music creative asset_id.")
    music_path: str | None = Field(None, max_length=500, description="Confined workspace/data path to source music/video.")
    voiceover_asset_id: str | None = Field(None, max_length=120, description="Optional voiceover creative asset_id for auto-ducking.")
    voiceover_path: str | None = Field(None, max_length=500, description="Optional confined workspace/data path to voiceover audio.")
    start_seconds: float = Field(0.0, ge=0.0, le=3600.0, description="Trim start offset in seconds.")
    duration_seconds: float | None = Field(None, ge=0.5, le=90.0, description="Optional target duration in seconds.")
    fade_in_sec: float = Field(0.35, ge=0.0, le=5.0, description="Fade-in duration in seconds.")
    fade_out_sec: float = Field(1.2, ge=0.0, le=8.0, description="Fade-out duration in seconds.")
    music_gain_db: float = Field(0.0, ge=-24.0, le=12.0, description="Music bed gain in dB before ducking/mastering.")
    ducking_db: float = Field(-10.0, ge=-24.0, le=-2.0, description="Sidechain ducking depth when voiceover is present.")
    target_lufs: float = Field(-14.0, ge=-24.0, le=-6.0, description="Target EBU R128 loudness in LUFS.")
    output_format: Literal["mp3", "wav"] = Field("mp3", description="Mastered output format.")
    lyrics: list[str] | None = Field(None, description="Optional ordered lyric lines to align onto beat boundaries.")
    userId: str = Field("default_user", max_length=120)


async def music_generate_track_handler(params: MusicGenerateParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = MusicGenerateParams.model_validate(params)
    res = await generate_music_track(
        prompt=params.prompt,
        preset=params.preset,
        duration_seconds=params.duration_seconds,
        bpm=params.bpm,
        key=params.key,
        seed=params.seed,
        output_format=params.output_format,
        normalize_lufs=params.normalize_lufs,
        provider=params.provider,
        title=params.title,
        user_id=params.userId,
    )
    return {"status": "success", **res}


async def music_analyze_track_handler(params: MusicAnalyzeParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = MusicAnalyzeParams.model_validate(params)
    if not params.asset_id and not params.file_path:
        raise HinaaError("MISSING_MEDIA_SOURCE", "Provide asset_id or file_path.", 400, False)
    res = await asyncio.to_thread(
        analyze_music_track,
        asset_id=params.asset_id,
        file_path=params.file_path,
        target_scenes=params.target_scenes,
        extract_video_audio_asset=params.extract_video_audio_asset,
        user_id=params.userId,
    )
    return {"status": "success", **res}


async def music_prepare_soundtrack_handler(params: MusicPrepareParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = MusicPrepareParams.model_validate(params)
    if not params.music_asset_id and not params.music_path:
        raise HinaaError("MISSING_MUSIC_SOURCE", "Provide music_asset_id or music_path.", 400, False)
    res = await asyncio.to_thread(
        prepare_soundtrack,
        music_asset_id=params.music_asset_id,
        music_path=params.music_path,
        voiceover_asset_id=params.voiceover_asset_id,
        voiceover_path=params.voiceover_path,
        start_seconds=params.start_seconds,
        duration_seconds=params.duration_seconds,
        fade_in_sec=params.fade_in_sec,
        fade_out_sec=params.fade_out_sec,
        music_gain_db=params.music_gain_db,
        ducking_db=params.ducking_db,
        target_lufs=params.target_lufs,
        output_format=params.output_format,
        lyrics=params.lyrics,
        user_id=params.userId,
    )
    return {"status": "success", **res}


registry.register(
    ToolDefinition(
        name="music_generate_track",
        display_name="Music: Generate Mastered Track",
        description="Compose and EBU R128-master (-14 LUFS) a beat-accurate soundtrack (.mp3/.wav) using local DSP synthesis or configured ElevenLabs Sound Generation, returning asset_id, download_url, BPM, beats, drops, and section energy.",
        parameters={
            "prompt": {"type": "string", "description": "Style, mood, or tempo hint (e.g. '128 BPM dark synthwave anime edit')."},
            "preset": {"type": "string", "description": "DSP preset: kinetic_pulse, melodic_piano, cinematic_strings, cyber_bass, lofi_chill, phonk_drift, minimal_clean."},
            "duration_seconds": {"type": "number", "description": "Duration in seconds (1..90)."},
            "bpm": {"type": "number", "description": "Optional explicit tempo in BPM (55..190)."},
            "key": {"type": "string", "description": "Optional musical key (e.g. 'A minor')."},
            "seed": {"type": "integer", "description": "Optional deterministic seed."},
            "output_format": {"type": "string", "description": "mp3 or wav."},
            "normalize_lufs": {"type": "boolean", "description": "Master to -14 LUFS (default true)."},
            "provider": {"type": "string", "description": "auto, local_dsp, or elevenlabs."},
            "title": {"type": "string", "description": "Optional track title."},
        },
        required_parameters=[],
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        timeout_seconds=120,
        is_long_running=True,
        is_concurrency_safe=True,
    ),
    music_generate_track_handler,
)

registry.register(
    ToolDefinition(
        name="music_analyze_track",
        display_name="Music: Analyze Beats, Drops & Loudness",
        description="Analyze an audio file or extract audio from a video to detect BPM, confidence, beat timestamps, downbeats, drops, energy sections, suggested scene cuts, and EBU R128 LUFS loudness.",
        parameters={
            "asset_id": {"type": "string", "description": "Creative asset_id of an audio or video file."},
            "file_path": {"type": "string", "description": "Confined workspace/data path to .mp3/.wav/.mp4."},
            "target_scenes": {"type": "integer", "description": "Suggested scene count for beat-locked cuts (1..8)."},
            "extract_video_audio_asset": {"type": "boolean", "description": "Extract and store WAV asset when source is a video."},
        },
        required_parameters=[],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="media",
        timeout_seconds=90,
    ),
    music_analyze_track_handler,
)

registry.register(
    ToolDefinition(
        name="music_prepare_soundtrack",
        display_name="Music: Trim, Duck & Master Soundtrack",
        description="Trim, fade, sidechain-duck under voiceover, master to -14 LUFS, and optionally beat-align lyrics to produce a video-ready soundtrack asset.",
        parameters={
            "music_asset_id": {"type": "string", "description": "Source music/video creative asset_id."},
            "music_path": {"type": "string", "description": "Confined workspace/data path to source music/video."},
            "voiceover_asset_id": {"type": "string", "description": "Optional voiceover creative asset_id for auto-ducking."},
            "voiceover_path": {"type": "string", "description": "Optional confined voiceover path."},
            "start_seconds": {"type": "number", "description": "Trim start offset in seconds."},
            "duration_seconds": {"type": "number", "description": "Target trim length in seconds."},
            "fade_in_sec": {"type": "number", "description": "Fade-in duration (seconds)."},
            "fade_out_sec": {"type": "number", "description": "Fade-out duration (seconds)."},
            "music_gain_db": {"type": "number", "description": "Music gain in dB."},
            "ducking_db": {"type": "number", "description": "Sidechain ducking depth in dB when voiceover present."},
            "target_lufs": {"type": "number", "description": "Target loudness in LUFS (default -14)."},
            "output_format": {"type": "string", "description": "mp3 or wav."},
            "lyrics": {"type": "array", "description": "Optional lyric lines for beat-aligned timing metadata."},
        },
        required_parameters=[],
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        timeout_seconds=120,
        is_long_running=True,
        is_concurrency_safe=True,
    ),
    music_prepare_soundtrack_handler,
)
