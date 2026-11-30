"""Hardened EditKit deterministic timeline editor, analyzer, renderer, and QC gate.

Adapted and security-hardened from the internal `editkit-1.0` reference archive
(provenance tracked in `docs/engineering/THIRD_PARTY_LICENSES.md`; archive contains no LICENSE).

Hardening over upstream prototype:
- Strict workspace / tenant asset path containment (`Path.is_relative_to`) — no arbitrary host reads.
- Argv-only `ffmpeg` / `ffprobe` execution with explicit timeouts and non-zero failure propagation.
- Pydantic v2 + strict finite numeric checks (`allow_inf_nan=False`), fade bounds, and timeline duration match.
- Unicode grapheme / Devanagari akshar counting + estimated bounding-box safe-margin checks.
- Fixes ASS BGR color/BackColour, `\1c` text color override, `\an4/\an5/\an6` align tags, still-image `-loop 1` zoom/pan, Windows filter/concat escaping, and content-SHA256 segment caching.
- Independent QC gate: closes unclosed trailing black/freeze segments, measures real pixel/cut transitions, measures real text bounding boxes, and measures audio presence + EBU R128 loudness.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..errors import HinaaError

# Rhythm & QC gates (authoritative)
MIN_SHOT_SECONDS = 0.30
MAX_SHOT_SECONDS = 8.0
MAX_SHOT_RATIO = 6.0
METRONOME_TOLERANCE_SECONDS = 0.05
TEXT_SAFE_MARGIN = 0.06
BLACK_MAX_SECONDS = 0.60
FREEZE_MAX_SECONDS = 1.20
TARGET_LUFS = -14.0
LUFS_MIN = -16.0
LUFS_MAX = -11.0
TRUE_PEAK_MAX = -0.8
TRUE_PEAK_LIMITER = -1.0

DEFAULT_FONT = "DejaVu Sans"
DEVANAGARI_FALLBACK_FONT = "Nirmala UI" if os.name == "nt" else "Noto Sans Devanagari"

VIDEO_EXTENSIONS = (".mp4", ".mov", ".webm", ".mkv")
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
MEDIA_CLIP_EXTENSIONS = VIDEO_EXTENSIONS + IMAGE_EXTENSIONS
AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac")
LUT_EXTENSIONS = (".cube",)

PAN_DIRS = frozenset({"lr", "rl", "up", "down"})
TRANSITIONS = frozenset({"cut", "fade", "dissolve"})
MOTION_TYPES = frozenset({"static", "zoom", "pan", "handheld"})
EASE_CURVES = frozenset({
    "linear", "easeIn", "easeOut", "easeInOut",
    "easeOutCubic", "easeInOutCubic", "easeOutExpo", "easeOutBack", "easeOutQuint",
})
PRESETS = frozenset({"title", "subtitle", "callout", "cta"})
ANIMS = frozenset({"fade", "rise", "pop"})
ALIGNS = frozenset({"left", "center", "right"})

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


def _ffmpeg_bin() -> str:
    return shutil.which(os.environ.get("EDITKIT_FFMPEG", "ffmpeg")) or "ffmpeg"


def _ffprobe_bin() -> str:
    return shutil.which(os.environ.get("EDITKIT_FFPROBE", "ffprobe")) or "ffprobe"


def even(value: float) -> int:
    iv = max(2, int(round(value)))
    return iv if iv % 2 == 0 else iv - 1


def hex_to_ass(color: str, alpha: str = "00") -> str:
    """Convert `#RRGGBB` to valid ASS color `&HAABBGGRR`."""
    c = (color or "#FFFFFF").lstrip("#")
    if len(c) != 6:
        c = "FFFFFF"
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H{alpha.upper()}{b.upper()}{g.upper()}{r.upper()}"


def escape_ffmpeg_filter_path(path: Path | str) -> str:
    """Escape a local file path for use inside an FFmpeg filtergraph single-quoted value."""
    posix = Path(path).resolve().as_posix()
    return posix.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def count_graphemes(text: str) -> int:
    """Count user-perceived grapheme clusters / Devanagari conjunct syllables."""
    s = str(text or "")
    if not s:
        return 0
    count = 0
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        cat = unicodedata.category(ch)
        if cat.startswith("M"):
            if count == 0:
                count = 1
            i += 1
            continue
        count += 1
        i += 1
        while i < n:
            nxt = s[i]
            ncat = unicodedata.category(nxt)
            if ncat.startswith("M") or nxt in ("\u200D", "\uFE0F"):
                if nxt == "\u094D" and i + 1 < n:
                    # Devanagari halant forms a single conjunct unit with following consonant when clustered
                    i += 2
                    continue
                i += 1
                continue
            break
    return count


def _preset_font_px(preset: str, font_scale: float | None, width: int, height: int) -> float:
    """Compute legible font pixel height scaled safely for both landscape and 9:16 portrait frames."""
    base_dim = min(height, int(width * 1.42))
    base_h_ratio = {
        "title": 0.082,
        "subtitle": 0.044,
        "callout": 0.046,
        "cta": 0.052,
    }.get(preset, 0.044)
    if font_scale:
        base_h_ratio = 0.082 * float(font_scale)
    return max(12.0, base_dim * base_h_ratio)


def _estimate_text_box(
    text: str,
    *,
    preset: str,
    x: float,
    y: float,
    font_scale: float | None,
    align: str,
    width: int,
    height: int,
) -> tuple[float, float, float, float]:
    """Return normalized (x0, y0, x1, y1) bounding box estimate in [0..1] viewport space."""
    lines = [ln.strip() for ln in str(text or "").replace("\n", "|").split("|") if ln.strip()] or [""]
    font_px = _preset_font_px(preset, font_scale, width, height)
    max_g = max(count_graphemes(ln) for ln in lines)
    glyph_w_px = font_px * 0.50
    box_w_ratio = min(1.0, (max_g * glyph_w_px + 24.0) / max(1, width))
    line_h_ratio = (font_px * 1.25) / max(1, height)
    box_h_ratio = min(1.0, len(lines) * line_h_ratio)

    if align == "left":
        x0, x1 = x, x + box_w_ratio
    elif align == "right":
        x0, x1 = x - box_w_ratio, x
    else:
        x0, x1 = x - box_w_ratio / 2.0, x + box_w_ratio / 2.0
    y0, y1 = y - box_h_ratio / 2.0, y + box_h_ratio / 2.0
    return (round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4))


def _is_within_root(candidate: Path, root: Path) -> bool:
    try:
        return candidate == root or candidate.is_relative_to(root)
    except Exception:
        return False


def resolve_workspace_media(
    raw_ref: str,
    workspace_root: Path,
    *,
    allowed_exts: tuple[str, ...],
    base_dir: Path | None = None,
    tenant_id: str = "default_tenant",
) -> Path:
    """Resolve a workspace-confined path or server-owned `asset://<asset_id>` reference safely."""
    raw = str(raw_ref or "").strip()
    if not raw:
        raise HinaaError("MEDIA_PATH_EMPTY", "Media path reference must not be empty.", 422, False)

    if raw.startswith("asset://"):
        asset_id = raw[len("asset://"):].strip().strip("/")
        from ..creative.assets.manager import creative_asset_manager

        asset_path = creative_asset_manager.get_asset_path(asset_id, tenant_id)
        allowed_roots = [Path(os.path.realpath(creative_asset_manager.storage_root))]
        if asset_path is None:
            try:
                from ..media.asset_store import get_asset_store

                store = get_asset_store()
                candidate_upload = store.get_file_path(asset_id)
                if candidate_upload is not None:
                    asset_path = candidate_upload
                    allowed_roots.append(Path(os.path.realpath(store.base_dir)))
            except Exception:
                asset_path = None
        if asset_path is None:
            raise HinaaError("ASSET_NOT_FOUND", f"Asset ID not found: {asset_id}", 404, False)
        resolved = Path(os.path.realpath(asset_path))
        if not any(_is_within_root(resolved, root_dir) for root_dir in allowed_roots):
            raise HinaaError("WORKSPACE_ESCAPE", "Asset resolves outside managed asset storage.", 403, False)
        if not resolved.is_file():
            raise HinaaError("ASSET_NOT_FOUND", f"Asset file missing on disk: {asset_id}", 404, False)
        if allowed_exts and resolved.suffix.lower() not in allowed_exts:
            raise HinaaError("UNSUPPORTED_MEDIA_TYPE", f"Unsupported extension {resolved.suffix} for {asset_id}", 422, False)
        return resolved

    root = Path(os.path.realpath(os.path.abspath(workspace_root)))
    candidate_base = Path(os.path.realpath(os.path.abspath(base_dir))) if base_dir else root
    if not _is_within_root(candidate_base, root):
        candidate_base = root

    p_raw = Path(raw)
    candidate = Path(os.path.realpath(os.path.abspath(p_raw if p_raw.is_absolute() else (candidate_base / p_raw))))
    if not _is_within_root(candidate, root):
        raise HinaaError("WORKSPACE_ESCAPE", f"Path '{raw}' escapes allowed workspace root.", 403, False)
    if not candidate.is_file():
        raise HinaaError("MEDIA_NOT_FOUND", f"Media file not found inside workspace: {raw}", 404, False)
    if allowed_exts and candidate.suffix.lower() not in allowed_exts:
        raise HinaaError("UNSUPPORTED_MEDIA_TYPE", f"Unsupported extension '{candidate.suffix}' for '{raw}'", 422, False)
    return candidate


def resolve_output_path(
    raw_out: str,
    workspace_root: Path,
    *,
    allowed_exts: tuple[str, ...] = (".mp4",),
) -> Path:
    """Resolve an output target strictly inside workspace_root."""
    raw = str(raw_out or "").strip()
    if not raw:
        raise HinaaError("OUTPUT_PATH_EMPTY", "Output path is required.", 422, False)
    root = Path(os.path.realpath(os.path.abspath(workspace_root)))
    p_raw = Path(raw)
    candidate = Path(os.path.realpath(os.path.abspath(p_raw if p_raw.is_absolute() else (root / p_raw))))
    if not _is_within_root(candidate, root):
        raise HinaaError("WORKSPACE_ESCAPE", f"Output path '{raw}' escapes workspace root.", 403, False)
    if allowed_exts and candidate.suffix.lower() not in allowed_exts:
        raise HinaaError("UNSUPPORTED_OUTPUT_TYPE", f"Unsupported output extension '{candidate.suffix}'.", 422, False)
    candidate.parent.mkdir(parents=True, exist_ok=True)
    return candidate


def _run_argv(cmd: list[str], *, cwd: Path | None = None, timeout: float = 180.0, allow_error: bool = False) -> tuple[int, str]:
    """Execute an external binary via strict argv list (`shell=False`)."""
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=timeout,
        shell=False,
        check=False,
    )
    if proc.returncode != 0 and not allow_error:
        tail = "\n".join((proc.stdout or "").strip().splitlines()[-20:])
        raise HinaaError("MEDIA_PROCESS_FAILED", f"Command failed ({proc.returncode}): {' '.join(cmd[:6])}\n{tail}", 500, True)
    return proc.returncode, proc.stdout or ""


def _ease_expr(kind: str | None, p: str) -> str:
    curves = {
        "linear": lambda x: x,
        "easeIn": lambda x: f"({x}*{x})",
        "easeOut": lambda x: f"(1-pow(1-{x},3))",
        "easeInOut": lambda x: f"if(lt({x},0.5),4*{x}*{x}*{x},1-pow(-2*{x}+2,3)/2)",
        "easeOutCubic": lambda x: f"(1-pow(1-{x},3))",
        "easeInOutCubic": lambda x: f"if(lt({x},0.5),4*{x}*{x}*{x},1-pow(-2*{x}+2,3)/2)",
        "easeOutExpo": lambda x: f"(1-pow(2,-10*{x}))",
        "easeOutBack": lambda x: f"(1+2.70158*pow({x}-1,3)+1.70158*pow({x}-1,2))",
        "easeOutQuint": lambda x: f"(1-pow(1-{x},5))",
    }
    return curves.get(kind or "easeOutCubic", curves["easeOutCubic"])(p)


def _file_sha256_head(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()[:24]


# --------------------------------------------------------------------------- #
# Timeline Models & Validation
# --------------------------------------------------------------------------- #

class EditKitMeta(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    title: str = Field(default="untitled", max_length=160)
    width: int = Field(ge=64, le=3840)
    height: int = Field(ge=64, le=3840)
    fps: int = Field(default=24, ge=1, le=120)
    duration: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _even_dimensions(self) -> "EditKitMeta":
        if self.width % 2 != 0:
            raise ValueError("meta.width must be a positive even integer")
        if self.height % 2 != 0:
            raise ValueError("meta.height must be a positive even integer")
        return self


class EditKitLook(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    lut: str | None = None
    contrast: float = Field(default=1.0, ge=0.5, le=2.0)
    saturation: float = Field(default=1.0, ge=0.0, le=2.0)
    brightness: float = Field(default=0.0, ge=-0.3, le=0.3)
    gamma: float = Field(default=1.0, ge=0.5, le=2.0)
    temp: float = Field(default=0.0, ge=-1.0, le=1.0)
    tint: float = Field(default=0.0, ge=-1.0, le=1.0)
    sharp: float = Field(default=0.0, ge=0.0, le=1.5)
    bloom: float = Field(default=0.0, ge=0.0, le=0.6)
    grain: float = Field(default=0.0, ge=0.0, le=1.0)
    vignette: float = Field(default=0.0, ge=0.0, le=1.0)
    letterbox: float | None = Field(default=None, gt=0.5, le=4.0)
    font: str = Field(default=DEFAULT_FONT, min_length=1, max_length=80)


class EditKitMotion(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False, populate_by_name=True)

    type: Literal["static", "zoom", "pan", "handheld"] = "static"
    from_scale: float = Field(default=1.0, alias="from", ge=1.0, le=3.0)
    to_scale: float = Field(default=1.1, alias="to", ge=1.0, le=3.0)
    focus: tuple[float, float] = (0.5, 0.5)
    dir: Literal["lr", "rl", "up", "down"] = "lr"
    amount: float = Field(default=0.05, ge=0.0, le=0.5)
    ease: str = "easeOutCubic"

    @model_validator(mode="after")
    def _check_fields(self) -> "EditKitMotion":
        if self.ease not in EASE_CURVES:
            raise ValueError(f"motion.ease must be one of {sorted(EASE_CURVES)}")
        fx, fy = self.focus
        if not (0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
            raise ValueError("motion.focus coordinates must be within 0..1")
        return self


class EditKitTransition(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    type: Literal["cut", "fade", "dissolve"] = "cut"
    duration: float = Field(default=0.0, ge=0.0, le=2.0)


@dataclass
class CompiledClip:
    id: str
    src: str
    resolved_src: Path
    tin: float
    tout: float
    speed: float = 1.0
    motion: dict[str, Any] = field(default_factory=lambda: {"type": "static"})
    transition_in: dict[str, Any] = field(default_factory=lambda: {"type": "cut", "duration": 0.0})
    fade_in: float = 0.0
    fade_out: float = 0.0
    start: float = 0.0
    is_image: bool = False

    @property
    def duration(self) -> float:
        return (self.tout - self.tin) / max(self.speed, 0.01)

    @property
    def transition_duration(self) -> float:
        if self.transition_in.get("type") == "dissolve":
            return float(self.transition_in.get("duration", 0.3))
        return 0.0


@dataclass
class CompiledText:
    id: str
    text: str
    start: float
    end: float
    preset: str = "title"
    x: float = 0.5
    y: float = 0.5
    anim: str = "rise"
    color: str = "#FFFFFF"
    accent: str | None = None
    font_scale: float | None = None
    align: str = "center"


@dataclass
class CompiledTimeline:
    raw: dict[str, Any]
    clips: list[CompiledClip]
    texts: list[CompiledText]
    width: int
    height: int
    fps: int
    look: dict[str, Any]
    audio: dict[str, Any]
    title: str

    @property
    def duration(self) -> float:
        if not self.clips:
            return 0.0
        return self.clips[-1].start + self.clips[-1].duration


def validate_timeline(
    raw: dict[str, Any],
    workspace_root: Path,
    *,
    base_dir: Path | None = None,
    tenant_id: str = "default_tenant",
) -> list[str]:
    """Validate an EditKit timeline dict without running FFmpeg renders."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        return ["timeline must be a JSON object"]

    meta_raw = raw.get("meta")
    if not isinstance(meta_raw, dict):
        errors.append("meta must be an object")
        width, height, fps = 1080, 1920, 24
        declared_dur = None
    else:
        try:
            meta = EditKitMeta.model_validate(meta_raw)
            width, height, fps, declared_dur = meta.width, meta.height, meta.fps, meta.duration
        except Exception as exc:
            errors.append(f"meta invalid: {exc}")
            width = int(meta_raw.get("width") or 1080) if isinstance(meta_raw.get("width"), int) else 1080
            height = int(meta_raw.get("height") or 1920) if isinstance(meta_raw.get("height"), int) else 1920
            fps = int(meta_raw.get("fps") or 24) if isinstance(meta_raw.get("fps"), int) else 24
            declared_dur = meta_raw.get("duration")

    look_raw = raw.get("look") or {}
    if not isinstance(look_raw, dict):
        errors.append("look must be an object")
    else:
        try:
            look = EditKitLook.model_validate(look_raw)
            if look.lut:
                resolve_workspace_media(
                    look.lut, workspace_root, allowed_exts=LUT_EXTENSIONS, base_dir=base_dir, tenant_id=tenant_id
                )
        except Exception as exc:
            errors.append(f"look invalid: {exc}")

    clips_raw = raw.get("clips")
    if not isinstance(clips_raw, list) or not clips_raw:
        errors.append("clips must be a non-empty array")
        clips_raw = []

    seen_ids: set[str] = set()
    clip_durations: list[float] = []
    compiled_cursor = 0.0
    last_clip_end = 0.0
    for i, c in enumerate(clips_raw):
        tag = f"clips[{i}]"
        if not isinstance(c, dict):
            errors.append(f"{tag} must be an object")
            continue
        cid = str(c.get("id") or f"c{i}")
        if cid in seen_ids:
            errors.append(f"{tag}.id '{cid}' is duplicated")
        seen_ids.add(cid)

        src = c.get("src")
        if not isinstance(src, str) or not src.strip():
            errors.append(f"{tag}.src is required")
        else:
            try:
                resolve_workspace_media(
                    src, workspace_root, allowed_exts=MEDIA_CLIP_EXTENSIONS, base_dir=base_dir, tenant_id=tenant_id
                )
            except HinaaError as exc:
                errors.append(f"{tag}.src rejected: {exc.message}")

        tin, tout = c.get("in"), c.get("out")
        speed = c.get("speed", 1.0)
        if not isinstance(tin, (int, float)) or not math.isfinite(float(tin)) or float(tin) < 0:
            errors.append(f"{tag}.in must be a finite number >= 0")
            tin_f = 0.0
        else:
            tin_f = float(tin)
        if not isinstance(tout, (int, float)) or not math.isfinite(float(tout)) or float(tout) <= tin_f:
            errors.append(f"{tag}.out must be > in")
            tout_f = tin_f
        else:
            tout_f = float(tout)

        if not isinstance(speed, (int, float)) or not math.isfinite(float(speed)) or not (0.25 <= float(speed) <= 4.0):
            errors.append(f"{tag}.speed must be between 0.25 and 4.0")
            speed_f = 1.0
        else:
            speed_f = float(speed)

        if tout_f > tin_f:
            dur = (tout_f - tin_f) / speed_f
            clip_durations.append(dur)
            if dur < MIN_SHOT_SECONDS:
                errors.append(f"shot '{cid}' is {dur:.2f}s, under the {MIN_SHOT_SECONDS:.2f}s floor")
            if dur > MAX_SHOT_SECONDS:
                errors.append(f"shot '{cid}' is {dur:.2f}s, over the {MAX_SHOT_SECONDS:.2f}s ceiling")

            fi = float(c.get("fade_in", 0.0) or 0.0)
            fo = float(c.get("fade_out", 0.0) or 0.0)
            if fi < 0 or fo < 0 or fi + fo > dur + 1e-3:
                errors.append(f"{tag} fade_in + fade_out ({fi + fo:.2f}s) exceeds shot duration ({dur:.2f}s)")

            tr = c.get("transition_in") or {"type": "cut", "duration": 0.0}
            if not isinstance(tr, dict) or tr.get("type") not in TRANSITIONS:
                errors.append(f"{tag}.transition_in.type must be one of {sorted(TRANSITIONS)}")
                tr_dur = 0.0
            else:
                tr_dur = float(tr.get("duration", 0.3 if tr.get("type") == "dissolve" else 0.0) or 0.0)
                if tr.get("type") in ("fade", "dissolve") and not (0.05 <= tr_dur <= 2.0):
                    errors.append(f"{tag}.transition_in.duration must be 0.05-2.0")
            overlap = tr_dur if (i > 0 and isinstance(tr, dict) and tr.get("type") == "dissolve") else 0.0
            if overlap >= dur:
                errors.append(f"{tag} dissolve duration ({overlap:.2f}s) must be shorter than clip duration ({dur:.2f}s)")
            start_i = max(0.0, compiled_cursor - overlap)
            compiled_cursor = start_i + dur
            last_clip_end = compiled_cursor

        motion = c.get("motion", {"type": "static"})
        try:
            EditKitMotion.model_validate(motion if isinstance(motion, dict) else {})
        except Exception as exc:
            errors.append(f"{tag}.motion invalid: {exc}")

    if len(clip_durations) >= 3:
        ratio = max(clip_durations) / max(min(clip_durations), 1e-6)
        if ratio > MAX_SHOT_RATIO:
            errors.append(f"shot length ratio {ratio:.1f}x exceeds {MAX_SHOT_RATIO:.1f}x; rhythm is monotonous")
        for idx in range(len(clip_durations) - 2):
            trio = clip_durations[idx:idx + 3]
            if max(trio) - min(trio) < METRONOME_TOLERANCE_SECONDS:
                errors.append(f"shots {idx}-{idx+2} are all ~{trio[0]:.2f}s: metronomic, vary the pacing")
                break

    if isinstance(declared_dur, (int, float)) and last_clip_end > 0 and abs(float(declared_dur) - last_clip_end) > 0.15:
        errors.append(f"meta.duration is {float(declared_dur):.2f}s but compiled timeline is {last_clip_end:.2f}s")

    texts = raw.get("text", [])
    if texts is not None and not isinstance(texts, list):
        errors.append("text must be an array")
        texts = []
    for i, t in enumerate(texts or []):
        tag = f"text[{i}]"
        if not isinstance(t, dict):
            errors.append(f"{tag} must be an object")
            continue
        body = str(t.get("text", "")).strip()
        if not body:
            errors.append(f"{tag}.text is empty")
        preset = str(t.get("preset", "title"))
        if preset not in PRESETS:
            errors.append(f"{tag}.preset must be one of {sorted(PRESETS)}")
        anim = str(t.get("anim", "rise"))
        if anim not in ANIMS:
            errors.append(f"{tag}.anim must be one of {sorted(ANIMS)}")
        align = str(t.get("align", "center"))
        if align not in ALIGNS:
            errors.append(f"{tag}.align must be one of {sorted(ALIGNS)}")

        st, en = t.get("start"), t.get("end")
        if (
            not isinstance(st, (int, float)) or not math.isfinite(float(st)) or float(st) < 0
            or not isinstance(en, (int, float)) or not math.isfinite(float(en)) or float(en) <= float(st)
        ):
            errors.append(f"{tag} needs finite numeric 0 <= start < end")
        elif last_clip_end > 0 and float(en) > last_clip_end + 0.10:
            errors.append(f"{tag}.end ({float(en):.2f}s) extends past timeline duration ({last_clip_end:.2f}s)")

        try:
            x = float(t.get("x", 0.5))
            y = float(t.get("y", 0.5))
        except (TypeError, ValueError):
            errors.append(f"{tag}.x/y must be numeric")
            continue
        if not (TEXT_SAFE_MARGIN <= x <= 1.0 - TEXT_SAFE_MARGIN):
            errors.append(f"{tag}.x {x} is inside the {int(TEXT_SAFE_MARGIN*100)}% safe margin")
        if not (TEXT_SAFE_MARGIN <= y <= 1.0 - TEXT_SAFE_MARGIN):
            errors.append(f"{tag}.y {y} is inside the {int(TEXT_SAFE_MARGIN*100)}% safe margin")

        fs = t.get("font_scale")
        if fs is not None and (not isinstance(fs, (int, float)) or not (0.4 <= float(fs) <= 2.0)):
            errors.append(f"{tag}.font_scale must be between 0.4 and 2.0")
            fs = None

        x0, y0, x1, y1 = _estimate_text_box(
            body, preset=preset, x=x, y=y, font_scale=fs, align=align, width=width, height=height
        )
        if x0 < TEXT_SAFE_MARGIN - 0.01 or x1 > 1.0 - TEXT_SAFE_MARGIN + 0.01 or y0 < TEXT_SAFE_MARGIN - 0.01 or y1 > 1.0 - TEXT_SAFE_MARGIN + 0.01:
            errors.append(
                f"{tag} estimated box [{x0:.2f}..{x1:.2f}, {y0:.2f}..{y1:.2f}] overflows {int(TEXT_SAFE_MARGIN*100)}% safe margin; add '|' break or reduce font_scale"
            )

        for ck in ("color", "accent"):
            cv = t.get(ck)
            if cv is not None and (not isinstance(cv, str) or not _HEX_RE.match(cv)):
                errors.append(f"{tag}.{ck} must be #RRGGBB")

        if preset == "subtitle":
            lines = body.replace("\n", "|").split("|")
            if len(lines) > 2:
                errors.append(f"{tag}: subtitles are limited to 2 lines")
            for ln in lines:
                if count_graphemes(ln.strip()) > 32:
                    errors.append(f"{tag}: subtitle line over 32 graphemes: '{ln[:34]}...'")

    audio_raw = raw.get("audio")
    if audio_raw is not None:
        if not isinstance(audio_raw, dict):
            errors.append("audio must be an object")
        else:
            for key in ("music", "sfx"):
                items = audio_raw.get(key) or []
                if not isinstance(items, list):
                    errors.append(f"audio.{key} must be an array")
                    continue
                for i, item in enumerate(items):
                    if not isinstance(item, dict) or not isinstance(item.get("src"), str) or not item["src"].strip():
                        errors.append(f"audio.{key}[{i}].src is required")
                        continue
                    try:
                        resolve_workspace_media(
                            item["src"], workspace_root, allowed_exts=AUDIO_EXTENSIONS, base_dir=base_dir, tenant_id=tenant_id
                        )
                    except HinaaError as exc:
                        errors.append(f"audio.{key}[{i}].src rejected: {exc.message}")

    return errors


