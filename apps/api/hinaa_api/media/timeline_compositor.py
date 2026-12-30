"""Timeline Compositor & Multi-Track Sidechain Audio Mixer for HINA.

Supports blueprint shots of type:
  - "footage": trims & scales/crops a real reference or uploaded video clip
  - "hfx":     uses a rendered HFX video clip (or solid/gradient canvas clip)
  - "overlay": composites a transparent PNG/WebM overlay directly over trimmed footage

Multi-track audio mix via real ffmpeg -filter_complex:
  - original / music bed (from reference ingest audio.wav or stems/music.wav)
  - voice track (when present, triggers sidechaincompress so music ducks under voice!)
  - auto-placed SFX events (`whoosh`, `riser`, `pop`, `hit`, `subdrop` via adelay)
  - Final broadcast loudness normalization: `loudnorm=I=-14:TP=-1.5:LRA=11`

Final video guarantees:
  - Even dimensions (`width & ~1`, `height & ~1`)
  - H.264 (`libx264`, High profile, `yuv420p`, TV-range `bt709`, `+faststart`)
  - Exact frame count (`round(duration * fps)`) validated by `ship.validate()`!
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .sfx_engine import auto_place_sfx_events, get_sfx_asset
from .ship import has_audio, moov_before_mdat, validate


def _run(cmd: list[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _even(v: int) -> int:
    return max(2, int(v) & ~1)


def _render_shot_segment(
    shot: dict[str, Any],
    *,
    width: int,
    height: int,
    fps: float,
    out_seg: Path,
) -> list[str]:
    """Render one timeline shot (`footage`, `hfx`, or `overlay`) to an exact-length silent H.264 segment."""
    stype = str(shot.get("type") or "footage").lower()
    start = max(0.0, float(shot.get("start") or 0.0))
    end = max(start + 1.0 / fps, float(shot.get("end") or (start + 2.0)))
    n_frames = max(1, round((end - start) * fps))
    dur = n_frames / fps
    src_start = max(0.0, float(shot.get("sourceStart", start)))
    src = Path(str(shot.get("sourcePath") or "")) if shot.get("sourcePath") else None
    overlay = Path(str(shot.get("overlayPath") or "")) if shot.get("overlayPath") else None
    bg_hex = str(shot.get("bgColor") or "0D1021").lstrip("#")
    if len(bg_hex) != 6:
        bg_hex = "0D1021"

    base_scale = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,"
        f"fps={fps},format=yuv420p"
    )

    if stype == "overlay" and src and src.exists() and overlay and overlay.exists():
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{src_start:.3f}", "-t", f"{dur + 0.25:.4f}", "-i", str(src),
            "-loop", "1", "-t", f"{dur + 0.25:.4f}", "-i", str(overlay),
            "-filter_complex",
            f"[0:v]{base_scale},tpad=stop_mode=clone:stop_duration=0.2[bg];[1:v]scale={width}:{height}:flags=lanczos,format=rgba[ov];[bg][ov]overlay=0:0,format=yuv420p[v]",
            "-map", "[v]", "-an",
        ]
    elif stype in {"footage", "hfx"} and src and src.exists():
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{src_start:.3f}", "-t", f"{dur + 0.25:.4f}", "-i", str(src),
            "-vf", f"{base_scale},tpad=stop_mode=clone:stop_duration=0.2", "-an",
        ]
    else:
        # Clean fallback color canvas (with optional overlay PNG)
        if overlay and overlay.exists():
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", f"color=c=0x{bg_hex}:s={width}x{height}:r={fps}:d={dur:.4f}",
                "-loop", "1", "-t", f"{dur:.4f}", "-i", str(overlay),
                "-filter_complex",
                f"[1:v]scale={width}:{height}:flags=lanczos,format=rgba[ov];[0:v][ov]overlay=0:0:shortest=1,format=yuv420p[v]",
                "-map", "[v]", "-an",
            ]
        else:
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", f"color=c=0x{bg_hex}:s={width}x{height}:r={fps}:d={dur:.4f}",
                "-vf", "format=yuv420p", "-an",
            ]

    cmd += [
        "-frames:v", str(n_frames),
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-r", str(fps),
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        str(out_seg),
    ]
    p = _run(cmd, timeout=180)
    if p.returncode != 0 or not out_seg.exists():
        return [f"shot segment failed ({stype} {start:.2f}-{end:.2f}s): {p.stderr[-500:]}"]
    return []


def mix_multitrack_audio(
    *,
    out_wav: Path,
    duration: float,
    music_path: str | Path | None = None,
    voice_path: str | Path | None = None,
    sfx_events: list[dict[str, Any]] | None = None,
    target_lufs: float = -14.0,
    sfx_cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Mix music/original + voice (with real sidechain ducking!) + auto-placed SFX + loudnorm."""
    inputs: list[str] = []
    chains: list[str] = []
    mix_labels: list[str] = []
    used_sfx: list[dict[str, Any]] = []

    music_file = Path(music_path) if music_path else None
    voice_file = Path(voice_path) if voice_path else None
    has_music = bool(music_file and music_file.exists() and has_audio(str(music_file)))
    has_voice = bool(voice_file and voice_file.exists() and has_audio(str(voice_file)))

    idx = 0
    music_idx: int | None = None
    voice_idx: int | None = None

    if has_music and music_file:
        inputs += ["-i", str(music_file)]
        music_idx = idx
        idx += 1
    if has_voice and voice_file:
        inputs += ["-i", str(voice_file)]
        voice_idx = idx
        idx += 1

    if music_idx is None and voice_idx is None:
        # Silent stereo bed so container still always carries a valid 48kHz stereo track
        inputs += ["-f", "lavfi", "-t", f"{duration:.4f}", "-i", "anullsrc=r=48000:cl=stereo"]
        music_idx = idx
        idx += 1

    if music_idx is not None and voice_idx is not None:
        chains.append(f"[{music_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad,atrim=0:{duration:.4f},asetpts=PTS-STARTPTS[mus_raw]")
        chains.append(f"[{voice_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad,atrim=0:{duration:.4f},asetpts=PTS-STARTPTS,asplit=2[vox_sc][vox_mix]")
        # Real sidechain ducking: music dips automatically whenever voice speaks
        chains.append("[mus_raw][vox_sc]sidechaincompress=threshold=0.05:ratio=6:attack=20:release=250:makeup=1[mus_duck]")
        mix_labels.extend(["[mus_duck]", "[vox_mix]"])
    elif music_idx is not None:
        chains.append(f"[{music_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad,atrim=0:{duration:.4f},asetpts=PTS-STARTPTS[mus_only]")
        mix_labels.append("[mus_only]")
    elif voice_idx is not None:
        chains.append(f"[{voice_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad,atrim=0:{duration:.4f},asetpts=PTS-STARTPTS[vox_only]")
        mix_labels.append("[vox_only]")

    for ev in (sfx_events or [])[:16]:
        t_ms = max(0, int(round(float(ev.get("time") or 0.0) * 1000)))
        gain = max(0.05, min(1.0, float(ev.get("gain") or 0.4)))
        cat = str(ev.get("category") or "hit")
        asset = get_sfx_asset(cat, cache_dir=sfx_cache_dir, allow_elevenlabs=True)
        inputs += ["-i", asset["path"]]
        lbl = f"[sfx{idx}]"
        chains.append(
            f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={gain:.3f},adelay={t_ms}|{t_ms},apad,atrim=0:{duration:.4f},asetpts=PTS-STARTPTS{lbl}"
        )
        mix_labels.append(lbl)
        used_sfx.append({"time": ev.get("time"), "category": cat, "source": asset["source"]})
        idx += 1

    if len(mix_labels) == 1:
        chains.append(f"{mix_labels[0]}loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]")
    else:
        chains.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.95,loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]"
        )

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        *inputs,
        "-filter_complex", ";".join(chains),
        "-map", "[aout]",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
        "-t", f"{duration:.4f}",
        str(out_wav),
    ]
    p = _run(cmd, timeout=180)
    if p.returncode != 0 or not out_wav.exists():
        raise RuntimeError(f"Audio filter_complex mix failed: {p.stderr[-800:]}")
    return {
        "audioWav": str(out_wav),
        "hasMusic": has_music,
        "sidechainDucked": bool(has_music and has_voice),
        "sfxPlaced": used_sfx,
        "targetLufs": target_lufs,
        "command": " ".join(cmd[:12]) + " ...",
    }


