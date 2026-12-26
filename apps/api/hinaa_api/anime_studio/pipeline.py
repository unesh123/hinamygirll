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


def _env_local_key_names() -> set[str]:
    """Read key NAMES (never values) defined with non-empty values in `apps/api/.env.local`."""
    names: set[str] = set()
    env_path = Path(__file__).resolve().parents[2] / ".env.local"
    if not env_path.exists():
        return names
    try:
        for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            val = val.strip().strip('"').strip("'")
            if val:
                names.add(key.strip())
    except OSError:
        return names
    return names


def check_image_edit_capability() -> dict[str, Any]:
    """Report honestly which image-editing / I2V / audio keys exist (names only, never values).

    Note: Key presence does NOT guarantee active billing/quota; live probes verify health.
    """
    present = _env_local_key_names()

    def _has(*keys: str) -> bool:
        return any(bool(os.getenv(k)) or (k in present) for k in keys)

    providers = {
        "openai_images": _has("OPENAI_IMAGE_API_KEY", "OPENAI_API_KEY"),
        "gemini_imagen": _has("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "stability_ai": _has("STABILITYAI_API_KEY"),
        "freepik": _has("FREEPIK_API_KEY"),
        "magnific_video": _has("MAGNIFIC_API_KEY"),
        "heygen": _has("HEYGEN_API_KEY"),
        "videokr": _has("VIDEOKR_API_KEY"),
        "fal_ai": _has("FAL_KEY", "FAL_API_KEY"),
        "higgsfield": _has("HIGGSFIELD_API_KEY"),
    }
    configured_names = [k for k, v in providers.items() if v]
    any_configured = bool(configured_names)
    return {
        "image_edit_configured": any_configured,
        "configured_keys": configured_names,
        "providers": providers,
        "note": (
            f"Detected configured key(s) for: {', '.join(configured_names)}. "
            "Presence only confirms configuration (not billing/quota). Live provider health is checked per call."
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
    auto_transcribe: bool = False,
    language: str | None = None,
    whisper_model: str = "tiny",
) -> dict[str, Any]:
    """Render a full vertical 1080x1920 @ 30fps lip-synced anime reel with untouched audio + MD5 receipt."""
    rdir = Path(rig_dir)
    aud_src = Path(audio_source_path)
    out = Path(output_mp4)
    if not aud_src.exists():
        return {"ok": False, "error": f"Audio source not found: {aud_src}"}
    if not shots_spec:
        return {"ok": False, "error": "At least one shot is required in shots_spec."}

    asr_receipt: dict[str, Any] | None = None
    effective_words = list(words or [])
    if not effective_words and auto_transcribe:
        from .asr_and_stems import transcribe_word_timestamps

        asr_receipt = transcribe_word_timestamps(
            aud_src,
            language=language,
            model_size=whisper_model,
            default_speaker=str(shots_spec[0].get("speaker") or "r"),
        )
        if asr_receipt.get("ok"):
            effective_words = asr_receipt.get("words", [])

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
                    words=effective_words,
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
            words=effective_words,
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
        "asr": asr_receipt,
        "ffprobe": probe_rec,
        "shots": shot_receipts,
        "rigs": rig_reports,
        "refs": list_character_refs(refs_dir) if refs_dir else [],
        "capability": check_image_edit_capability(),
    }