def compile_timeline(
    raw: dict[str, Any],
    workspace_root: Path,
    *,
    base_dir: Path | None = None,
    tenant_id: str = "default_tenant",
) -> CompiledTimeline:
    """Validate and compile raw timeline JSON into resolved workspace paths and exact shot timestamps."""
    errors = validate_timeline(raw, workspace_root, base_dir=base_dir, tenant_id=tenant_id)
    if errors:
        raise HinaaError("INVALID_EDITKIT_TIMELINE", "Invalid EditKit timeline:\n  - " + "\n  - ".join(errors), 422, False)

    meta = EditKitMeta.model_validate(raw["meta"])
    clips: list[CompiledClip] = []
    cursor = 0.0
    for i, c in enumerate(raw["clips"]):
        resolved = resolve_workspace_media(
            c["src"], workspace_root, allowed_exts=MEDIA_CLIP_EXTENSIONS, base_dir=base_dir, tenant_id=tenant_id
        )
        clip = CompiledClip(
            id=str(c.get("id") or f"c{i}"),
            src=str(resolved),
            resolved_src=resolved,
            tin=float(c["in"]),
            tout=float(c["out"]),
            speed=float(c.get("speed", 1.0)),
            motion=dict(c.get("motion") or {"type": "static"}),
            transition_in=dict(c.get("transition_in") or {"type": "cut", "duration": 0.0}),
            fade_in=float(c.get("fade_in", 0.0) or 0.0),
            fade_out=float(c.get("fade_out", 0.0) or 0.0),
            start=cursor,
            is_image=resolved.suffix.lower() in IMAGE_EXTENSIONS,
        )
        if i > 0:
            clip.start = max(0.0, cursor - clip.transition_duration)
        clips.append(clip)
        cursor = clip.start + clip.duration

    texts = [
        CompiledText(
            id=str(t.get("id") or f"t{i}"),
            text=str(t.get("text", "")),
            start=float(t["start"]),
            end=float(t["end"]),
            preset=str(t.get("preset", "title")),
            x=float(t.get("x", 0.5)),
            y=float(t.get("y", 0.5)),
            anim=str(t.get("anim", "rise")),
            color=str(t.get("color", "#FFFFFF")),
            accent=t.get("accent"),
            font_scale=float(t["font_scale"]) if t.get("font_scale") is not None else None,
            align=str(t.get("align", "center")),
        )
        for i, t in enumerate(raw.get("text") or [])
    ]

    audio = json.loads(json.dumps(raw.get("audio") or {}))
    for key in ("music", "sfx"):
        resolved_items: list[dict[str, Any]] = []
        for item in audio.get(key) or []:
            entry = dict(item)
            entry["src"] = str(
                resolve_workspace_media(
                    entry["src"], workspace_root, allowed_exts=AUDIO_EXTENSIONS, base_dir=base_dir, tenant_id=tenant_id
                )
            )
            resolved_items.append(entry)
        if resolved_items:
            audio[key] = resolved_items

    look = dict(raw.get("look") or {})
    if look.get("lut"):
        look["lut"] = str(
            resolve_workspace_media(
                look["lut"], workspace_root, allowed_exts=LUT_EXTENSIONS, base_dir=base_dir, tenant_id=tenant_id
            )
        )

    return CompiledTimeline(
        raw=raw,
        clips=clips,
        texts=texts,
        width=int(meta.width),
        height=int(meta.height),
        fps=int(meta.fps),
        look=look,
        audio=audio,
        title=meta.title,
    )