def compose_timeline_mp4(
    blueprint: dict[str, Any],
    *,
    out_mp4: str | Path,
    music_path: str | Path | None = None,
    voice_path: str | Path | None = None,
    beats: list[float] | None = None,
    auto_sfx: bool = True,
    expect_audio: bool = True,
) -> dict[str, Any]:
    """Assemble shots + multi-track ducked audio + auto-SFX -> verified bt709 faststart MP4."""
    out = Path(out_mp4).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    width = _even(int(blueprint.get("width") or 1080))
    height = _even(int(blueprint.get("height") or 1920))
    fps = float(blueprint.get("fps") or 30.0)
    shots = list(blueprint.get("shots") or [])
    if not shots:
        raise ValueError("Blueprint must contain at least one shot.")
    duration = float(blueprint.get("duration") or max(float(s.get("end") or 0.0) for s in shots))
    n_expected = round(duration * fps)
    exact_t = f"{n_expected / fps:.6f}"

    with tempfile.TemporaryDirectory(prefix="hina_comp_") as td:
        tmp = Path(td)
        seg_paths: list[Path] = []
        for i, shot in enumerate(shots):
            seg = tmp / f"seg_{i:03d}.mp4"
            errs = _render_shot_segment(shot, width=width, height=height, fps=fps, out_seg=seg)
            if errs:
                raise RuntimeError("; ".join(errs))
            seg_paths.append(seg)

        concat_txt = tmp / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in seg_paths), encoding="utf-8")

        sfx_events = list(blueprint.get("sfx") or [])
        if auto_sfx and not sfx_events:
            sfx_events = auto_place_sfx_events(shots, beats=beats, duration=duration)

        mixed_wav = tmp / "mixed.wav"
        audio_info = mix_multitrack_audio(
            out_wav=mixed_wav,
            duration=n_expected / fps,
            music_path=music_path,
            voice_path=voice_path,
            sfx_events=sfx_events,
            sfx_cache_dir=tmp / "sfx",
        )

        # Final frame-accurate concat filter + TV-range bt709 H.264 + AAC 48kHz + faststart
        seg_inputs: list[str] = []
        v_labels: list[str] = []
        for idx, sp in enumerate(seg_paths):
            seg_inputs += ["-i", str(sp)]
            v_labels.append(f"[{idx}:v:0]")
        audio_input_idx = len(seg_paths)
        fc = (
            f"{''.join(v_labels)}concat=n={len(seg_paths)}:v=1:a=0,"
            f"scale={width}:{height}:out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,"
            f"format=yuv420p,tpad=stop_mode=clone:stop_duration=0.1[vout];"
            f"[{audio_input_idx}:a:0]apad,atrim=0:{exact_t},asetpts=PTS-STARTPTS[aout]"
        )
        mux_cmd = [
            "ffmpeg", "-y", "-v", "error",
            *seg_inputs,
            "-i", str(mixed_wav),
            "-filter_complex", fc,
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high", "-level:v", "4.1",
            "-pix_fmt", "yuv420p", "-r", str(fps), "-fps_mode", "cfr", "-g", str(round(fps * 2)),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-frames:v", str(n_expected), "-movflags", "+faststart",
            str(out),
        ]
        p = _run(mux_cmd, timeout=300)
        if p.returncode != 0 or not out.exists():
            raise RuntimeError(f"Final compositor mux failed: {p.stderr[-800:]}")

    errors, warnings = validate(
        str(out),
        fps=fps,
        duration=n_expected / fps,
        expect_audio=expect_audio,
        width=width,
        height=height,
    )
    return {
        "output": str(out),
        "width": width,
        "height": height,
        "fps": fps,
        "duration": round(n_expected / fps, 3),
        "expectedFrames": n_expected,
        "moovBeforeMdat": moov_before_mdat(str(out)),
        "audio": audio_info,
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "muxCommand": " ".join(mux_cmd),
    }
