"""HINAA Phase 3 — Music & Beat Synthesis, Analysis, Extraction, and Mastering Pipeline."""

from .pipeline import (
    MUSIC_PRESETS,
    MusicPresetSpec,
    analyze_music_track,
    extract_audio_from_media,
    generate_music_track,
    get_beatmap_for_asset,
    get_music_capabilities,
    list_music_tracks,
    prepare_soundtrack,
    resolve_preset_for_prompt,
    synthesize_music_pcm,
)

__all__ = [
    "MUSIC_PRESETS",
    "MusicPresetSpec",
    "analyze_music_track",
    "extract_audio_from_media",
    "generate_music_track",
    "get_beatmap_for_asset",
    "get_music_capabilities",
    "list_music_tracks",
    "prepare_soundtrack",
    "resolve_preset_for_prompt",
    "synthesize_music_pcm",
]
