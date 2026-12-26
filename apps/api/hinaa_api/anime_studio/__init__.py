"""Anime Studio: 3-state face-rig lip-sync, vertical 1080x1920 compositor & untouched audio pipeline.

Integrated from the Radha-Krishna handoff production specification so HINA executes
character-consistent, Devanagari/English lip-synced 2D anime reels with bit-identical
original audio (`-c copy` + verified MD5 receipt).
"""

from .asr_and_stems import (
    asr_and_stems_status,
    separate_vocal_stem,
    transcribe_word_timestamps,
)
from .audio_pipeline import (
    audio_stream_md5,
    download_media_audio,
    extract_audio_stream,
    mux_original_audio_with_md5_check,
)
from .compositor import DEFAULT_FONT_PATH, compose_vertical_reel, group_caption_words
from .face_rig import (
    list_character_refs,
    prepare_rig,
    render_rig_frame,
    validate_rig_slots,
)
from .lipsync import (
    build_mouth_track,
    compute_rms_envelope,
    phoneme_units,
    render_talking_shot,
)
from .pipeline import (
    check_image_edit_capability,
    render_anime_lipsync_video,
)

__all__ = [
    "DEFAULT_FONT_PATH",
    "asr_and_stems_status",
    "audio_stream_md5",
    "build_mouth_track",
    "check_image_edit_capability",
    "compose_vertical_reel",
    "compute_rms_envelope",
    "download_media_audio",
    "extract_audio_stream",
    "group_caption_words",
    "list_character_refs",
    "mux_original_audio_with_md5_check",
    "phoneme_units",
    "prepare_rig",
    "render_anime_lipsync_video",
    "render_rig_frame",
    "render_talking_shot",
    "separate_vocal_stem",
    "transcribe_word_timestamps",
    "validate_rig_slots",
]
