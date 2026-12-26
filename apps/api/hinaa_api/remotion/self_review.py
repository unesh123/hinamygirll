"""Phase 4 Self-Review, Beat-Sync Critique & Repair Loop for Remotion renders.

Every score, beat-sync error, frame check, and reference-similarity metric is
computed strictly from measured ffprobe/FFmpeg/PIL outputs and the actual spec.
"""

from __future__ import annotations

import asyncio
import copy
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Awaitable, Callable

from PIL import Image, ImageChops, ImageStat

from ..media.extractors import _get_ffmpeg_bin
from .schema import snap_time_to_grid

ReviewEventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]


def _fmt_tc(sec: float) -> str:
    s = max(0.0, float(sec))
    mins = int(s // 60)
    rem = s - mins * 60
    return f"{mins:02d}:{rem:05.2f}"


def _hex_to_rgb(hex_str: str) -> tuple[int, int, int] | None:
    m = re.match(r"^#?([0-9a-fA-F]{6})$", str(hex_str or "").strip())
    if not m:
        return None
    val = m.group(1)
    return int(val[0:2], 16), int(val[2:4], 16), int(val[4:6], 16)


def _rgb_distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def measure_beat_sync(spec: dict[str, Any], music: dict[str, Any] | None) -> dict[str, Any]:
    """Measure how tightly shot cuts land on detected beats/downbeats/drops."""
    shots = spec.get("shots") if isinstance(spec.get("shots"), list) else []
    cuts = [round(float(s["start"]), 3) for s in shots if isinstance(s, dict) and float(s.get("start") or 0.0) > 0.05]
    if not cuts or not music:
        return {"measured": False, "cut_count": len(cuts), "mean_error_ms": None, "max_error_ms": None, "within_120ms_pct": None, "drifted_cuts": []}

    grid = sorted(
        {
            round(float(t), 3)
            for key in ("beat_times_sec", "downbeats_sec", "drop_times_sec")
            for t in (music.get(key) or [])
            if isinstance(t, (int, float))
        }
    )
    if not grid:
        return {"measured": False, "cut_count": len(cuts), "mean_error_ms": None, "max_error_ms": None, "within_120ms_pct": None, "drifted_cuts": []}

    errors_ms: list[float] = []
    drifted: list[dict[str, Any]] = []
    for idx, c in enumerate(cuts):
        nearest = min(grid, key=lambda g: abs(g - c))
        err_ms = round(abs(nearest - c) * 1000.0, 1)
        errors_ms.append(err_ms)
        if err_ms > 120.0:
            drifted.append({"cut_time": c, "nearest_beat": nearest, "error_ms": err_ms, "shot_index": idx + 1})

    within = sum(1 for e in errors_ms if e <= 120.0)
    return {
        "measured": True,
        "cut_count": len(cuts),
        "mean_error_ms": round(sum(errors_ms) / len(errors_ms), 1),
        "max_error_ms": round(max(errors_ms), 1),
        "within_120ms_pct": round((within / len(errors_ms)) * 100.0, 1),
        "drifted_cuts": drifted,
    }


def _sample_qc_frames(mp4_path: Path, duration: float, count: int = 8) -> list[dict[str, Any]]:
    ffmpeg_bin = _get_ffmpeg_bin()
    if duration <= 0.0:
        return []
    n = max(4, min(16, count))
    results: list[dict[str, Any]] = []
    prev_gray: Image.Image | None = None
    with tempfile.TemporaryDirectory(prefix="hina_critique_") as td:
        for i in range(n):
            t = round((i + 0.5) * (duration / n), 3)
            out_jpg = Path(td) / f"f_{i:02d}.jpg"
            subprocess.run(
                [ffmpeg_bin, "-y", "-hide_banner", "-ss", f"{t:.3f}", "-i", str(mp4_path), "-frames:v", "1", "-q:v", "3", str(out_jpg)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=20,
            )
            if not out_jpg.is_file():
                continue
            with Image.open(out_jpg) as im:
                gray = im.convert("L")
                st = ImageStat.Stat(gray)
                motion = None
                if prev_gray is not None and prev_gray.size == gray.size:
                    diff = ImageChops.difference(gray, prev_gray)
                    motion = round(float(ImageStat.Stat(diff).mean[0]), 2)
                prev_gray = gray.copy()
                results.append(
                    {
                        "t": t,
                        "mean_luma": round(float(st.mean[0]), 2),
                        "stddev": round(float(st.stddev[0]), 2),
                        "motion_from_prev": motion,
                    }
                )
    return results


def critique_rendered_video(
    mp4_path: str | Path,
    spec: dict[str, Any],
    *,
    music: dict[str, Any] | None = None,
    reference_style: dict[str, Any] | None = None,
    round_num: int = 1,
) -> dict[str, Any]:
    """Critique a rendered MP4 against its spec, music beatmap, and optional reference style."""
    path = Path(mp4_path)
    issues: list[dict[str, Any]] = []
    score = 100
    checks: list[dict[str, Any]] = []

    if not path.is_file():
        return {
            "round": round_num,
            "score": 0,
            "checks": [{"name": "file_exists", "ok": False, "value": False, "expected": True}],
            "issues": [{"severity": "high", "timecode": "00:00.00", "element": "output_mp4", "fix": "Re-render missing MP4 file."}],
            "beat_sync": {"measured": False},
        }

    ffmpeg_bin = _get_ffmpeg_bin()
    from ..media.video_inspector import _probe_video_metadata
    meta = _probe_video_metadata(str(path), ffmpeg_bin)

    target_w = int(spec.get("width") or 1080)
    target_h = int(spec.get("height") or 1920)
    target_fps = float(spec.get("fps") or 60)
    target_dur = float(spec.get("duration") or 15.0)

    res_ok = int(meta.get("width") or 0) == target_w and int(meta.get("height") or 0) == target_h
    checks.append({"name": "resolution", "ok": res_ok, "value": meta.get("resolution"), "expected": f"{target_w}x{target_h}"})
    if not res_ok:
        score -= 20
        issues.append({"severity": "high", "timecode": "00:00.00", "element": "resolution", "fix": f"Render at {target_w}x{target_h}."})

    fps_ok = abs(float(meta.get("fps") or 0.0) - target_fps) <= 1.0
    checks.append({"name": "fps", "ok": fps_ok, "value": meta.get("fps"), "expected": target_fps})
    if not fps_ok:
        score -= 10
        issues.append({"severity": "medium", "timecode": "00:00.00", "element": "fps", "fix": f"Set fps to {int(target_fps)}."})

    actual_dur = float(meta.get("duration_seconds") or 0.0)
    dur_err = abs(actual_dur - target_dur)
    dur_ok = dur_err <= 0.6
    checks.append({"name": "duration_match", "ok": dur_ok, "value": round(actual_dur, 2), "expected": round(target_dur, 2)})
    if not dur_ok:
        score -= 15
        issues.append({"severity": "high", "timecode": _fmt_tc(actual_dur), "element": "duration", "fix": f"Adjust final shot end to {target_dur:.2f}s."})

    # Frame visibility / legibility / motion evolution
    frames = _sample_qc_frames(path, actual_dur or target_dur, count=8)
    blank_frames = [f for f in frames if f["stddev"] < 2.0]
    low_contrast_frames = [f for f in frames if 2.0 <= f["stddev"] < 14.0]
    vis_ok = len(blank_frames) == 0
    checks.append({"name": "no_blank_frames", "ok": vis_ok, "value": len(blank_frames), "expected": 0})
    if not vis_ok:
        score -= 25
        for bf in blank_frames[:2]:
            issues.append({"severity": "high", "timecode": _fmt_tc(bf["t"]), "element": "frame_visibility", "fix": "Ensure title layer is visible and non-empty at this timestamp."})

    contrast_ok = len(low_contrast_frames) <= max(1, len(frames) // 4)
    checks.append({"name": "text_contrast", "ok": contrast_ok, "value": len(low_contrast_frames), "expected": f"<={max(1, len(frames) // 4)}"})
    if not contrast_ok:
        score -= 10
        issues.append({"severity": "medium", "timecode": _fmt_tc(low_contrast_frames[0]["t"]), "element": "contrast", "fix": "Increase contrast between title ink/accent and background."})

    # Beat sync check
    beat_sync = measure_beat_sync(spec, music)
    if beat_sync["measured"]:
        within_pct = float(beat_sync["within_120ms_pct"])
        beat_ok = within_pct >= 70.0
        checks.append({"name": "beat_sync_120ms", "ok": beat_ok, "value": f"{within_pct}%", "expected": ">=70%"})
        if not beat_ok:
            score -= 15
            first_drift = beat_sync["drifted_cuts"][0]
            issues.append(
                {
                    "severity": "medium",
                    "timecode": _fmt_tc(first_drift["cut_time"]),
                    "element": "beat_sync",
                    "fix": f"Snap drifted cuts to nearest beat/downbeat (avg error {beat_sync['mean_error_ms']}ms).",
                }
            )

    # Reference style check
    if reference_style:
        shots = spec.get("shots") if isinstance(spec.get("shots"), list) else []
        if shots:
            actual_avg = sum(max(0.1, float(s.get("end", 0)) - float(s.get("start", 0))) for s in shots) / len(shots)
            ref_avg = float(reference_style.get("avg_shot_length_sec") or 0.0)
            if ref_avg > 0.2:
                pacing_ratio = abs(actual_avg - ref_avg) / ref_avg
                pacing_ok = pacing_ratio <= 0.55
                checks.append({"name": "reference_pacing", "ok": pacing_ok, "value": round(actual_avg, 2), "expected": round(ref_avg, 2)})
                if not pacing_ok:
                    score -= 10
                    issues.append(
                        {
                            "severity": "low",
                            "timecode": "00:00.00",
                            "element": "reference_pacing",
                            "fix": f"Tune shot pacing closer to reference avg {ref_avg:.2f}s (current {actual_avg:.2f}s).",
                        }
                    )
        ref_grade = str(reference_style.get("suggested_grade") or "")
        spec_grade = str(spec.get("grade") or "")
        if ref_grade and ref_grade != "none" and spec_grade != ref_grade:
            ref_rgb = _hex_to_rgb(str(reference_style.get("suggested_accent") or ""))
            first_accent = None
            for s in shots:
                pr = s.get("props") if isinstance(s, dict) else None
                if isinstance(pr, dict) and (pr.get("accent") or pr.get("color")):
                    first_accent = _hex_to_rgb(str(pr.get("accent") or pr.get("color")))
                    break
            color_close = bool(ref_rgb and first_accent and _rgb_distance(ref_rgb, first_accent) < 110.0)
            checks.append({"name": "reference_palette", "ok": color_close, "value": spec_grade, "expected": ref_grade})
            if not color_close:
                score -= 5
                issues.append(
                    {
                        "severity": "low",
                        "timecode": "00:00.00",
                        "element": "reference_palette",
                        "fix": f"Apply reference grade '{ref_grade}' and accent '{reference_style.get('suggested_accent')}'.",
                    }
                )

    score = max(0, min(100, int(score)))
    return {
        "round": round_num,
        "score": score,
        "passed": score >= 85 and not any(i["severity"] == "high" for i in issues),
        "checks": checks,
        "issues": issues,
        "beat_sync": beat_sync,
        "frame_samples": len(frames),
    }


def repair_spec_from_critique(
    spec: dict[str, Any],
    issues: list[dict[str, Any]],
    *,
    music: dict[str, Any] | None = None,
    reference_style: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Apply deterministic targeted repairs to a Remotion spec based on measured critique issues."""
    repaired = copy.deepcopy(spec)
    actions: list[str] = []
    elements = {str(i.get("element") or "") for i in issues}
    shots = repaired.get("shots") if isinstance(repaired.get("shots"), list) else []
    target_dur = float(repaired.get("duration") or 15.0)

    if "beat_sync" in elements and music and shots:
        grid = sorted(
            {
                round(float(t), 3)
                for key in ("downbeats_sec", "drop_times_sec", "beat_times_sec")
                for t in (music.get(key) or [])
                if isinstance(t, (int, float))
            }
        )
        if grid:
            snapped_count = 0
            for idx in range(1, len(shots)):
                prev_start = float(shots[idx - 1].get("start") or 0.0)
                cur_start = float(shots[idx].get("start") or 0.0)
                new_start = snap_time_to_grid(cur_start, grid, max_snap_delta=0.45, min_t=prev_start + 0.5, max_t=target_dur - 0.5)
                if abs(new_start - cur_start) >= 0.01:
                    shots[idx]["start"] = new_start
                    shots[idx - 1]["end"] = new_start
                    snapped_count += 1
            if snapped_count:
                actions.append(f"Snapped {snapped_count} shot cuts to nearest music beats/downbeats.")

    if "duration" in elements and shots:
        shots[0]["start"] = 0.0
        shots[-1]["end"] = round(target_dur, 3)
        actions.append(f"Adjusted shot timeline to cover exact 0.00..{target_dur:.2f}s duration.")

    if "reference_palette" in elements and reference_style:
        ref_grade = str(reference_style.get("suggested_grade") or "")
        ref_accent = str(reference_style.get("suggested_accent") or "")
        if ref_grade in {"none", "tealOrange", "noir", "neon", "warmFilm"}:
            repaired["grade"] = ref_grade
        if re.match(r"^#[0-9a-fA-F]{6}$", ref_accent):
            for s in shots:
                if isinstance(s.get("props"), dict):
                    if s.get("component") == "AuraTitle":
                        s["props"]["color"] = ref_accent
                    else:
                        s["props"]["accent"] = ref_accent
        actions.append(f"Aligned grade to '{ref_grade}' and accent to '{ref_accent}' from reference.")

    if "contrast" in elements and shots:
        for s in shots:
            if s.get("transitionOut") == "none":
                s["transitionOut"] = "flash"
        actions.append("Added flash transitions to sharpen visual separation across shots.")

    return repaired, actions


async def run_self_review_loop(
    *,
    render_fn: Callable[[dict[str, Any], int], Awaitable[dict[str, Any]]],
    initial_spec: dict[str, Any],
    music: dict[str, Any] | None = None,
    reference_style: dict[str, Any] | None = None,
    max_rounds: int = 2,
    target_score: int = 85,
    on_event: ReviewEventCallback | None = None,
) -> dict[str, Any]:
    """Render -> critique -> repair loop capped at `max_rounds`, emitting real critique/repair events."""
    spec = copy.deepcopy(initial_spec)
    history: list[dict[str, Any]] = []
    repairs: list[dict[str, Any]] = []
    last_render: dict[str, Any] | None = None

    for round_idx in range(1, max(1, max_rounds) + 1):
        last_render = await render_fn(spec, round_idx)
        mp4_path = (
            (last_render.get("receipt") or {}).get("mp4_path")
            if isinstance(last_render.get("receipt"), dict)
            else None
        )
        critique = await asyncio.to_thread(
            critique_rendered_video,
            mp4_path or "",
            spec,
            music=music,
            reference_style=reference_style,
            round_num=round_idx,
        )
        history.append(critique)
        if on_event:
            await on_event("critique.result", critique)
            await on_event("inspect.result", {"checks": critique["checks"]})

        if critique["score"] >= target_score and not any(i["severity"] == "high" for i in critique["issues"]):
            break
        if round_idx >= max_rounds:
            break

        repaired_spec, actions = repair_spec_from_critique(
            spec,
            critique["issues"],
            music=music,
            reference_style=reference_style,
        )
        if not actions:
            break
        repair_evt = {"round": round_idx, "maxRounds": max_rounds, "action": "; ".join(actions)}
        repairs.append(repair_evt)
        if on_event:
            await on_event("repair.round", repair_evt)
        spec = repaired_spec

    return {
        "render": last_render,
        "final_spec": spec,
        "critique_history": history,
        "repair_rounds": repairs,
        "final_score": history[-1]["score"] if history else 0,
        "passed": history[-1]["passed"] if history else False,
    }
