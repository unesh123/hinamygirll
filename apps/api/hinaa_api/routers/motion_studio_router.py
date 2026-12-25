"""HINAA Motion Studio REST API endpoints (/api/v1/motion-studio/* & /v1/motion-studio/*)."""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..agent.fingerprint import errors_from_exception
from ..agent.loop import AgentLoop, ExhaustedError, StuckError
from ..agent.repair import REPAIRS
from ..errors import HinaaError
from ..foundry.tokens import FOUNDRY_PALETTES
from ..motion_studio import (
    ASPECT_DIMENSIONS,
    MotionComposition,
    compile_composition,
    get_media_vault,
    plan_composition_from_brief,
)
from ..runtime_paths import project_root

router = APIRouter(tags=["Motion Studio"])


class MotionValidateBody(BaseModel):
    composition_json: dict[str, Any]
    width: int = Field(1080, ge=64, le=1920)
    height: int = Field(1920, ge=64, le=1920)
    auto_repair: bool = False


class MotionPlanBody(BaseModel):
    brief: str = Field(min_length=2, max_length=2000)
    aspect: Literal["9:16", "16:9", "1:1"] = "9:16"
    palette: str | None = None
    duration_seconds: float | None = Field(default=None, ge=2.0, le=90.0)
    fps: int = Field(30, ge=1, le=60)
    accents: list[float] = Field(default_factory=list)
    bpm: float | None = Field(default=None, gt=0)
    downbeats: list[float] = Field(default_factory=list)


class MotionRenderBody(BaseModel):
    title: str = Field("HINA Motion Studio Render", max_length=140)
    composition_json: dict[str, Any] | None = None
    creative_brief: str | None = Field(default=None, max_length=2000)
    aspect: Literal["9:16", "16:9", "1:1"] = "9:16"
    palette: str | None = None
    width: int | None = Field(default=None, ge=64, le=1920)
    height: int | None = Field(default=None, ge=64, le=1920)
    fps: int = Field(30, ge=1, le=60)
    preview: bool = False
    audio_preset: str = Field("kinetic_pulse", max_length=40)
    audio_asset_id: str | None = Field(default=None, max_length=120)
    audio_start_seconds: float = Field(0.0, ge=0.0, le=3600.0)
    normalize_audio: bool = True


@router.get("/api/v1/motion-studio/capabilities")
@router.get("/v1/motion-studio/capabilities")
async def motion_studio_capabilities() -> dict[str, Any]:
    return {
        "versions": [1, 2],
        "limits": {"v1_max_duration_s": 30.0, "v2_max_duration_s": 90.0},
        "aspects": {k: {"width": v[0], "height": v[1]} for k, v in ASPECT_DIMENSIONS.items()},
        "easings": [
            "linear", "cubic", "expo", "spring",
            "sineInOut", "quintOut", "bounceOut", "circInOut", "expoInOut", "backOut",
        ],
        "motions": [
            "none", "mask_rise", "word_reveal", "letter_stagger", "tracking",
            "perspective", "slash", "blur_rise", "typewriter", "scale_pop",
            "blinds", "flip_up", "scale_blur_in", "slice_in", "wave_in",
        ],
        "layer_kinds": ["text", "image", "video", "rect", "ring", "line", "poly", "particles"],
        "atmospheres": ["none", "dust", "embers", "rain", "stars", "bokeh", "grid"],
        "particle_presets": ["sparks", "snow", "confetti", "sakura", "dust"],
        "transitions": ["cut", "crossfade", "wipe", "diagonal", "whip", "iris"],
        "cameras": ["static", "dolly", "pan_left", "pan_right", "orbit", "crash_zoom"],
        "palettes": [
            {"name": p.name, "bg": p.bg, "text": p.text, "accent": p.accent}
            for p in FOUNDRY_PALETTES.values()
        ],
    }


@router.post("/api/v1/motion-studio/validate")
@router.post("/v1/motion-studio/validate")
async def motion_studio_validate(body: MotionValidateBody) -> dict[str, Any]:
    payload = dict(body.composition_json)
    repaired = False

    def _validate(cand: dict[str, Any]) -> Any:
        class _Res:
            def __init__(self, ok: bool, errors=None, value=None):
                self.ok = ok
                self.errors = errors or []
                self.value = value

        try:
            comp_obj = MotionComposition.model_validate(cand)
            return _Res(True, value=comp_obj)
        except Exception as exc:
            return _Res(False, errors=errors_from_exception(exc))

    res = _validate(payload)
    if not res.ok and body.auto_repair:
        try:
            loop = AgentLoop(_validate, lambda _t: payload, REPAIRS, max_attempts=6)
            res = loop.run("validate")
            repaired = True
        except (StuckError, ExhaustedError):
            res = _validate(payload)

    if not res.ok:
        return {
            "valid": False,
            "repaired": False,
            "errors": res.errors,
            "warnings": [],
        }

    comp: MotionComposition = res.value
    return {
        "valid": True,
        "repaired": repaired,
        "version": comp.version,
        "duration_s": comp.duration,
        "scene_count": len(comp.scenes),
        "warnings": comp.safe_zone_warnings(body.width, body.height),
        "composition": comp.model_dump(mode="json"),
    }


