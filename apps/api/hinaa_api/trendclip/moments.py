"""Explainable Highlight & Moment Scoring Engine (Phases 75-79)."""
from __future__ import annotations

import logging
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..tools.workspace_coding_tools import _sanitized_command_env
from .discovery import _ffmpeg_executable
from .transcriber import probe_media_duration

logger = logging.getLogger("hinaa.trendclip.moments")

_HOOK_KEYWORDS = (
    "watch",
    "wait",
    "crazy",
    "insane",
    "bro",
    "no way",
    "domain",
    "hollow",
    "infinite",
    "chase",
    "police",
    "trust",
    "stop",
    "secret",
    "final",
    "best",
    "epic",
    "what",
    "look",
)


@dataclass
class ClipMoment:
    index: int
    start_s: float
    end_s: float
    duration_s: float
    score: float
    title: str
    transcript_excerpt: str
    score_breakdown: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_scene_cut_timestamps(media_path: Path, threshold: float = 0.35) -> list[float]:
    """Detect visual scene transitions via FFmpeg scene-score filter (best-effort)."""
    ffmpeg = _ffmpeg_executable()
    if not ffmpeg or not media_path.is_file():
        return []
    try:
        proc = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-i",
                str(media_path),
                "-vf",
                f"select='gt(scene,{threshold})',showinfo",
                "-f",
                "null",
                "-",
            ],
            env=_sanitized_command_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            shell=False,
        )
        cuts: list[float] = []
        for ln in (proc.stderr or "").splitlines():
            if "pts_time:" in ln:
                try:
                    ts = float(ln.split("pts_time:")[-1].strip().split()[0])
                    cuts.append(round(ts, 2))
                except Exception:
                    continue
        return cuts
    except Exception:
        return []


def score_and_select_moments(
    media_path: Path,
    *,
    segments: list[dict[str, Any]] | None = None,
    clip_duration_s: float = 20.0,
    target_clips: int = 12,
    duration_seconds: float | None = None,
    min_gap_s: float = 2.0,
) -> list[ClipMoment]:
    """Select high-energy non-overlapping clip windows with explainable score breakdowns."""
    dur = float(duration_seconds) if duration_seconds and duration_seconds > 0 else probe_media_duration(media_path)
    if dur <= 1.0:
        return []

    win = max(5.0, min(float(clip_duration_s), dur))
    desired = max(1, int(target_clips))
    segs = segments or []
    cuts = detect_scene_cut_timestamps(media_path)

    # Candidate window starts at bounded stride so long videos stay fast yet cover everything
    max_possible = max(1, int(dur // max(win * 0.5, 4.0)))
    stride = max(2.0, min(win, dur / max(desired * 2, min(max_possible, 60))))
    starts: list[float] = []
    pos = 0.0
    while pos + win <= dur + 0.01:
        starts.append(round(min(pos, max(0.0, dur - win)), 2))
        pos += stride
    if not starts:
        starts = [0.0]

    scored_candidates: list[dict[str, Any]] = []
    for s_t in starts:
        e_t = round(min(dur, s_t + win), 2)
        overlapping = [
            seg
            for seg in segs
            if float(seg.get("end_s", 0)) > s_t and float(seg.get("start_s", 0)) < e_t
        ]
        excerpt = " ".join(str(seg.get("text", "")).strip() for seg in overlapping)[:220].strip()
        lower_txt = excerpt.lower()
        hook_hits = sum(1 for kw in _HOOK_KEYWORDS if kw in lower_txt) + lower_txt.count("!") + lower_txt.count("?")
        hook_score = round(min(35.0, hook_hits * 7.5), 2)

        avg_wps = (
            sum(float(seg.get("words_per_sec", 0.0)) for seg in overlapping) / max(1, len(overlapping))
            if overlapping
            else 0.0
        )
        speech_score = round(min(25.0, avg_wps * 7.0 + len(overlapping) * 2.0), 2)

        cut_count = sum(1 for ct in cuts if s_t <= ct <= e_t)
        visual_score = round(min(25.0, cut_count * 4.5), 2)

        pacing_bonus = 15.0 if 0.05 * dur <= s_t <= 0.90 * dur else 8.0
        total = round(hook_score + speech_score + visual_score + pacing_bonus, 2)

        title_hint = excerpt.split(".")[0][:52].strip() if excerpt else f"Highlight {int(s_t)}s-{int(e_t)}s"
        scored_candidates.append(
            {
                "start_s": s_t,
                "end_s": e_t,
                "duration_s": round(e_t - s_t, 2),
                "score": total,
                "title": title_hint,
                "transcript_excerpt": excerpt or f"Window {s_t:.1f}s to {e_t:.1f}s",
                "score_breakdown": {
                    "hook_score": hook_score,
                    "speech_density_score": speech_score,
                    "visual_cuts_in_window": cut_count,
                    "visual_motion_score": visual_score,
                    "pacing_bonus": pacing_bonus,
                    "total": total,
                },
            }
        )

    # Greedy non-overlapping top-score selection, falling back cleanly if video is short
    scored_candidates.sort(key=lambda c: c["score"], reverse=True)
    selected: list[dict[str, Any]] = []
    for cand in scored_candidates:
        if any(
            not (cand["end_s"] + min_gap_s <= ex["start_s"] or cand["start_s"] >= ex["end_s"] + min_gap_s)
            for ex in selected
        ):
            continue
        selected.append(cand)
        if len(selected) >= desired:
            break

    # If tight non-overlap yields fewer than requested, fill remaining sequential slots
    if len(selected) < desired and dur >= win:
        step = max(2.0, (dur - win) / max(1, desired - 1)) if desired > 1 else win
        idx_seq = 0
        while len(selected) < desired and idx_seq < desired * 3:
            s_seq = round(min(dur - win, idx_seq * step), 2)
            e_seq = round(s_seq + win, 2)
            if not any(abs(ex["start_s"] - s_seq) < 1.5 for ex in selected):
                selected.append(
                    {
                        "start_s": s_seq,
                        "end_s": e_seq,
                        "duration_s": round(e_seq - s_seq, 2),
                        "score": 50.0,
                        "title": f"Sequence Segment {len(selected) + 1}",
                        "transcript_excerpt": f"Segment {s_seq:.1f}s to {e_seq:.1f}s",
                        "score_breakdown": {
                            "hook_score": 0.0,
                            "speech_density_score": 0.0,
                            "visual_cuts_in_window": 0,
                            "visual_motion_score": 0.0,
                            "pacing_bonus": 50.0,
                            "total": 50.0,
                        },
                    }
                )
            idx_seq += 1

    selected.sort(key=lambda c: c["start_s"])
    return [
        ClipMoment(
            index=i + 1,
            start_s=c["start_s"],
            end_s=c["end_s"],
            duration_s=c["duration_s"],
            score=c["score"],
            title=c["title"],
            transcript_excerpt=c["transcript_excerpt"],
            score_breakdown=c["score_breakdown"],
        )
        for i, c in enumerate(selected)
    ]
