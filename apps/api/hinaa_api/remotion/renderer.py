"""Phase 4 Remotion Studio Runner: stages media into apps/remotion/public, executes render.mjs, runs FFmpeg finalize + QC + creative asset storage."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

from ..creative import CreativeOperation, creative_asset_manager
from ..errors import HinaaError
from ..motion_studio.audio_track import measure_ebur128_loudness
from ..motion_studio.qc import evaluate_rendered_frames
from ..motion_studio.reporting import build_render_receipt, summarize_receipt
from ..music.pipeline import (
    analyze_music_track,
    generate_music_track,
    resolve_confined_media_path,
    resolve_media_asset_path,
)
from ..runtime_paths import project_root
from .director import direct_remotion_plan
from .schema import RemotionVideoSpec, resample_energy_to_fps
from .sfx import list_sfx_catalog, place_sfx

ProgressCallback = Callable[[str, float, str], Awaitable[None]]


def remotion_app_dir() -> Path:
    return (project_root() / "apps" / "remotion").resolve()


def _find_chromium_executable() -> str | None:
    env_path = os.environ.get("REMOTION_BROWSER_EXECUTABLE", "").strip()
    if env_path and Path(env_path).is_file():
        return env_path
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            p = pw.chromium.executable_path
            if p and Path(p).is_file():
                return p
    except Exception:
        pass
    for fallback in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ):
        if Path(fallback).is_file():
            return fallback
    return None


def get_remotion_capabilities() -> dict[str, Any]:
    app_dir = remotion_app_dir()
    node_bin = shutil.which("node")
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    renderer_pkg = (app_dir / "node_modules" / "@remotion" / "renderer").is_dir()
    bundler_pkg = (app_dir / "node_modules" / "@remotion" / "bundler").is_dir()
    render_script = (app_dir / "render.mjs").is_file()
    browser_bin = _find_chromium_executable()
    sfx = list_sfx_catalog()
    ready = bool(node_bin and ffmpeg_bin and ffprobe_bin and renderer_pkg and bundler_pkg and render_script and browser_bin)

    return {
        "available": ready,
        "engine": "remotion_studio_v4",
        "remotion_dir": str(app_dir),
        "node_available": bool(node_bin),
        "remotion_installed": bool(renderer_pkg and bundler_pkg and render_script),
        "browser_available": bool(browser_bin),
        "ffmpeg_available": bool(ffmpeg_bin),
        "ffprobe_available": bool(ffprobe_bin),
        "components": [
            "KatanaSlice",
            "KineticWords",
            "AuraTitle",
            "SpeedLinesHit",
            "ImageKenBurns",
            "VideoLayer",
            "BlenderSequence",
        ],
        "grades": ["none", "tealOrange", "noir", "neon", "warmFilm"],
        "transitions": ["none", "flash", "lightLeak", "zoomThrough"],
        "codecs": ["h264", "h265", "prores"],
        "sfx_catalog": sfx,
        "limits": {"max_duration_s": 120.0, "fps_options": [24, 30, 60]},
    }


def _probe_video(mp4_path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise HinaaError("FFPROBE_MISSING", "ffprobe is required to verify rendered video.", 500, True)
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4_path)],
        capture_output=True, text=True, timeout=30,
    )
    if proc.returncode != 0:
        raise HinaaError("RENDER_QC_FAILED", f"ffprobe failed: {proc.stderr[-300:]}", 502, True)
    parsed = json.loads(proc.stdout or "{}")
    streams = parsed.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v_stream:
        raise HinaaError("RENDER_QC_FAILED", "Output file contains no video stream.", 502, True)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = parsed.get("format") or {}
    r_fps = str(v_stream.get("r_frame_rate") or "30/1")
    num, _, den = r_fps.partition("/")
    fps_val = float(num) / max(1.0, float(den or 1.0))
    return {
        "width": int(v_stream.get("width") or 0),
        "height": int(v_stream.get("height") or 0),
        "fps": round(fps_val, 2),
        "video_codec": str(v_stream.get("codec_name") or "h264"),
        "duration_sec": round(float(fmt.get("duration") or 0.0), 3),
        "size_bytes": mp4_path.stat().st_size,
        "audio_codec": str(a_stream.get("codec_name")) if a_stream else None,
        "audio_channels": int(a_stream.get("channels") or 0) if a_stream else 0,
        "audio_sample_rate_hz": int(a_stream.get("sample_rate") or 0) if a_stream else 0,
        "ffprobe_output": parsed,
    }


def _run_frame_qc_and_storyboard(mp4_path: Path, duration_s: float) -> tuple[dict[str, Any], str | None]:
    """Extract evenly spaced JPEG keyframes cleanly for Non-Black-Frame QC and vision storyboard."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise HinaaError("FFMPEG_MISSING", "FFmpeg is required for motion QC.", 500, True)
    from PIL import Image

    with tempfile.TemporaryDirectory(prefix="hina_remotion_qc_") as td:
        frames_dir = Path(td)
        count = 6
        for idx in range(count):
            ts = max(0.05, min(max(0.1, duration_s - 0.08), duration_s * ((idx + 0.5) / count)))
            out_jpg = frames_dir / f"frame_{idx:05d}.jpg"
            subprocess.run(
                [ffmpeg, "-y", "-ss", f"{ts:.3f}", "-i", str(mp4_path), "-frames:v", "1", "-q:v", "3", str(out_jpg)],
                capture_output=True, text=True, timeout=30,
            )
        qc_stats = evaluate_rendered_frames(frames_dir, count)

        storyboard_path = None
        try:
            previews_dir = project_root() / ".hina" / "previews"
            previews_dir.mkdir(parents=True, exist_ok=True)
            tiles: list[Image.Image] = []
            tw, th = 420, 260
            for idx in (0, 2, 3, 5):
                fp = frames_dir / f"frame_{idx:05d}.jpg"
                if fp.is_file():
                    with Image.open(fp) as im:
                        rgb = im.convert("RGB")
                        if not tiles and rgb.height > rgb.width:
                            tw, th = 270, 480
                        rgb.thumbnail((tw, th))
                        tile = Image.new("RGB", (tw, th), (8, 10, 18))
                        tile.paste(rgb, ((tw - rgb.width) // 2, (th - rgb.height) // 2))
                        tiles.append(tile)
            if tiles:
                sheet = Image.new("RGB", (tw * 2, th * 2), (6, 8, 14))
                for i, tile in enumerate(tiles[:4]):
                    sheet.paste(tile, ((i % 2) * tw, (i // 2) * th))
                sb = previews_dir / f"remotion_sb_{uuid.uuid4().hex[:10]}.jpg"
                sheet.save(sb, format="JPEG", quality=82)
                storyboard_path = str(sb)
        except Exception:
            storyboard_path = None

    return qc_stats, storyboard_path


async def render_remotion_video(
    *,
    title: str = "HINA Remotion Studio Reel",
    creative_brief: str | None = None,
    spec_json: dict[str, Any] | None = None,
    events: list[dict[str, Any]] | None = None,
    music_asset_id: str | None = None,
    music_path: str | None = None,
    auto_music: bool = True,
    music_preset: str = "kinetic_pulse",
    aspect: Literal["9:16", "16:9", "1:1"] = "9:16",
    width: int | None = None,
    height: int | None = None,
    duration_seconds: float | None = None,
    fps: int = 30,
    grade: str | None = None,
    transition_out: str | None = None,
    letterbox: bool = False,
    mode: Literal["preview", "final", "h265"] = "final",
    include_sfx: bool = True,
    normalize_audio: bool = True,
    use_llm_director: bool = True,
    tenant_id: str = "default_tenant",
    user_id: str = "default_user",
    progress_callback: ProgressCallback | None = None,
    process_hook: Callable[[asyncio.subprocess.Process | None], None] | None = None,
    seed: str | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    caps = get_remotion_capabilities()
    if not caps["available"]:
        raise HinaaError(
            "REMOTION_UNAVAILABLE",
            f"Remotion runtime incomplete: node={caps['node_available']}, remotion={caps['remotion_installed']}, browser={caps['browser_available']}, ffmpeg={caps['ffmpeg_available']}",
            503,
            False,
        )

    app_dir = remotion_app_dir()
    job_id = uuid.uuid4().hex[:10]
    stage_dir = app_dir / "public" / "jobs" / job_id
    sfx_stage_dir = stage_dir / "sfx"
    stage_dir.mkdir(parents=True, exist_ok=True)
    browser_exe = _find_chromium_executable()

    try:
        # 1. Resolve or compose Phase 3 music + beatmap (prefer uploaded user music first!)
        music_info: dict[str, Any] | None = None
        src_music_file: Path | None = None
        music_source = "none"
        if music_asset_id:
            src_music_file, _ = resolve_media_asset_path(music_asset_id, tenant_id)
            if not src_music_file:
                raise HinaaError("ASSET_NOT_FOUND", f"Music asset '{music_asset_id}' not found.", 404, False)
            music_info = await asyncio.to_thread(analyze_music_track, asset_id=music_asset_id, tenant_id=tenant_id)
            music_source = "user_upload"
        elif music_path:
            src_music_file = resolve_confined_media_path(music_path, code="BAD_MUSIC_PATH", label="Music")
            music_info = await asyncio.to_thread(analyze_music_track, file_path=str(src_music_file), tenant_id=tenant_id)
            music_source = "user_upload"
        elif auto_music:
            target_dur = duration_seconds or (float((spec_json or {}).get("duration") or 12.0))
            music_info = await generate_music_track(
                prompt=creative_brief or title,
                preset=music_preset,
                duration_seconds=max(2.0, min(90.0, float(target_dur))),
                output_format="mp3",
                normalize_lufs=True,
                title=f"{title} Score",
                tenant_id=tenant_id,
                user_id=user_id,
            )
            src_music_file, _ = resolve_media_asset_path(music_info["asset_id"], tenant_id)
            music_source = "synthesized_preset"

        staged_music_rel: str | None = None
        if src_music_file and src_music_file.is_file():
            dst_music = stage_dir / f"music{src_music_file.suffix.lower() or '.mp3'}"
            shutil.copy2(src_music_file, dst_music)
            staged_music_rel = f"jobs/{job_id}/{dst_music.name}"
            if music_info is not None:
                music_info["staged_music_path"] = staged_music_rel

        # 2. Direct (LLM default; fallback plan explicitly labeled) + stage SFX
        sfx_meta: dict[str, Any] = {}
        direction_meta: dict[str, Any] = {}
        if spec_json is not None:
            raw_spec = dict(spec_json)
            embedded_events = (
                raw_spec.pop("events", None)
                or raw_spec.pop("sfx_events", None)
                or raw_spec.pop("beat_events", None)
            )
            raw_spec.pop("meta", None)
            if events is None and isinstance(embedded_events, list):
                events = embedded_events
            if isinstance(raw_spec.get("music"), dict):
                raw_music_dict = raw_spec.pop("music")
                cand_aid = str(raw_music_dict.get("assetId") or raw_music_dict.get("asset_id") or "").strip()
                if cand_aid and not staged_music_rel:
                    cand_file, _ = resolve_media_asset_path(cand_aid, tenant_id)
                    if cand_file and cand_file.is_file():
                        dst_music = stage_dir / f"music{cand_file.suffix.lower() or '.mp3'}"
                        shutil.copy2(cand_file, dst_music)
                        staged_music_rel = f"jobs/{job_id}/{dst_music.name}"
                        music_source = "user_upload"
            if staged_music_rel and not raw_spec.get("music"):
                raw_spec["music"] = staged_music_rel
            if not raw_spec.get("energy") and music_info:
                raw_spec["energy"] = resample_energy_to_fps(
                    music_info.get("energy_curve"),
                    float(raw_spec.get("duration") or duration_seconds or 12.0),
                    int(raw_spec.get("fps") or fps),
                )
            if include_sfx and events and not raw_spec.get("sfx"):
                raw_spec["sfx"] = place_sfx(
                    events,
                    duration_seconds=float(raw_spec.get("duration") or 12.0),
                    stage_dir=sfx_stage_dir,
                    rel_prefix=f"jobs/{job_id}/sfx",
                    out_meta=sfx_meta,
                )
            elif raw_spec.get("sfx"):
                from .sfx import ensure_default_sfx_library, user_sfx_dir
                lib_dir = ensure_default_sfx_library()
                u_dir = user_sfx_dir()
                sfx_stage_dir.mkdir(parents=True, exist_ok=True)
                remapped_sfx: list[dict[str, Any]] = []
                for cue in raw_spec["sfx"]:
                    c_dict = dict(cue)
                    rel_f = str(c_dict.get("file") or "")
                    fname = Path(rel_f).name
                    clean_user = fname[len("user_"):] if fname.startswith("user_") else fname
                    user_hit = next((u_dir / sub / clean_user for sub in ("", "whoosh", "hit", "sub", "riser", "glitch") if (u_dir / sub / clean_user).is_file()), None)
                    if user_hit is not None:
                        shutil.copy2(user_hit, sfx_stage_dir / fname)
                        c_dict["file"] = f"jobs/{job_id}/sfx/{fname}"
                        sfx_meta["sfx_source"] = "user_pack"
                    elif fname and (lib_dir / fname).is_file():
                        shutil.copy2(lib_dir / fname, sfx_stage_dir / fname)
                        c_dict["file"] = f"jobs/{job_id}/sfx/{fname}"
                        sfx_meta.setdefault("sfx_source", "procedural")
                    remapped_sfx.append(c_dict)
                raw_spec["sfx"] = remapped_sfx
            plan_events = list(events or [])
            direction_meta = {
                "direction_source": "custom_spec",
                "fallback_plan": False,
                "direction_label": "custom_spec",
                "fallback_reason": None,
            }
            spec = RemotionVideoSpec.model_validate(raw_spec)
        else:
            directed = await direct_remotion_plan(
                creative_brief or title,
                music=music_info,
                aspect=aspect,
                width=width,
                height=height,
                duration_seconds=duration_seconds,
                fps=fps,
                grade=grade,
                transition_out=transition_out,
                letterbox=letterbox,
                use_llm_director=use_llm_director,
                seed=seed,
            )
            direction_meta = dict(directed.get("meta") or {})
            raw_spec = dict(directed["spec"])
            plan_events = list(directed["events"])
            if staged_music_rel:
                raw_spec["music"] = staged_music_rel
            if include_sfx and plan_events:
                raw_spec["sfx"] = place_sfx(
                    plan_events,
                    duration_seconds=float(raw_spec["duration"]),
                    stage_dir=sfx_stage_dir,
                    rel_prefix=f"jobs/{job_id}/sfx",
                    out_meta=sfx_meta,
                )
            else:
                raw_spec["sfx"] = []
                sfx_meta["sfx_source"] = "none"
            spec = RemotionVideoSpec.model_validate(raw_spec)

        if mode == "preview" and spec.fps > 30 and spec.duration > 5.0:
            # Fast visual QC preview: keep 100% of timeline timing intact while capping preview fps at 30
            # so preview renders finish rapidly before full-resolution 60fps H.264 final export.
            preview_energy = resample_energy_to_fps(
                (music_info or {}).get("energy_curve"),
                spec.duration,
                30,
            )
            spec = spec.model_copy(update={"fps": 30, "energy": preview_energy})

        # 3. Execute Remotion renderer subprocess cleanly
        with tempfile.TemporaryDirectory(prefix="hina_remotion_out_") as out_td:
            out_td_path = Path(out_td)
            props_path = out_td_path / "props.json"
            raw_render = out_td_path / f"raw_{job_id}.mp4"
            final_mp4 = out_td_path / f"final_{job_id}.mp4"

            props_path.write_text(spec.model_dump_json(), encoding="utf-8")
            env = dict(os.environ)
            if browser_exe:
                env["REMOTION_BROWSER_EXECUTABLE"] = browser_exe

            proc = await asyncio.create_subprocess_exec(
                "node",
                "render.mjs",
                str(props_path.resolve()),
                str(raw_render.resolve()),
                mode,
                cwd=str(app_dir),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            if process_hook is not None:
                process_hook(proc)

            stdout_lines: list[str] = []
            try:
                if proc.stdout:
                    while True:
                        raw_line = await proc.stdout.readline()
                        if not raw_line:
                            break
                        text_line = raw_line.decode("utf-8", errors="replace").strip()
                        if not text_line:
                            continue
                        stdout_lines.append(text_line)
                        try:
                            evt = json.loads(text_line)
                            if "progress" in evt and progress_callback:
                                await progress_callback("remotion_render", float(evt["progress"]), title)
                        except json.JSONDecodeError:
                            pass

                stderr_bytes = await proc.stderr.read() if proc.stderr else b""
                rc = await proc.wait()
            except asyncio.CancelledError:
                if proc.returncode is None:
                    proc.terminate()
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=3.0)
                    except asyncio.TimeoutError:
                        proc.kill()
                        await proc.wait()
                raise
            finally:
                if process_hook is not None:
                    process_hook(None)
            if rc != 0 or not raw_render.is_file() or raw_render.stat().st_size < 1024:
                err_tail = stderr_bytes.decode("utf-8", errors="replace")[-1200:]
                raise HinaaError(
                    "REMOTION_RENDER_FAILED",
                    f"Remotion render failed (rc={rc}): {err_tail or 'no output written'}",
                    502,
                    True,
                )

            # 4. EBU R128 loudness normalization + +faststart MP4 muxing
            if progress_callback:
                await progress_callback("loudnorm", 0.92, "Normalizing audio (-14 LUFS) & finalizing MP4")
            ffmpeg = shutil.which("ffmpeg")
            raw_probe = await asyncio.to_thread(_probe_video, raw_render)
            has_audio = bool(raw_probe.get("audio_codec"))
            if ffmpeg and has_audio and normalize_audio:
                norm_proc = subprocess.run(
                    [
                        ffmpeg, "-y", "-i", str(raw_render),
                        "-c:v", "copy",
                        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                        "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                        "-movflags", "+faststart",
                        str(final_mp4),
                    ],
                    capture_output=True, text=True, timeout=max(120, int(spec.duration * 3.0)),
                )
                if norm_proc.returncode == 0 and final_mp4.is_file() and final_mp4.stat().st_size >= 1024:
                    deliver_path = final_mp4
                else:
                    deliver_path = raw_render
            else:
                deliver_path = raw_render

            final_probe = await asyncio.to_thread(_probe_video, deliver_path)
            loudness = await asyncio.to_thread(measure_ebur128_loudness, deliver_path) if has_audio else None
            qc_stats, storyboard_path = await asyncio.to_thread(
                _run_frame_qc_and_storyboard, deliver_path, float(final_probe["duration_sec"] or spec.duration)
            )
            mp4_bytes = deliver_path.read_bytes()

        # 5. Store asset immutably + build verified receipt
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", title.lower()).strip("_")[:36] or "remotion_reel"
        filename = f"{slug}_{uuid.uuid4().hex[:8]}.mp4"
        asset = await asyncio.to_thread(
            creative_asset_manager.store_asset,
            data=mp4_bytes,
            filename=filename,
            operation=CreativeOperation.TIMELINE_EXPORT,
            provider="remotion_studio",
            model_version="4.0",
            tenant_id=tenant_id,
            user_id=user_id,
            prompt=creative_brief or title,
            parent_asset_id=music_info.get("asset_id") if music_info else None,
            duration_seconds=float(final_probe["duration_sec"]),
            fps=float(final_probe["fps"]),
            codec=final_probe["video_codec"],
        )

        download_url = f"/v1/creative/assets/{asset.asset_id}/download"
        asset_disk = creative_asset_manager.get_asset_path(asset.asset_id, tenant_id)
        frame_count = max(1, int(round(final_probe["duration_sec"] * final_probe["fps"])))
        loudnorm_summary = (
            {
                "integrated_lufs": loudness.get("lufs_integrated"),
                "true_peak_db": loudness.get("true_peak_dbtp"),
                "lra_lu": loudness.get("lra"),
                "target_lufs": -14.0,
            }
            if loudness and loudness.get("lufs_integrated") is not None
            else None
        )
        warnings_list: list[str] = []
        if direction_meta.get("fallback_plan"):
            warnings_list.append(
                f"fallback plan used ({direction_meta.get('fallback_reason') or 'deterministic fallback'})"
            )
        receipt = build_render_receipt(
            renderer="remotion_studio",
            probe={
                **final_probe,
                "frame_count": frame_count,
                "checksum_sha256": asset.sha256_hash,
                "loudnorm": loudnorm_summary,
                "qc": qc_stats,
            },
            asset_id=asset.asset_id,
            mp4_path=str(asset_disk) if asset_disk else None,
            download_url=download_url,
            frame_count=frame_count,
            audio_source_kind="file" if src_music_file else ("sfx" if spec.sfx else "none"),
            audio_preset=music_info.get("preset") if music_info else None,
            beats_count=len((music_info or {}).get("beat_times_sec") or []),
            bpm=float(music_info["bpm"]) if music_info and music_info.get("bpm") else None,
            warnings=warnings_list,
            render_seconds=round(time.monotonic() - t0, 3),
            created_at=datetime.now(timezone.utc).isoformat(),
        )

        dir_label = str(direction_meta.get("direction_label") or "llm_director")
        sfx_src = str(sfx_meta.get("sfx_source") or "procedural")
        summary_text = summarize_receipt(receipt)
        if direction_meta.get("fallback_plan"):
            summary_text = f"{summary_text}; direction=fallback plan; sfx={sfx_src}; music={music_source}."
        else:
            summary_text = f"{summary_text}; direction={dir_label}; sfx={sfx_src}; music={music_source}."

        return {
            "status": "success",
            "stage": "preview_render" if mode == "preview" else "final_render",
            "renderer": "remotion_studio",
            "asset_id": asset.asset_id,
            "filename": asset.filename,
            "download_url": download_url,
            "url": download_url,
            "mime_type": "video/mp4",
            "music_asset_id": music_info.get("asset_id") if music_info else music_asset_id,
            "music_source": music_source,
            "sfx_source": sfx_src,
            "direction_source": direction_meta.get("direction_source"),
            "fallback_plan": bool(direction_meta.get("fallback_plan", False)),
            "direction_label": dir_label,
            "fallback_reason": direction_meta.get("fallback_reason"),
            "spec": spec.model_dump(mode="json"),
            "events": plan_events,
            "output": {
                "asset_id": asset.asset_id,
                "download_url": download_url,
                "size_bytes": asset.file_size_bytes,
                "duration_sec": final_probe["duration_sec"],
                "resolution": f"{final_probe['width']}x{final_probe['height']}",
                "fps": final_probe["fps"],
                "video_codec": final_probe["video_codec"],
                "audio_codec": final_probe["audio_codec"],
                "audio_channels": final_probe["audio_channels"],
                "loudness_lufs": loudness.get("lufs_integrated") if loudness else None,
                "qc": qc_stats,
                "checksum_sha256": asset.sha256_hash,
            },
            "receipt": receipt.model_dump(mode="json"),
            "summary": summary_text,
            **({"_vision_preview_path": storyboard_path} if storyboard_path else {}),
        }
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)
