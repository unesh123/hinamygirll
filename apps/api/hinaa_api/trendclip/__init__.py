"""Native Hina TrendClip Studio Package (Phases 59-92).

Observable YouTube discovery, safe yt-dlp source retention with ephemeral
Chrome session pass-through, offline transcription, explainable moment scoring,
direct FFmpeg batch slicing (16:9 1080p & 9:16 vertical Shorts), and clip
catalog packaging (`CLIPS_INDEX.md` & `clips_manifest.json`).
"""
from __future__ import annotations

from .discovery import TrendCandidate, discover_youtube_trends, trendclip_doctor
from .downloader import download_source_video
from .moments import ClipMoment, score_and_select_moments
from .packager import package_clip_folder
from .slicer import BatchSliceConfig, SlicedClipResult, slice_clips_batch
from .transcriber import TranscriptSegment, transcribe_media

__all__ = [
    "BatchSliceConfig",
    "ClipMoment",
    "SlicedClipResult",
    "TranscriptSegment",
    "TrendCandidate",
    "discover_youtube_trends",
    "download_source_video",
    "package_clip_folder",
    "score_and_select_moments",
    "slice_clips_batch",
    "transcribe_media",
    "trendclip_doctor",
]
