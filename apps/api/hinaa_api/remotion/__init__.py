"""HINAA Phase 4 — Remotion Motion Graphics Studio, SFX Sound Design, and Beat-Synced Director."""

from .director import build_deterministic_remotion_plan, direct_remotion_plan
from .jobs import RemotionJobRecord, RemotionRenderJobManager, remotion_job_service
from .renderer import get_remotion_capabilities, render_remotion_video
from .schema import RemotionEvent, RemotionSfxCue, RemotionShot, RemotionVideoSpec, resample_energy_to_fps
from .sfx import CUE_MAP, ensure_default_sfx_library, list_sfx_catalog, place_sfx, user_sfx_dir

__all__ = [
    "CUE_MAP",
    "RemotionEvent",
    "RemotionJobRecord",
    "RemotionRenderJobManager",
    "RemotionSfxCue",
    "RemotionShot",
    "RemotionVideoSpec",
    "build_deterministic_remotion_plan",
    "direct_remotion_plan",
    "ensure_default_sfx_library",
    "get_remotion_capabilities",
    "list_sfx_catalog",
    "place_sfx",
    "remotion_job_service",
    "render_remotion_video",
    "resample_energy_to_fps",
    "user_sfx_dir",
]
