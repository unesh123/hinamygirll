"""End-to-end Anime Lip-Sync Studio pipeline orchestrator.

Combines:
  - Character consistency & 3-state face rig validation (`_cl`, `_op`, `_bl`)
  - Honest image-editing capability reporting (never silently fakes new art)
  - Phoneme + RMS loudness lip-sync talking shot rendering
  - Exact 1080x1920 @ 30fps vertical layout with Mukta-Bold Devanagari captions
  - Untouched original audio stream-copy mux (`-c copy`) + verified MD5 receipt
  - ffprobe receipt verification
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .audio_pipeline import mux_original_audio_with_md5_check
from .compositor import compose_vertical_reel
from .face_rig import list_character_refs, prepare_rig, validate_rig_slots
from .lipsync import render_talking_shot


def check_image_edit_capability() -> dict[str, Any]:
    """Report honestly whether an external image-editing / I2V key is configured."""
    image_edit_keys = {
        "openai_images": bool(os.getenv("OPENAI_API_KEY")),
        "gemini_imagen": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
        "fal_ai": bool(os.getenv("FAL_KEY") or os.getenv("FAL_API_KEY")),
        "higgsfield": bool(os.getenv("HIGGSFIELD_API_KEY")),
    }
    any_configured = any(image_edit_keys.values())
    return {
        "image_edit_configured": any_configured,
        "providers": image_edit_keys,
        "note": (
            "Image-edit / I2V keys detected. New character-consistent 3-state rigs can be requested via configured providers."
            if any_configured
            else (
                "No image-editing or I2V API key is configured in backend env. "
                "Existing 3-state face rigs (_cl/_op/_bl) and reference clips render cleanly with full lip-sync "
                "and untouched audio; brand-new character artwork cannot be generated until an image-edit key is added."
            )
        ),
    }


def _ffprobe_receipt(video_path: str | Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe") or "ffprobe"
    proc = subprocess.run(
        [
            ffprobe,
            "-v", "error",
            "-show_entries", "format=duration,size,bit_rate:stream=index,codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels",
            "-of", "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout).strip()}
    try:
        return {"ok": True, **json.loads(proc.stdout)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def render_anime_lipsync_video(
    *,
    rig_dir: str | Path,
    audio_source_path: str | Path,
    shots_spec: list[dict[str, Any]],
    words: list[list[Any] | tuple[Any, ...]],
    duration_sec: float,
    output_mp4: str | Path,
    refs_dir: str | Path | None = None,
    title: str | None = None,
    ring_times: list[float] | None = None,
    shake_times: list[float] | None = None,
    heart_time: float | None = None,
    petals_enabled: bool = True,
    fps: int = 30,
) -> dict[str, Any]:
    """Render a full vertical 1080x1920 @ 30fps lip-synced anime reel with untouched audio + MD5 receipt."""
    rdir = Path(rig_dir)
    aud_src = Path(audio_source_path)
    out = Path(output_mp4)
    if not aud_src.exists():
        return {"ok": False, "error": f"Audio source not found: {aud_src}"}
    if not shots_spec:
        return {"ok": False, "error": "At least one shot is required in shots_spec."}

    # Validate all talking rigs upfront
    rig_cache: dict[str, dict[str, Any]] = {}
    rig_reports: list[dict[str, Any]] = []
    for sh in shots_spec:
        kind = str(sh.get("kind") or ("talk" if sh.get("face_id") else "clip"))
        if kind == "talk":
            fid = str(sh["face_id"])
            slot_check = validate_rig_slots(rdir, fid)
            rig_reports.append(slot_check)
            if not slot_check["has_closed"]:
                return {
                    "ok": False,
                    "error": f"Missing required closed-mouth base '{fid}_cl' in {rdir}",
                    "rig_report": slot_check,
                    "capability": check_image_edit_capability(),
                }
            if fid not in rig_cache:
                rig_cache[fid] = prepare_rig(
                    rdir,
                    fid,
                    is_radha_style=sh.get("is_radha_style"),
                )

    with tempfile.TemporaryDirectory(prefix="hina_anime_") as tmp:
        tmp_dir = Path(tmp)
        rendered_shots: list[dict[str, Any]] = []
        shot_receipts: list[dict[str, Any]] = []

        for idx, sh in enumerate(shots_spec):
            start = float(sh["start"])
            end = float(sh.get("end", duration_sec))
            kind = str(sh.get("kind") or ("talk" if sh.get("face_id") else "clip"))

            if kind == "talk":
                fid = str(sh["face_id"])
                speaker = str(sh.get("speaker") or ("r" if "r" in fid else "k"))
                shot_mp4 = tmp_dir / f"t{idx}_{fid}.mp4"
                rec = render_talking_shot(
                    rig=rig_cache[fid],
                    words=words,
                    speaker=speaker,
                    start_sec=start,
                    end_sec=min(duration_sec, end + (0.12 if idx + 1 < len(shots_spec) else 0.0)),
                    total_duration_sec=duration_sec,
                    audio_path=aud_src,
                    out_mp4=shot_mp4,
                    shout=float(sh.get("shout", 0.88)),
                    wild=float(sh.get("wild", 1.0)),
                    fps=fps,
                    seed=idx * 7 + len(fid),
                )
                rendered_shots.append({"video_path": str(shot_mp4), "start": start, "end": end})
                shot_receipts.append({"index": idx, "kind": "talk", "face_id": fid, "frames": rec["frames"]})
            else:
                clip_path = Path(str(sh["clip_path"]))
                if not clip_path.exists():
                    return {"ok": False, "error": f"Clip shot not found: {clip_path}"}
                rendered_shots.append({"video_path": str(clip_path), "start": start, "end": end})
                shot_receipts.append({"index": idx, "kind": "clip", "clip_path": str(clip_path)})

        silent_mp4 = tmp_dir / "composed_silent.mp4"
        comp_rec = compose_vertical_reel(
            shots=rendered_shots,
            words=words,
            duration_sec=duration_sec,
            out_video_only_mp4=silent_mp4,
            fps=fps,
            title=title,
            ring_times=ring_times,
            shake_times=shake_times,
            heart_time=heart_time,
            petals_enabled=petals_enabled,
        )

        mux_rec = mux_original_audio_with_md5_check(
            video_path=silent_mp4,
            audio_source_path=aud_src,
            output_path=out,
        )
        probe_rec = _ffprobe_receipt(out) if out.exists() else {"ok": False}

    return {
        "ok": bool(mux_rec.get("ok") and probe_rec.get("ok")),
        "output_path": str(out),
        "composition": comp_rec,
        "audio_mux": mux_rec,
        "audio_md5_match": mux_rec.get("audio_md5_match", False),
        "ffprobe": probe_rec,
        "shots": shot_receipts,
        "rigs": rig_reports,
        "refs": list_character_refs(refs_dir) if refs_dir else [],
        "capability": check_image_edit_capability(),
    }