@router.post("/api/v1/motion-studio/plan")
@router.post("/v1/motion-studio/plan")
async def motion_studio_plan(body: MotionPlanBody) -> dict[str, Any]:
    comp, meta = plan_composition_from_brief(
        body.brief,
        aspect=body.aspect,
        palette=body.palette,
        duration_seconds=body.duration_seconds,
        fps=body.fps,
        accents=body.accents or None,
        bpm=body.bpm,
        downbeats=body.downbeats or None,
    )
    with tempfile.TemporaryDirectory(prefix="hina_plan_preview_") as tmp:
        preview_html = compile_composition(comp, Path(tmp), meta["width"], meta["height"])
    return {
        "composition": comp.model_dump(mode="json"),
        "meta": meta,
        "warnings": meta["warnings"],
        "preview_html": preview_html,
    }


@router.post("/api/v1/motion-studio/render")
@router.post("/v1/motion-studio/render")
async def motion_studio_render(body: MotionRenderBody) -> dict[str, Any]:
    from ..tools.code_animation_tool import (
        RenderCodeAnimationParams,
        render_code_animation_handler,
    )

    if body.composition_json is None and not (body.creative_brief and body.creative_brief.strip()):
        raise HTTPException(
            status_code=422,
            detail="Provide either composition_json or a non-empty creative_brief.",
        )

    dims = ASPECT_DIMENSIONS.get(body.aspect, (1080, 1920))
    width = body.width or dims[0]
    height = body.height or dims[1]
    ws_dir = (project_root() / "apps" / "api" / "data" / "motion_studio_ws").resolve()
    ws_dir.mkdir(parents=True, exist_ok=True)

    try:
        params = RenderCodeAnimationParams(
            title=body.title,
            composition_json=body.composition_json,
            creative_brief=body.creative_brief,
            aspect=body.aspect,
            palette=body.palette,
            width=width,
            height=height,
            fps=body.fps,
            preview=body.preview,
            audio_preset=body.audio_preset,
            audio_asset_id=body.audio_asset_id,
            audio_start_seconds=body.audio_start_seconds,
            normalize_audio=body.normalize_audio,
            workspace_root=str(ws_dir),
        )
        return await render_code_animation_handler(params)
    except HinaaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/api/v1/motion-studio/projects")
@router.get("/v1/motion-studio/projects")
async def motion_studio_projects() -> dict[str, Any]:
    ws_dir = (project_root() / "apps" / "api" / "data" / "motion_studio_ws" / "motion-projects").resolve()
    if not ws_dir.is_dir():
        return {"projects": []}
    items: list[dict[str, Any]] = []
    for p in sorted(ws_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)[:40]:
        if not p.is_dir():
            continue
        rec_file = p / "receipt.json"
        receipt_data = None
        if rec_file.is_file():
            try:
                import json

                receipt_data = json.loads(rec_file.read_text(encoding="utf-8"))
            except Exception:
                receipt_data = None
        items.append(
            {
                "project_id": p.name,
                "has_html": (p / "preview.html").is_file(),
                "has_composition": (p / "composition.json").is_file(),
                "receipt": receipt_data,
            }
        )
    return {"projects": items}


@router.get("/api/v1/motion-studio/vault")
@router.get("/v1/motion-studio/vault")
async def motion_studio_vault_search(
    q: str = "",
    media_type: Literal["image", "video", "audio"] | None = None,
    orientation: Literal["portrait", "landscape", "square", "audio"] | None = None,
    limit: int = 24,
) -> dict[str, Any]:
    vault = get_media_vault()
    assets = vault.search(q, media_type=media_type, orientation=orientation, limit=limit)
    return {
        "roots_configured": list(vault.configured_roots),
        "indexed_count": len(assets),
        "assets": [a.model_dump(mode="json") for a in assets],
        "note": "Configure local stock paths explicitly before indexing; empty by default.",
    }