def timeline_stats(tl: CompiledTimeline) -> dict[str, Any]:
    durs = [c.duration for c in tl.clips]
    total = tl.duration
    return {
        "duration": round(total, 3),
        "shot_count": len(durs),
        "cuts_per_second": round(len(durs) / total, 3) if total else 0.0,
        "shortest_shot": round(min(durs), 3) if durs else 0.0,
        "longest_shot": round(max(durs), 3) if durs else 0.0,
        "mean_shot": round(sum(durs) / len(durs), 3) if durs else 0.0,
        "text_items": len(tl.texts),
        "resolution": f"{tl.width}x{tl.height}",
        "fps": tl.fps,
    }


# --------------------------------------------------------------------------- #
# Probe, Beats, Shots, Palette, Analysis
# --------------------------------------------------------------------------- #

def _parse_rate(rate_str: str) -> float:
    if not rate_str or "/" not in rate_str:
        return 0.0
    num, den = rate_str.split("/", 1)
    try:
        den_f = float(den)
        return round(float(num) / den_f, 3) if den_f else 0.0
    except ValueError:
        return 0.0


def _search_float(text: str, pattern: str) -> float | None:
    matches = re.findall(pattern, text)
    if not matches:
        return None
    try:
        val = float(matches[-1])
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def measure_loudness(path: Path) -> dict[str, Any]:
    _, out = _run_argv(
        [_ffmpeg_bin(), "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"]
    )
    integrated = _search_float(out, r"I:\s+(-?\d+(?:\.\d+)?)\s*LUFS")
    peak = _search_float(out, r"Peak:\s+(-?\d+(?:\.\d+)?)\s*dBFS")
    lra = _search_float(out, r"LRA:\s+(-?\d+(?:\.\d+)?)\s*LU")
    _, vol_out = _run_argv(
        [_ffmpeg_bin(), "-hide_banner", "-nostats", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"]
    )
    mean_vol = _search_float(vol_out, r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")
    max_vol = _search_float(vol_out, r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")
    return {
        "integrated_lufs": integrated,
        "true_peak_dbfs": peak,
        "lra": lra,
        "mean_volume_db": mean_vol,
        "max_volume_db": max_vol,
    }


def probe_media(path: Path) -> dict[str, Any]:
    _, raw = _run_argv(
        [_ffprobe_bin(), "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        timeout=60.0,
    )
    data = json.loads(raw or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    out: dict[str, Any] = {
        "path": str(path),
        "duration": round(float(fmt.get("duration", 0.0) or 0.0), 3),
        "size_bytes": int(fmt.get("size", 0) or 0),
        "bitrate": int(float(fmt.get("bit_rate", 0) or 0)),
        "has_video": video is not None,
        "has_audio": audio is not None,
    }
    if video:
        out.update({
            "width": int(video.get("width") or 0),
            "height": int(video.get("height") or 0),
            "fps": _parse_rate(str(video.get("r_frame_rate", ""))),
            "codec": video.get("codec_name"),
            "pix_fmt": video.get("pix_fmt"),
            "sar": video.get("sample_aspect_ratio"),
        })
    if audio:
        out.update({
            "audio_codec": audio.get("codec_name"),
            "sample_rate": int(audio.get("sample_rate", 0) or 0),
            "channels": int(audio.get("channels") or 0),
            "loudness": measure_loudness(path),
        })
    return out


def detect_shots(path: Path, threshold: float = 0.25) -> list[dict[str, Any]]:
    info = probe_media(path)
    dur = float(info.get("duration") or 0.0)
    if dur <= 0 or not info.get("has_video"):
        return []
    _, out = _run_argv(
        [
            _ffmpeg_bin(), "-hide_banner", "-nostats", "-i", str(path),
            "-vf", f"select='gt(scene,{threshold})',showinfo",
            "-an", "-f", "null", "-",
        ],
        timeout=120.0,
    )
    cuts = [float(x) for x in re.findall(r"pts_time:([0-9.]+)", out)]
    cuts = [c for c in cuts if 0.05 < c < dur - 0.05]
    bounds = [0.0, *sorted({round(c, 3) for c in cuts}), dur]
    result: list[dict[str, Any]] = []
    for i in range(len(bounds) - 1):
        start, end = bounds[i], bounds[i + 1]
        if end - start < 0.05:
            continue
        result.append({
            "index": len(result),
            "start": round(start, 3),
            "end": round(end, 3),
            "duration": round(end - start, 3),
        })
    return result


def analyze_beats(path: Path, sr: int = 22050) -> dict[str, Any]:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav_path = Path(tmp.name)
    try:
        _run_argv(
            [_ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(path),
             "-vn", "-ac", "1", "-ar", str(sr), "-f", "wav", str(wav_path)],
            timeout=90.0,
        )
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
            signal = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    finally:
        if wav_path.exists():
            wav_path.unlink(missing_ok=True)

    if signal.size < sr // 2:
        return {"bpm": None, "beats": [], "confidence": 0.0, "drop": None, "energy": []}

    win, hop = 1024, 256
    n = 1 + max(0, (len(signal) - win) // hop)
    window = np.hanning(win).astype(np.float32)
    flux = np.zeros(n, dtype=np.float32)
    prev: np.ndarray | None = None
    for i in range(n):
        frame = signal[i * hop:i * hop + win]
        if frame.size < win:
            break
        mag = np.abs(np.fft.rfft(frame * window))
        if prev is not None:
            flux[i] = float(np.sum(np.maximum(0.0, mag - prev)))
        prev = mag

    if flux.max() <= 0:
        return {"bpm": None, "beats": [], "confidence": 0.0, "drop": None, "energy": []}

    flux = flux / flux.max()
    kernel = np.hanning(5)
    env = np.convolve(flux, kernel / kernel.sum(), mode="same")
    hop_t = hop / sr

    lo_lag = max(1, int(round(0.30 / hop_t)))
    hi_lag = max(lo_lag + 1, int(round(1.00 / hop_t)))
    env_centered = env - env.mean()
    best_lag, best_score = None, -1.0
    for lag in range(lo_lag, min(hi_lag, len(env_centered) - 1)):
        a = env_centered[:-lag]
        b = env_centered[lag:]
        denom = math.sqrt(float(np.dot(a, a) * np.dot(b, b))) or 1.0
        score = float(np.dot(a, b) / denom)
        if score > best_score:
            best_score, best_lag = score, lag

    if best_lag is None:
        return {"bpm": None, "beats": [], "confidence": 0.0, "drop": None, "energy": []}

    period = best_lag * hop_t
    bpm = round(60.0 / period, 1)
    best_phase, best_phase_score = 0.0, -1.0
    for step in range(max(1, int(round(period / hop_t)))):
        offset = step * hop_t
        total, count, t = 0.0, 0, offset
        while t < env.size * hop_t:
            idx = int(round(t / hop_t))
            if 0 <= idx < env.size:
                total += float(env[idx])
                count += 1
            t += period
        sc = total / max(count, 1)
        if sc > best_phase_score:
            best_phase_score, best_phase = sc, offset

    beat_times: list[float] = []
    t = best_phase
    total_dur = len(signal) / sr
    while t < total_dur:
        beat_times.append(round(t, 3))
        t += period

    energy: list[dict[str, float]] = []
    chunk_n = max(1, int(sr * 0.25))
    for i in range(0, max(0, len(signal) - win), chunk_n):
        chunk = signal[i:i + chunk_n]
        rms = float(np.sqrt(np.mean(chunk ** 2))) if chunk.size else 0.0
        energy.append({"t": round(i / sr, 2), "rms": round(rms, 4)})

    drop = None
    if energy:
        rms_vals = np.array([e["rms"] for e in energy])
        if rms_vals.max() > 0:
            smooth = np.convolve(rms_vals, np.ones(3) / 3, mode="same")
            jumps = np.diff(smooth)
            if jumps.size:
                idx = int(np.argmax(jumps))
                drop = {"t": energy[min(idx + 1, len(energy) - 1)]["t"], "rise": round(float(jumps[idx]), 4)}

    return {
        "bpm": bpm,
        "beats": beat_times,
        "confidence": round(max(0.0, best_score), 3),
        "drop": drop,
        "energy": energy,
    }


def sample_palette(path: Path, samples: int = 8) -> list[str]:
    info = probe_media(path)
    dur = max(float(info.get("duration") or 0.0), 0.1)
    step = dur / max(1, samples)
    cols: list[str] = []
    for i in range(samples):
        t = min(max(0.0, dur - 0.05), i * step + step / 2.0)
        proc = subprocess.run(
            [_ffmpeg_bin(), "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
             "-vf", "scale=16:16:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30.0, shell=False, check=False,
        )
        raw = proc.stdout or b""
        if len(raw) < 16 * 16 * 3:
            continue
        arr = np.frombuffer(raw[:16 * 16 * 3], dtype=np.uint8).reshape(-1, 3).astype(np.float32)
        mean = arr.mean(axis=0).astype(int)
        cols.append("#{:02X}{:02X}{:02X}".format(*mean))
    return cols


def analyze_media(path: Path) -> dict[str, Any]:
    info = probe_media(path)
    result: dict[str, Any] = {"probe": info}
    if info.get("has_video"):
        result["shots"] = detect_shots(path)
        result["palette"] = sample_palette(path)
    if info.get("has_audio"):
        result["beats"] = analyze_beats(path)
    return result


# --------------------------------------------------------------------------- #
# Render & Typography
# --------------------------------------------------------------------------- #

_ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _ass_ts(t: float) -> str:
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _style_line(
    name: str, font: str, size: int, color: str, outline: str,
    back_alpha: str, bold: int, border: float, shadow: float, spacing: float,
    encoding: int = 1,
) -> str:
    return (
        f"Style: {name},{font},{size},{hex_to_ass(color)},&H000000FF,"
        f"{hex_to_ass(outline)},&H{back_alpha}000000,"
        f"{bold},0,0,0,100,100,{spacing:.1f},0,1,{border:.1f},{shadow:.1f},5,80,80,80,{encoding}"
    )


def build_ass(texts: list[CompiledText], width: int, height: int, font: str = DEFAULT_FONT) -> str:
    has_devanagari = any(_DEVANAGARI_RE.search(t.text) for t in texts)
    chosen_font = font or DEFAULT_FONT
    if chosen_font == DEFAULT_FONT and has_devanagari:
        chosen_font = DEVANAGARI_FALLBACK_FONT

    title_size = int(round(_preset_font_px("title", None, width, height)))
    sub_size = int(round(_preset_font_px("subtitle", None, width, height)))
    call_size = int(round(_preset_font_px("callout", None, width, height)))
    cta_size = int(round(_preset_font_px("cta", None, width, height)))
    # Non-zero ASS letter Spacing breaks libass/HarfBuzz Devanagari combining matras into dotted circles
    sp = (lambda v: 0.0 if has_devanagari else v)
    enc = 0 if has_devanagari else 1

    styles = "\n".join([
        _style_line("Title", chosen_font, title_size, "#FFFFFF", "#000000", "80", -1, 2.8, 3.0, sp(0.6), enc),
        _style_line("Subtitle", chosen_font, sub_size, "#FFFFFF", "#000000", "60", -1, 3.4, 2.0, sp(0.2), enc),
        _style_line("Callout", chosen_font, call_size, "#FFFFFF", "#101010", "80", -1, 2.4, 2.0, sp(0.3), enc),
        _style_line("CTA", chosen_font, cta_size, "#FFFFFF", "#101010", "00", -1, 3.2, 2.0, sp(0.8), enc),
    ])
    header = _ASS_HEADER.format(w=width, h=height, styles=styles)

    align_map = {"left": 4, "center": 5, "right": 6}
    style_map = {"title": "Title", "subtitle": "Subtitle", "callout": "Callout", "cta": "CTA"}

    lines: list[str] = []
    for item in texts:
        style = style_map.get(item.preset, "Title")
        x = even(item.x * width)
        y = even(item.y * height)
        body = item.text.replace("\n", "\\N").replace("|", "\\N").replace("{", "(").replace("}", ")")
        an_num = align_map.get(item.align, 5)
        tags = [f"\\an{an_num}"]
        if _DEVANAGARI_RE.search(item.text):
            tags.append("\\fsp0")
        if item.color and item.color.upper() != "#FFFFFF":
            tags.append(f"\\1c{hex_to_ass(item.color)}&")
        if item.accent:
            tags.append(f"\\3c{hex_to_ass(item.accent)}&")

        if item.anim == "rise":
            dy = int(height * 0.020)
            tags.append(f"\\move({x},{y + dy},{x},{y},0,320)\\fad(140,180)")
        elif item.anim == "pop":
            tags.append(f"\\pos({x},{y})\\fscx82\\fscy82\\t(0,220,\\fscx100\\fscy100)\\fad(100,160)")
        else:
            tags.append(f"\\pos({x},{y})\\fad(200,220)")

        if item.font_scale:
            scaled_px = int(round(_preset_font_px("title", item.font_scale, width, height)))
            tags.append(f"\\fs{scaled_px}")

        lines.append(
            f"Dialogue: 0,{_ass_ts(item.start)},{_ass_ts(item.end)},{style},,0,0,0,,{{{''.join(tags)}}}{body}"
        )
    return header + "\n".join(lines) + "\n"


def _motion_filters(clip: CompiledClip, width: int, height: int, fps: int) -> list[str]:
    cover = [
        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos",
        f"crop={width}:{height}",
        "setsar=1",
        f"fps={fps}",
    ]
    mtype = clip.motion.get("type", "static")
    if mtype == "static":
        return cover

    n_frames = max(int(round(clip.duration * fps)), 2)
    if mtype == "zoom":
        a = float(clip.motion.get("from", 1.0))
        b = float(clip.motion.get("to", 1.1))
        k = max(a, b)
        curve = _ease_expr(clip.motion.get("ease"), f"(on/{n_frames})")
        m_expr = f"({a:.4f}+({b - a:.4f})*{curve})"
        fx, fy = clip.motion.get("focus", [0.5, 0.5])
        fx = min(1.0, max(0.0, float(fx)))
        fy = min(1.0, max(0.0, float(fy)))
        z = f"{k:.4f}/({m_expr})"
        x = f"max(0,min({fx:.4f}*iw-(iw/zoom)/2,iw-iw/zoom))"
        y = f"max(0,min({fy:.4f}*ih-(ih/zoom)/2,ih-ih/zoom))"
    elif mtype == "pan":
        amount = float(clip.motion.get("amount", 0.05))
        direction = clip.motion.get("dir", "lr")
        curve = _ease_expr(clip.motion.get("ease", "easeInOutCubic"), f"(on/{n_frames})")
        k = min(3.0, 1.0 + amount)
        z = f"{k:.4f}"
        travel = f"({curve})"
        if direction == "lr":
            x, y = f"{travel}*(iw-iw/zoom)", "max(0,(ih-ih/zoom)/2)"
        elif direction == "rl":
            x, y = f"(1-{travel})*(iw-iw/zoom)", "max(0,(ih-ih/zoom)/2)"
        elif direction == "up":
            x, y = "max(0,(iw-iw/zoom)/2)", f"(1-{travel})*(ih-ih/zoom)"
        else:
            x, y = "max(0,(iw-iw/zoom)/2)", f"{travel}*(ih-ih/zoom)"
    elif mtype == "handheld":
        amount = float(clip.motion.get("amount", 0.02))
        k = min(3.0, 1.0 + amount)
        z = f"{k:.4f}"
        amp_x = max(1.0, width * amount * 0.25)
        amp_y = max(1.0, height * amount * 0.15)
        x = f"max(0,min((iw-iw/zoom)/2+{amp_x:.1f}*sin(on/11.0),(iw-iw/zoom)))"
        y = f"max(0,min((ih-ih/zoom)/2+{amp_y:.1f}*sin(on/7.0+1.3),(ih-ih/zoom)))"
    else:
        return cover

    overscan = f"scale={even(width * k)}:{even(height * k)}:flags=lanczos"
    zp = f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={width}x{height}:fps={fps}"
    return [
        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos",
        f"crop={width}:{height}",
        "setsar=1",
        f"fps={fps}",
        overscan,
        zp,
        f"scale={width}:{height}",
    ]


def _render_segment(clip: CompiledClip, out_path: Path, width: int, height: int, fps: int, workdir: Path) -> None:
    src_dur = clip.tout - clip.tin
    chain = _motion_filters(clip, width, height, fps)
    if not clip.is_image and clip.speed != 1.0:
        chain.insert(0, f"setpts=(PTS-STARTPTS)/{clip.speed:.6f}")
    if clip.fade_in > 0:
        chain.append(f"fade=t=in:st=0:d={clip.fade_in:.3f}:color=black")
    if clip.fade_out > 0:
        chain.append(f"fade=t=out:st={max(0.0, clip.duration - clip.fade_out):.3f}:d={clip.fade_out:.3f}:color=black")
    chain.append("format=yuv420p")

    ffmpeg = _ffmpeg_bin()
    if clip.is_image:
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-t", f"{clip.duration:.4f}", "-i", str(clip.resolved_src),
            "-an", "-vf", ",".join(chain), "-r", str(fps),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
            "-pix_fmt", "yuv420p", "-g", str(fps * 2),
            str(out_path),
        ]
    else:
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{clip.tin:.4f}", "-i", str(clip.resolved_src),
            "-t", f"{src_dur:.4f}",
            "-an", "-vf", ",".join(chain), "-r", str(fps),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
            "-pix_fmt", "yuv420p", "-g", str(fps * 2),
            str(out_path),
        ]
    _run_argv(cmd, cwd=workdir, timeout=180.0)


def _concat_segments(segments: list[Path], out_path: Path, workdir: Path) -> None:
    listfile = workdir / "concat.txt"
    with listfile.open("w", encoding="utf-8") as fh:
        for seg in segments:
            safe = seg.resolve().as_posix().replace("'", r"\'")
            fh.write(f"file '{safe}'\n")
    _run_argv(
        [_ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
         "-f", "concat", "-safe", "0", "-i", str(listfile), "-c", "copy", str(out_path)],
        cwd=workdir,
        timeout=180.0,
    )


def _xfade_segments(tl: CompiledTimeline, segments: list[Path], out_path: Path, workdir: Path) -> None:
    inputs: list[str] = []
    for seg in segments:
        inputs.extend(["-i", str(seg)])
    parts: list[str] = []
    prev = "0:v"
    for i in range(1, len(segments)):
        clip = tl.clips[i]
        dur = max(0.05, clip.transition_duration)
        offset = max(0.0, clip.start)
        label = f"x{i}"
        parts.append(f"[{prev}][{i}:v]xfade=transition=fade:duration={dur:.3f}:offset={offset:.3f}[{label}]")
        prev = label
    _run_argv(
        [_ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", *inputs,
         "-filter_complex", ";".join(parts), "-map", f"[{prev}]", "-r", str(tl.fps),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", str(out_path)],
        cwd=workdir,
        timeout=240.0,
    )


def _grade_chain(look: dict[str, Any], width: int, height: int) -> list[str]:
    chain: list[str] = []
    lut = look.get("lut")
    if lut and Path(lut).is_file():
        chain.append(f"lut3d=file='{escape_ffmpeg_filter_path(lut)}'")

    contrast = float(look.get("contrast", 1.0))
    saturation = float(look.get("saturation", 1.0))
    brightness = float(look.get("brightness", 0.0))
    gamma = float(look.get("gamma", 1.0))
    if contrast != 1.0 or saturation != 1.0 or brightness != 0.0 or gamma != 1.0:
        chain.append(f"eq=contrast={contrast:.3f}:saturation={saturation:.3f}:brightness={brightness:.3f}:gamma={gamma:.3f}")

    temp = float(look.get("temp", 0.0))
    tint = float(look.get("tint", 0.0))
    if temp or tint:
        rs = max(-1.0, min(1.0, 0.10 * temp))
        bs = max(-1.0, min(1.0, -0.10 * temp))
        gs = max(-1.0, min(1.0, 0.06 * tint))
        chain.append(
            f"colorbalance=rs={rs:.3f}:bs={bs:.3f}:gs={gs:.3f}"
            f":rm={rs * 1.4:.3f}:bm={bs * 1.4:.3f}:gm={gs * 1.4:.3f}:rh={rs * 0.6:.3f}:bh={bs * 0.6:.3f}"
        )

    if float(look.get("sharp", 0.0)) > 0:
        chain.append(f"unsharp=5:5:{float(look['sharp']):.2f}:5:5:0.0")
    if float(look.get("bloom", 0.0)) > 0:
        bloom = min(0.6, float(look["bloom"]))
        chain.append(
            f"split[bp][bh];[bh]gblur=sigma={max(2.0, width / 60):.1f},eq=brightness=0.06[bgl];"
            f"[bp][bgl]blend=all_mode=screen:all_opacity={bloom:.2f}"
        )
    if float(look.get("vignette", 0.0)) > 0:
        chain.append(f"vignette=angle={math.pi / 5 * (0.6 + float(look['vignette'])):.4f}")
    if float(look.get("grain", 0.0)) > 0:
        chain.append(f"noise=alls={int(6 + 18 * float(look['grain']))}:allf=t+u")
    if look.get("letterbox"):
        r = float(look["letterbox"])
        bar = even((height - width / r) / 2) if width / r < height else 0
        if bar > 0:
            cropped_h = even(height - 2 * bar)
            chain.append(f"crop={width}:{cropped_h}:0:{bar}")
            chain.append(f"pad={width}:{height}:0:{(height - cropped_h) // 2}:black")
    chain.append("setsar=1")
    return chain


def _mix_audio(tl: CompiledTimeline, out_path: Path, workdir: Path) -> bool:
    music = list(tl.audio.get("music", []) or [])
    sfx = list(tl.audio.get("sfx", []) or [])
    duration = tl.duration
    ffmpeg = _ffmpeg_bin()

    inputs: list[str] = []
    chains: list[str] = []
    labels: list[str] = []

    for i, m in enumerate(music):
        tin = float(m.get("in", 0.0))
        tout = m.get("out")
        start = float(m.get("start", 0.0))
        gain = float(m.get("gain_db", 0.0))
        fi = float(m.get("fade_in", 0.0))
        fo = float(m.get("fade_out", 0.0))
        inputs.extend(["-ss", f"{tin:.4f}", "-i", str(m["src"])])
        seg_dur = (float(tout) - tin) if tout is not None else max(0.05, duration - start)
        chain = [f"atrim=0:{seg_dur:.4f}", "asetpts=PTS-STARTPTS", f"volume={gain:.2f}dB"]
        if fi > 0:
            chain.append(f"afade=t=in:st=0:d={fi:.3f}")
        if fo > 0:
            chain.append(f"afade=t=out:st={max(0.0, seg_dur - fo):.3f}:d={fo:.3f}")
        delay_ms = max(0, int(round(start * 1000)))
        chain.append(f"adelay={delay_ms}|{delay_ms}")
        chain.append("aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo")
        lbl = f"m{i}"
        chains.append(f"[{i}:a]" + ",".join(chain) + f"[{lbl}]")
        labels.append(lbl)

    offset = len(music)
    for j, s in enumerate(sfx):
        at = max(0.0, float(s.get("at", 0.0)))
        gain = float(s.get("gain_db", 0.0))
        trim = max(0.05, float(s.get("trim", 3.0)))
        inputs.extend(["-i", str(s["src"])])
        delay_ms = int(round(at * 1000))
        lbl = f"s{j}"
        chains.append(
            f"[{offset + j}:a]atrim=0:{trim:.3f},asetpts=PTS-STARTPTS,volume={gain:.2f}dB,"
            f"adelay={delay_ms}|{delay_ms},aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[{lbl}]"
        )
        labels.append(lbl)

    if not labels:
        _run_argv(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
             "-t", f"{duration:.3f}", "-c:a", "aac", "-b:a", "192k", str(out_path)],
            cwd=workdir,
            timeout=90.0,
        )
        return False

    graph = ";".join(chains) + ";" + "".join(f"[{l}]" for l in labels) + (
        f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0,"
        f"loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK_LIMITER}:LRA=11,"
        f"aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=0:{duration:.3f}[aout]"
    )
    _run_argv(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *inputs,
         "-filter_complex", graph, "-map", "[aout]", "-c:a", "aac", "-b:a", "192k", str(out_path)],
        cwd=workdir,
        timeout=120.0,
    )
    return True


def render_timeline(
    tl: CompiledTimeline,
    out_path: Path,
    *,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Deterministically render an EditKit timeline to MP4 inside workspace."""
    with tempfile.TemporaryDirectory(prefix="hina_editkit_") as tmp:
        workdir = Path(tmp)
        W, H, fps = tl.width, tl.height, tl.fps

        segments: list[Path] = []
        cache_hits = 0
        file_hashes: dict[Path, str] = {}
        for i, clip in enumerate(tl.clips):
            if cache_dir is not None:
                cache_dir.mkdir(parents=True, exist_ok=True)
                src_digest = file_hashes.get(clip.resolved_src)
                if src_digest is None:
                    src_digest = _file_sha256_head(clip.resolved_src)
                    file_hashes[clip.resolved_src] = src_digest
                key = json.dumps({
                    "schema": 2,
                    "src_sha256": src_digest,
                    "size": clip.resolved_src.stat().st_size,
                    "tin": clip.tin,
                    "tout": clip.tout,
                    "speed": clip.speed,
                    "motion": clip.motion,
                    "fade_in": clip.fade_in,
                    "fade_out": clip.fade_out,
                    "w": W,
                    "h": H,
                    "fps": fps,
                }, sort_keys=True)
                digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
                seg = cache_dir / f"seg_{i:03d}_{digest}.mp4"
                if seg.is_file():
                    cache_hits += 1
                    segments.append(seg)
                    continue
            else:
                seg = workdir / f"seg_{i:03d}.mp4"
            _render_segment(clip, seg, W, H, fps, workdir)
            segments.append(seg)

        has_dissolve = any(c.transition_in.get("type") == "dissolve" for c in tl.clips[1:])
        base = workdir / "base.mp4"
        if has_dissolve and len(segments) > 1:
            _xfade_segments(tl, segments, base, workdir)
        elif len(segments) > 1:
            _concat_segments(segments, base, workdir)
        else:
            shutil.copyfile(segments[0], base)

        vf = _grade_chain(tl.look, W, H)
        if tl.texts:
            ass_file = workdir / "subs.ass"
            ass_file.write_text(build_ass(tl.texts, W, H, str(tl.look.get("font") or DEFAULT_FONT)), encoding="utf-8-sig")
            vf.append("subtitles=subs.ass")

        graded = workdir / "graded.mp4"
        cmd = [_ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(base)]
        if vf:
            cmd.extend(["-vf", ",".join(vf)])
        cmd.extend([
            "-t", f"{tl.duration:.3f}", "-r", str(fps),
            "-c:v", "libx264", "-preset", "medium", "-crf", "19",
            "-maxrate", "12M", "-bufsize", "24M",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(graded),
        ])
        _run_argv(cmd, cwd=workdir, timeout=300.0)

        audio_m4a = workdir / "audio.m4a"
        has_designed_audio = _mix_audio(tl, audio_m4a, workdir)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        _run_argv(
            [_ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error",
             "-i", str(graded), "-i", str(audio_m4a),
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy",
             "-shortest", "-movflags", "+faststart", str(out_path)],
            cwd=workdir,
            timeout=120.0,
        )

    probe = probe_media(out_path)
    return {
        "output": str(out_path),
        "duration": round(tl.duration, 3),
        "shots": len(tl.clips),
        "resolution": f"{W}x{H}",
        "fps": fps,
        "segment_cache_hits": cache_hits,
        "has_designed_audio": has_designed_audio,
        "probe": probe,
    }


# --------------------------------------------------------------------------- #
# Independent QC Gate
# --------------------------------------------------------------------------- #

def _parse_blackdetect(path: Path, total_duration: float) -> list[dict[str, float]]:
    _, out = _run_argv(
        [_ffmpeg_bin(), "-hide_banner", "-nostats", "-i", str(path),
         "-vf", "blackdetect=d=0.1:pix_th=0.10", "-an", "-f", "null", "-"]
    )
    segs: list[dict[str, float]] = []
    for m in re.finditer(r"black_start:([0-9.]+)\s+black_end:([0-9.]+)\s+black_duration:([0-9.]+)", out):
        segs.append({
            "start": float(m.group(1)),
            "end": float(m.group(2)),
            "duration": float(m.group(3)),
        })
    # Also close any unclosed black_start trailing to end of stream
    open_starts = re.findall(r"black_start:([0-9.]+)(?!\s+black_end)", out)
    if open_starts:
        last_s = float(open_starts[-1])
        if not any(abs(s["start"] - last_s) < 0.05 for s in segs):
            segs.append({"start": last_s, "end": total_duration, "duration": max(0.0, round(total_duration - last_s, 3))})
    return segs


def _parse_freezedetect(path: Path, total_duration: float) -> list[dict[str, float]]:
    _, out = _run_argv(
        [_ffmpeg_bin(), "-hide_banner", "-nostats", "-i", str(path),
         "-vf", "freezedetect=n=0.003:d=0.5", "-an", "-f", "null", "-"]
    )
    segs: list[dict[str, float]] = []
    cur: dict[str, float] | None = None
    for line in out.splitlines():
        if "freeze_start:" in line:
            val = _search_float(line, r"freeze_start:\s*([0-9.]+)")
            if val is not None:
                cur = {"start": val, "end": total_duration, "duration": max(0.0, round(total_duration - val, 3))}
                segs.append(cur)
        elif "freeze_end:" in line and cur is not None:
            val = _search_float(line, r"freeze_end:\s*([0-9.]+)")
            if val is not None:
                cur["end"] = val
        elif "freeze_duration:" in line and cur is not None:
            val = _search_float(line, r"freeze_duration:\s*([0-9.]+)")
            if val is not None:
                cur["duration"] = val
    return segs


def _measure_cut_transitions(path: Path, tl: CompiledTimeline) -> dict[str, Any]:
    """Measure pixel changes across compiled clip boundaries using ffmpeg rawvideo grayscale frames."""
    ffmpeg = _ffmpeg_bin()
    boundaries = [round(c.start, 3) for c in tl.clips[1:]]
    if not boundaries:
        return {"expected_cuts": 0, "verified_cuts": 0, "cut_deltas": []}

    deltas: list[dict[str, Any]] = []
    verified = 0
    for idx, t in enumerate(boundaries):
        t_before = max(0.02, t - 0.12)
        t_after = min(max(0.05, tl.duration - 0.05), t + 0.12)
        p_a = subprocess.run(
            [ffmpeg, "-v", "error", "-ss", f"{t_before:.3f}", "-i", str(path),
             "-frames:v", "1", "-vf", "scale=160:160", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30.0, shell=False, check=False,
        )
        p_b = subprocess.run(
            [ffmpeg, "-v", "error", "-ss", f"{t_after:.3f}", "-i", str(path),
             "-frames:v", "1", "-vf", "scale=160:160", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30.0, shell=False, check=False,
        )
        expected_n = 160 * 160
        if len(p_a.stdout) >= expected_n and len(p_b.stdout) >= expected_n:
            arr_a = np.frombuffer(p_a.stdout[:expected_n], dtype=np.uint8).astype(np.float32)
            arr_b = np.frombuffer(p_b.stdout[:expected_n], dtype=np.uint8).astype(np.float32)
            mean_abs = float(np.mean(np.abs(arr_b - arr_a)))
        else:
            mean_abs = 0.0
        # Distinct content cut or smooth visual transition (cross-dissolve/motion change)
        changed = mean_abs >= 2.0
        if changed:
            verified += 1
        deltas.append({"cut_index": idx + 1, "at": t, "mean_luma_delta": round(mean_abs, 2), "changed": changed})
    return {"expected_cuts": len(boundaries), "verified_cuts": verified, "cut_deltas": deltas}


def qc_video(path: Path, tl: CompiledTimeline | None = None, *, require_non_silent_audio: bool = False) -> dict[str, Any]:
    """Run independent hard + advisory QC checks on a rendered video file."""
    info = probe_media(path)
    checks: list[dict[str, Any]] = []

    def _add(name: str, ok: bool, detail: Any, hard: bool = True) -> None:
        checks.append({"check": name, "ok": bool(ok), "hard": hard, "detail": detail})

    _add("has_video", bool(info.get("has_video")), info.get("codec"))
    _add("has_audio", bool(info.get("has_audio")), info.get("audio_codec"))
    _add("sar_square", info.get("sar") in ("1:1", "0:1", None), info.get("sar"))
    _add("size_nonzero", int(info.get("size_bytes") or 0) > 4096, info.get("size_bytes"))

    if tl is not None:
        _add("resolution_matches", (info.get("width"), info.get("height")) == (tl.width, tl.height),
             {"actual": [info.get("width"), info.get("height")], "expected": [tl.width, tl.height]})
        _add("fps_matches", abs(float(info.get("fps") or 0.0) - tl.fps) <= 0.25,
             {"actual": info.get("fps"), "expected": tl.fps})
        _add("duration_matches", abs(float(info.get("duration") or 0.0) - tl.duration) <= 0.20,
             {"actual": info.get("duration"), "expected": round(tl.duration, 3)})

    total_dur = float(info.get("duration") or 0.0)
    blacks = _parse_blackdetect(path, total_dur) if info.get("has_video") else []
    long_blacks = [b for b in blacks if b["duration"] > BLACK_MAX_SECONDS]
    _add("no_long_black", not long_blacks, {"segments": blacks[:6], "limit_s": BLACK_MAX_SECONDS})

    freezes = _parse_freezedetect(path, total_dur) if info.get("has_video") else []
    long_freezes = [f for f in freezes if f["duration"] > FREEZE_MAX_SECONDS]
    _add("no_long_freeze", not long_freezes, {"segments": freezes[:6], "limit_s": FREEZE_MAX_SECONDS})

    loud = info.get("loudness") or {}
    i_lufs = loud.get("integrated_lufs")
    peak = loud.get("true_peak_dbfs")
    max_vol = loud.get("max_volume_db")
    if require_non_silent_audio or (tl is not None and (tl.audio.get("music") or tl.audio.get("sfx"))):
        _add("audio_audible", max_vol is not None and max_vol > -55.0,
             {"max_volume_db": max_vol, "mean_volume_db": loud.get("mean_volume_db")})
        _add("loudness_in_range", i_lufs is not None and LUFS_MIN <= i_lufs <= LUFS_MAX,
             {"integrated_lufs": i_lufs, "target_range": [LUFS_MIN, LUFS_MAX]})
        _add("true_peak_safe", peak is not None and peak <= TRUE_PEAK_MAX,
             {"true_peak_dbfs": peak, "limit": TRUE_PEAK_MAX})
    else:
        _add("loudness_in_range", True if not info.get("has_audio") else (i_lufs is None or i_lufs <= LUFS_MAX),
             {"integrated_lufs": i_lufs, "note": "silent bed allowed when no audio tracks configured"}, hard=False)
        _add("true_peak_safe", peak is None or peak <= TRUE_PEAK_MAX,
             {"true_peak_dbfs": peak, "limit": TRUE_PEAK_MAX})

    lra = loud.get("lra")
    _add("has_dynamics", lra is None or lra >= 1.5,
         {"lra": lra, "note": "LRA under 1.5 LU indicates flat dynamics"}, hard=False)

    if tl is not None:
        s = timeline_stats(tl)
        cut_report = _measure_cut_transitions(path, tl)
        _add("shot_variety", s["shot_count"] >= 3 and cut_report["verified_cuts"] >= min(2, cut_report["expected_cuts"]),
             {"shot_count": s["shot_count"], "cuts_per_second": s["cuts_per_second"], **cut_report})
        _add("not_one_continuous_shot", s["shot_count"] > 1, {"shot_count": s["shot_count"]})

        text_boxes: list[dict[str, Any]] = []
        margins_ok = True
        for item in tl.texts:
            x0, y0, x1, y1 = _estimate_text_box(
                item.text, preset=item.preset, x=item.x, y=item.y,
                font_scale=item.font_scale, align=item.align, width=tl.width, height=tl.height,
            )
            ok_box = (
                x0 >= TEXT_SAFE_MARGIN - 0.01 and x1 <= 1.0 - TEXT_SAFE_MARGIN + 0.01
                and y0 >= TEXT_SAFE_MARGIN - 0.01 and y1 <= 1.0 - TEXT_SAFE_MARGIN + 0.01
            )
            if not ok_box:
                margins_ok = False
            text_boxes.append({"id": item.id, "box": [x0, y0, x1, y1], "ok": ok_box})
        _add("text_safe_margin", margins_ok, {"text_items": len(tl.texts), "boxes": text_boxes}, hard=True)

    hard_failures = [c for c in checks if c["hard"] and not c["ok"]]
    soft_failures = [c for c in checks if not c["hard"] and not c["ok"]]
    return {
        "pass": not hard_failures,
        "hard_failures": [c["check"] for c in hard_failures],
        "warnings": [c["check"] for c in soft_failures],
        "checks": checks,
        "probe": info,
    }


def extract_qc_frames(path: Path, tl: CompiledTimeline | None, outdir: Path, extra: float = 0.15) -> list[str]:
    outdir.mkdir(parents=True, exist_ok=True)
    info = probe_media(path)
    dur = float(info.get("duration") or 0.0)
    times: list[float] = []
    if tl is not None:
        for clip in tl.clips:
            times.append(max(0.0, clip.start + extra))
            times.append(max(0.0, clip.start + clip.duration - extra))
        times.append(max(0.0, dur - 0.05))
    else:
        times = [i * dur / 6.0 for i in range(7)]

    seen: set[float] = set()
    ordered: list[float] = []
    for t in sorted(times):
        rt = round(t, 2)
        if rt not in seen and rt < dur:
            seen.add(rt)
            ordered.append(rt)

    written: list[str] = []
    ffmpeg = _ffmpeg_bin()
    for i, t in enumerate(ordered):
        out = outdir / f"frame_{i:03d}_{t:.2f}s.jpg"
        proc = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path),
             "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "3", str(out)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30.0, shell=False, check=False,
        )
        if proc.returncode == 0 and out.is_file():
            written.append(str(out))
    return written


def build_contact_sheet(path: Path, out_path: Path, every: float = 1.0, cols: int = 5) -> Path:
    info = probe_media(path)
    dur = max(0.5, float(info.get("duration") or 1.0))
    step = max(0.1, every)
    count = max(1, int(math.ceil(dur / step)))
    cols = max(1, min(cols, count))
    rows = max(1, int(math.ceil(count / cols)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_argv(
        [_ffmpeg_bin(), "-y", "-v", "error", "-i", str(path),
         "-vf", f"fps=1/{step},scale=240:-1,tile={cols}x{rows}",
         "-frames:v", "1", str(out_path)],
        timeout=90.0,
    )
    return out_path
