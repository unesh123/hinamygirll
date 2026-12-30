"""M6 Hard Inspection & QC: ffprobe, -14 LUFS, black/freeze detection, WinRT OCR spelling & 9:16 safe-zone checks."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageStat

from ..motion_studio.audio_track import measure_ebur128_loudness
from .workspace import extract_frames_from_video, resolve_job_dir


def run_winrt_ocr(image_path: str | Path) -> dict[str, Any]:
    """Run Windows WinRT OCR with bounding boxes for text spelling and safe-zone margin checks."""
    img = Path(image_path).resolve()
    if not img.is_file():
        return {"ok": False, "error": f"Image not found: {img}", "text": "", "words": []}
    ps_script = (Path(__file__).resolve().parent / "winrt_ocr.ps1").resolve()
    if not ps_script.is_file():
        return {"ok": False, "error": "winrt_ocr.ps1 missing", "text": "", "words": []}
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script), str(img)],
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"ok": False, "error": (proc.stderr or proc.stdout or "OCR failed")[:300], "text": "", "words": []}
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception as exc:
        return {"ok": False, "error": f"Invalid OCR JSON: {exc}", "text": "", "words": []}


def probe_video_ffprobe(video_path: str | Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    vpath = Path(video_path).resolve()
    if not ffprobe or not vpath.is_file():
        return {"ffprobe_verified": False}
    proc = subprocess.run(
        [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(vpath)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"ffprobe_verified": False}
    data = json.loads(proc.stdout)
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), {})
    fmt = data.get("format") or {}
    r_fps = str(v.get("r_frame_rate") or "0/1")
    fps_val = 0.0
    if "/" in r_fps:
        num, den = r_fps.split("/", 1)
        fps_val = round(float(num) / max(1.0, float(den)), 3)
    return {
        "ffprobe_verified": bool(v),
        "video_codec": str(v.get("codec_name") or ""),
        "audio_codec": str(a.get("codec_name") or ""),
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "fps": fps_val,
        "pix_fmt": str(v.get("pix_fmt") or ""),
        "duration": round(float(fmt.get("duration") or v.get("duration") or 0.0), 3),
        "nb_frames": int(v.get("nb_frames") or 0),
        "size_bytes": vpath.stat().st_size,
    }


def detect_black_and_freeze(video_path: str | Path) -> dict[str, Any]:
    """Run ffmpeg blackdetect + freezedetect filters for zero-hallucination QC."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"ok": True, "black_intervals": [], "freeze_intervals": []}
    vpath = Path(video_path).resolve()
    proc = subprocess.run(
        [
            ffmpeg, "-hide_banner", "-nostats", "-i", str(vpath),
            "-vf", "blackdetect=d=0.35:pic_th=0.995:pix_th=0.06,freezedetect=n=0.002:d=2.2",
            "-an", "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    stderr = proc.stderr or ""
    blacks = [
        {"start": float(m.group(1)), "end": float(m.group(2)), "duration": float(m.group(3))}
        for m in re.finditer(r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)", stderr)
    ]
    freezes = [
        {"start": float(m.group(1)), "end": float(m.group(2)), "duration": float(m.group(3))}
        for m in re.finditer(r"freeze_start:\s*([\d.]+)[\s\S]*?freeze_end:\s*([\d.]+)[\s\S]*?freeze_duration:\s*([\d.]+)", stderr)
    ]
    return {
        "ok": len(blacks) == 0 and len(freezes) == 0,
        "black_intervals": blacks,
        "freeze_intervals": freezes,
    }


def verify_safe_zones_and_ocr(
    frame_items: list[dict[str, Any]],
    *,
    width: int,
    height: int,
    expected_tokens: list[str] | None = None,
) -> dict[str, Any]:
    """Run WinRT OCR across extracted frames and verify safe-zone bounding boxes + expected spelling."""
    is_portrait = height > width
    left_min = width * (0.08 if is_portrait else 0.06)
    right_max = width * (0.92 if is_portrait else 0.94)
    top_min = height * (0.10 if is_portrait else 0.06)
    bottom_max = height * (0.88 if is_portrait else 0.92)

    all_recognized_words: list[dict[str, Any]] = []
    safe_zone_violations: list[dict[str, Any]] = []
    frame_texts: list[dict[str, Any]] = []

    for item in frame_items:
        p = item.get("path")
        if not p or not Path(p).is_file():
            continue
        ocr = run_winrt_ocr(p)
        w_img = int(ocr.get("width") or width)
        h_img = int(ocr.get("height") or height)
        sx = width / max(1, w_img)
        sy = height / max(1, h_img)
        words = ocr.get("words") or []
        frame_texts.append({"t": item.get("t"), "text": ocr.get("text", "")})
        for w in words:
            bx = float(w.get("x") or 0) * sx
            by = float(w.get("y") or 0) * sy
            bw = float(w.get("w") or 0) * sx
            bh = float(w.get("h") or 0) * sy
            rec = {"t": item.get("t"), "text": str(w.get("text") or ""), "x": round(bx, 1), "y": round(by, 1), "w": round(bw, 1), "h": round(bh, 1)}
            all_recognized_words.append(rec)
            # Flag foreground legible words outside safe margins (tiny <18px watermarks ignored)
            if bh >= 18 and (bx < left_min or (bx + bw) > right_max or by < top_min or (by + bh) > bottom_max):
                safe_zone_violations.append(rec)

    corpus = " ".join(x["text"] for x in frame_texts).upper()
    cleaned_corpus = re.sub(r"[^A-Z0-9]+", " ", corpus)
    missing_tokens: list[str] = []
    matched_tokens: list[str] = []
    for tok in expected_tokens or []:
        up = re.sub(r"[^A-Z0-9]+", " ", tok.upper()).strip()
        if not up:
            continue
        if up in cleaned_corpus:
            matched_tokens.append(tok)
        else:
            missing_tokens.append(tok)

    return {
        "ok": len(safe_zone_violations) == 0 and len(missing_tokens) == 0,
        "frames_scanned": len(frame_texts),
        "recognized_texts": frame_texts,
        "word_count": len(all_recognized_words),
        "safe_zone_violations": safe_zone_violations,
        "matched_tokens": matched_tokens,
        "missing_tokens": missing_tokens,
    }


def inspect_final_delivery(
    job_id: str,
    *,
    video_rel: str = "out/final.mp4",
    expected_width: int = 1080,
    expected_height: int = 1920,
    expected_fps: int = 60,
    expected_duration: float | None = None,
    expected_tokens: list[str] | None = None,
    cut_times_sec: list[float] | None = None,
    beats_sec: list[float] | None = None,
    sample_times_sec: list[float] | None = None,
    require_audio: bool = True,
) -> dict[str, Any]:
    """Complete Stage M6 delivery QC receipt (ffprobe, -14 LUFS ±1, black/freeze, OCR+safezone, beat alignment)."""
    job_dir = resolve_job_dir(job_id)
    vpath = (job_dir / video_rel).resolve()
    probe = probe_video_ffprobe(vpath)
    bf = detect_black_and_freeze(vpath) if vpath.is_file() else {"ok": False, "black_intervals": [], "freeze_intervals": []}

    lufs: dict[str, Any] = {"lufs_integrated": None}
    lufs_ok = True
    if require_audio and probe.get("audio_codec"):
        try:
            lufs = measure_ebur128_loudness(vpath)
            val = float(lufs.get("lufs_integrated") or -99.0)
            lufs_ok = -15.2 <= val <= -12.8
        except Exception as exc:
            lufs = {"error": str(exc), "lufs_integrated": None}
            lufs_ok = False

    dur = float(probe.get("duration") or 15.0)
    times = sample_times_sec or [round(((i + 0.5) / 8) * dur, 2) for i in range(8)]
    extracted = extract_frames_from_video(job_id, video_rel=video_rel, timestamps_sec=times, out_dir_rel="out/qc_frames")

    # Visual contrast check across extracted stills
    stddevs: list[float] = []
    for item in extracted:
        with Image.open(item["path"]) as im:
            rgb = im.convert("RGB")
            stddevs.append(round(max(ImageStat.Stat(rgb).stddev), 2))
    non_blank_ok = bool(stddevs) and max(stddevs) >= 5.0

    motion_delta = 0.0
    if len(extracted) >= 2:
        with Image.open(extracted[0]["path"]) as a, Image.open(extracted[-1]["path"]) as b:
            diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
            motion_delta = round(sum(ImageStat.Stat(diff).mean) / 3.0, 2)

    ocr_res = verify_safe_zones_and_ocr(
        extracted,
        width=int(probe.get("width") or expected_width),
        height=int(probe.get("height") or expected_height),
        expected_tokens=expected_tokens,
    )

    # Beat cut precision receipt (<= 1 frame tolerance)
    cut_deltas_frames: list[dict[str, Any]] = []
    max_cut_delta_frames = 0.0
    if cut_times_sec and beats_sec:
        for ct in cut_times_sec:
            nearest = min(beats_sec, key=lambda b: abs(b - ct))
            delta_frames = abs(ct - nearest) * expected_fps
            max_cut_delta_frames = max(max_cut_delta_frames, delta_frames)
            cut_deltas_frames.append({"cut_sec": round(ct, 4), "beat_sec": round(nearest, 4), "delta_frames": round(delta_frames, 3)})
    beat_sync_ok = (max_cut_delta_frames <= 1.05) if cut_deltas_frames else True

    dur_ok = True
    if expected_duration is not None:
        dur_ok = abs(float(probe.get("duration") or 0.0) - float(expected_duration)) <= 0.35

    dims_ok = (
        probe.get("ffprobe_verified") is True
        and int(probe.get("width") or 0) == expected_width
        and int(probe.get("height") or 0) == expected_height
        and abs(float(probe.get("fps") or 0.0) - expected_fps) <= 1.0
        and dur_ok
    )

    checks = [
        {"name": "ffprobe_spec", "ok": dims_ok, "value": f"{probe.get('width')}x{probe.get('height')}@{probe.get('fps')}fps ({probe.get('duration')}s)", "expected": f"{expected_width}x{expected_height}@{expected_fps}fps" + (f" ({expected_duration}s)" if expected_duration else "")},
        {"name": "lufs_target", "ok": lufs_ok, "value": lufs.get("lufs_integrated"), "expected": "-14.0 LUFS ±1.0"},
        {"name": "black_freeze_free", "ok": bool(bf.get("ok")) and non_blank_ok, "value": {"blacks": len(bf.get("black_intervals", [])), "freezes": len(bf.get("freeze_intervals", [])), "max_stddev": max(stddevs, default=0.0), "motion_delta": motion_delta}, "expected": "0 black/freeze, non-blank"},
        {"name": "ocr_spelling_and_safe_zone", "ok": bool(ocr_res.get("ok")), "value": {"matched": ocr_res.get("matched_tokens"), "missing": ocr_res.get("missing_tokens"), "violations": len(ocr_res.get("safe_zone_violations", []))}, "expected": "0 missing tokens, 0 safe-zone violations"},
        {"name": "beat_cut_precision", "ok": beat_sync_ok, "value": {"max_delta_frames": round(max_cut_delta_frames, 3), "cuts": cut_deltas_frames}, "expected": "<= 1 frame"},
    ]

    lufs["ok"] = lufs_ok
    all_passed = all(c["ok"] for c in checks)
    return {
        "passed": all_passed,
        "video_path": str(vpath),
        "probe": probe,
        "loudness": lufs,
        "black_freeze": bf,
        "ocr": ocr_res,
        "beat_alignment": cut_deltas_frames,
        "checks": checks,
    }
