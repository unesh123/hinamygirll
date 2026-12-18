"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_studio(_context):
    @_context.app.post("/v1/speech/transcriptions", response_model=_legacy.TranscriptResponse)
    @_context.app.post("/api/v1/speech/transcriptions", response_model=_legacy.TranscriptResponse)
    async def transcribe(
        audio: _legacy.UploadFile = _legacy.File(...),
        language: str = _legacy.Form("hi-IN"),
        provider_mode: str = _legacy.Form("mock"),
    ) -> _legacy.TranscriptResponse:
        if provider_mode not in {"mock", "local", "groq", "openai", "custom", "real"}:
            raise _legacy.HinaaError(
                "PROVIDER_MODE_INVALID",
                "Choose mock, local, groq, openai, custom or real mode.",
                422,
                False,
                True,
            )
        if audio.content_type not in {"audio/wav", "audio/wave", "audio/x-wav"}:
            raise _legacy.HinaaError("AUDIO_FORMAT_UNSUPPORTED", "Upload PCM WAV audio.", 415, False, True)
        data = await audio.read(_context.active_settings.max_audio_bytes + 1)
        await audio.close()
        if len(data) > _context.active_settings.max_audio_bytes:
            raise _legacy.HinaaError("AUDIO_SIZE_EXCEEDED", "The recording is too large.", 413, False, True)
        pcm = _legacy.validate_wav(data, max_seconds=_context.active_settings.max_audio_seconds)
        result = await _context.service.transcribe(pcm, language, provider_mode)
        return _legacy.TranscriptResponse(
            text=result.value,
            language=language,
            provider=result.provider,
            latencyMs=result.latency_ms,
        )

    @_context.app.get("/v1/image-studio/status")
    async def image_studio_status() -> dict:
        """Self-diagnostic for the image pipeline so a failing render explains
        itself: cloud key present? local renderer alive? which one will run?"""
        from hinaa_api.config import get_settings as _studio_settings
        from hinaa_api.tools.image_generate import comfyui_provider, MagnificProvider
        settings = _studio_settings()

        openai_ready = False
        openai_model = "gemini-3.1-flash-image"
        try:
            from hinaa_api.providers.openai_image import OpenAIImageProvider
            o_prov = OpenAIImageProvider(settings)
            if o_prov.available():
                openai_ready = True
                openai_model = o_prov.model
        except Exception:
            openai_ready = False

        stability_ready = False
        try:
            from hinaa_api.providers.stability_ai import StabilityAIProvider
            s_prov = StabilityAIProvider(settings)
            if s_prov.available():
                stability_ready = True
        except Exception:
            stability_ready = False

        magnific_ready = False
        try:
            magnific_ready = MagnificProvider(settings).available()
        except Exception:
            magnific_ready = False

        comfy_ready = False
        try:
            comfy_ready = bool(await comfyui_provider.health_check())
        except Exception:
            comfy_ready = False

        cloud_ready = openai_ready or stability_ready or magnific_ready

        if openai_ready:
            renderer = f"openai-proxy ({openai_model})"
            detail = f"Cloud generation active via OpenAI-compatible endpoint ({openai_model})."
        elif stability_ready:
            renderer = "stability-ai"
            detail = "Cloud generation active via Stability AI."
        elif magnific_ready:
            renderer = "magnific-flux"
            detail = "Magnific FLUX cloud generation is active."
        elif comfy_ready:
            renderer = "comfyui-local"
            detail = "Cloud key not found — generating through local ComfyUI."
        else:
            renderer = "none"
            detail = "No image renderer is reachable right now."

        return {
            "renderer": renderer,
            "cloudReady": cloud_ready,
            "openaiConfigured": openai_ready,
            "stabilityConfigured": stability_ready,
            "magnificConfigured": magnific_ready,
            "comfyAvailable": comfy_ready,
            "detail": detail,
            "setup": [] if (cloud_ready or comfy_ready) else [
                "Configure OPENAI_IMAGE_API_KEY and OPENAI_IMAGE_BASE_URL (for Gemini 3.1 Flash Image, OpenRouter, Fal, etc.)",
                "Or add STABILITY_API_KEY=<your Stability API key>",
                "Or add MAGNIFIC_API_KEY=<your Freepik/Magnific developer key>",
                "Or start ComfyUI on http://127.0.0.1:8188 for local generation",
            ],
        }

    @_context.app.get("/v1/image-studio/config")
    @_context.app.get("/api/v1/image-studio/config")
    async def get_image_studio_config() -> dict:
        return {
            "openaiImageApiKeyConfigured": bool(
                _legacy.os.getenv("OPENAI_IMAGE_API_KEY")
                or _legacy.os.getenv("IMAGE_PROXY_API_KEY")
            ),
            "openaiImageBaseUrl": (
                _legacy.os.getenv("OPENAI_IMAGE_BASE_URL")
                or _legacy.os.getenv("IMAGE_PROXY_BASE_URL")
                or "https://api.openai.com/v1"
            ),
            "openaiImageModel": (
                _legacy.os.getenv("OPENAI_IMAGE_MODEL")
                or _legacy.os.getenv("IMAGE_MODEL")
                or "gemini-3.1-flash-image"
            ),
            "stabilityApiKeyConfigured": bool(_legacy.os.getenv("STABILITY_API_KEY")),
            "magnificApiKeyConfigured": bool(_legacy.os.getenv("MAGNIFIC_API_KEY")),
        }

    @_context.app.post("/v1/image-studio/config")
    @_context.app.post("/api/v1/image-studio/config")
    async def update_image_studio_config(payload: _legacy.ImageStudioConfigPayload) -> dict:
        updates: dict[str, str] = {}
        if payload.openai_image_api_key is not None:
            val = payload.openai_image_api_key.strip()
            if val:
                _legacy.os.environ["OPENAI_IMAGE_API_KEY"] = val
                updates["OPENAI_IMAGE_API_KEY"] = val
        if payload.openai_image_base_url is not None:
            val = payload.openai_image_base_url.strip()
            if val:
                _legacy.os.environ["OPENAI_IMAGE_BASE_URL"] = val
                updates["OPENAI_IMAGE_BASE_URL"] = val
        if payload.openai_image_model is not None:
            val = payload.openai_image_model.strip()
            if val:
                _legacy.os.environ["OPENAI_IMAGE_MODEL"] = val
                updates["OPENAI_IMAGE_MODEL"] = val
        if payload.stability_api_key is not None:
            val = payload.stability_api_key.strip()
            if val:
                _legacy.os.environ["STABILITY_API_KEY"] = val
                updates["STABILITY_API_KEY"] = val
        if payload.magnific_api_key is not None:
            val = payload.magnific_api_key.strip()
            if val:
                _legacy.os.environ["MAGNIFIC_API_KEY"] = val
                updates["MAGNIFIC_API_KEY"] = val

        if updates:
            env_path = _legacy.Path(_legacy.__file__).resolve().parent.parent / ".env.local"
            lines = []
            if env_path.exists():
                lines = env_path.read_text(encoding="utf-8").splitlines()
            updated_keys = set()
            new_lines = []
            for line in lines:
                stripped = line.strip()
                if stripped and not stripped.startswith("#") and "=" in stripped:
                    k, _ = stripped.split("=", 1)
                    k = k.strip()
                    if k in updates:
                        new_lines.append(f"{k}={updates[k]}")
                        updated_keys.add(k)
                        continue
                new_lines.append(line)
            for k, v in updates.items():
                if k not in updated_keys:
                    new_lines.append(f"{k}={v}")
            env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

        return {
            "status": "success",
            "updatedKeys": list(updates.keys()),
            "message": "Image studio configuration saved successfully.",
        }

    @_context.app.get("/v1/generated-images")
    async def list_generated_images(limit: int = 50) -> dict[str, object]:
        """Every image file HINAA actually produced, newest first.

        The Library view fetches /api/v1/generated-images, which had no route
        and so fell through to fabricated demo rows. Declared under /v1 so the
        generic alias block below also serves the /api/v1 form.
        """
        from pathlib import Path

        from hinaa_api.artifacts.inventory import list_image_artifacts

        try:
            page = max(1, min(int(limit), 200))
        except (TypeError, ValueError):
            page = 50

        prompts: dict[str, str] = {}
        try:
            from hinaa_api.persistence.db import get_session_factory
            from hinaa_api.persistence.orm import ImageJob

            with get_session_factory(_context.active_settings)() as session:
                jobs = (
                    session.query(ImageJob)
                    .filter(ImageJob.file_path.is_not(None))
                    .order_by(ImageJob.created_at.desc())
                    .all()
                )
                for job in jobs:
                    prompt = job.generation_set.prompt if job.generation_set else None
                    if not prompt:
                        continue
                    stored = Path(str(job.file_path))
                    for key in (stored.name, stored.stem):
                        prompts.setdefault(key, prompt)
        except Exception:
            # Persistence is optional; files on disk are still the truth.
            pass

        entries = list_image_artifacts(page)
        for entry in entries:
            name = str(entry["filename"])
            entry["prompt"] = prompts.get(name) or prompts.get(Path(name).stem)
        return {"images": entries, "count": len(entries)}

    @_context.app.get("/v1/generated-images/{image_id}")
    @_context.app.get("/api/v1/generated-images/{image_id}")
    async def get_generated_image(image_id: str):
        from hinaa_api.persistence.db import get_session_factory
        from hinaa_api.persistence.orm import ImageJob
        from hinaa_api.config import DATA_DIR, get_settings
        settings = get_settings()
        from fastapi.responses import FileResponse
        from pathlib import Path

        allowed_root = DATA_DIR / "images"
        resolved_path = None

        # 1. Direct file lookup in allowed_root (for Freepik/Magnific/Pollinations saved files)
        clean_name = Path(image_id).name
        direct_candidate = (allowed_root / clean_name).resolve()
        if direct_candidate.is_relative_to(allowed_root) and direct_candidate.exists() and direct_candidate.is_file():
            resolved_path = direct_candidate
        else:
            for ext in (".jpg", ".png", ".jpeg", ".webp"):
                candidate = (allowed_root / f"{clean_name}{ext}").resolve()
                if candidate.is_relative_to(allowed_root) and candidate.exists() and candidate.is_file():
                    resolved_path = candidate
                    break

        # 2. Database job lookup (for local ComfyUI queued jobs)
        if not resolved_path:
            session_factory = get_session_factory(settings)
            with session_factory() as session:
                job = session.query(ImageJob).filter_by(id=image_id).first()
                if job and job.file_path:
                    try:
                        p = Path(job.file_path).resolve()
                        if p.is_relative_to(allowed_root) and p.exists() and p.is_file():
                            resolved_path = p
                    except Exception:
                        pass

        if not resolved_path or not resolved_path.exists() or not resolved_path.is_file():
            raise _legacy.HTTPException(status_code=404, detail="Image not found")

        ext = resolved_path.suffix.lower()
        if ext not in [".png", ".jpg", ".jpeg", ".webp"]:
            raise _legacy.HTTPException(status_code=415, detail="Unsupported media type")

        content_type = "image/png"
        if ext in [".jpg", ".jpeg"]:
            content_type = "image/jpeg"
        elif ext == ".webp":
            content_type = "image/webp"

        return FileResponse(resolved_path, media_type=content_type)

    @_context.app.get("/v1/generated-docs/{doc_id}")
    @_context.app.get("/api/v1/generated-docs/{doc_id}")
    async def get_generated_document(
        doc_id: str,
        filename: str | None = None,
        inline: bool = False,
    ):
        from fastapi.responses import FileResponse
        from pathlib import Path
        import json

        from hinaa_api.artifacts.inventory import document_roots

        allowed_roots = document_roots()

        clean_name = Path(doc_id).name
        resolved_path = None

        for root in allowed_roots:
            if not root.exists():
                continue
            candidate = (root / clean_name).resolve()
            if candidate.is_relative_to(root) and candidate.exists() and candidate.is_file():
                resolved_path = candidate
                break
            candidate_pdf = (root / f"{clean_name}.pdf").resolve()
            if candidate_pdf.is_relative_to(root) and candidate_pdf.exists() and candidate_pdf.is_file():
                resolved_path = candidate_pdf
                break
            candidate_docx = (root / f"{clean_name}.docx").resolve()
            if candidate_docx.is_relative_to(root) and candidate_docx.exists() and candidate_docx.is_file():
                resolved_path = candidate_docx
                break
            for f in root.glob(f"*{clean_name}*"):
                if f.is_file() and not f.name.endswith(".json"):
                    resolved_path = f
                    break
            if resolved_path:
                break

        if not resolved_path or not resolved_path.exists() or not resolved_path.is_file():
            raise _legacy.HTTPException(status_code=404, detail="Document not found")
        if resolved_path.suffix.lower() == '.pdf':
            from hinaa_api.artifacts.document_validation import validate_pdf
            try:
                validate_pdf(resolved_path)
            except Exception:
                raise _legacy.HTTPException(status_code=422, detail='Document failed format validation')
        media_type = "application/octet-stream"
        suffix = resolved_path.suffix.lower()
        if suffix == ".pdf":
            media_type = "application/pdf"
        elif suffix == ".docx":
            media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif suffix == ".pptx":
            media_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        elif suffix == ".html":
            media_type = "text/html"
        elif suffix == ".md":
            media_type = "text/markdown"
        elif suffix == ".mp4":
            media_type = "video/mp4"
        elif suffix == ".mp3":
            media_type = "audio/mpeg"

        # Determine clean display filename
        final_filename = filename
        if not final_filename:
            meta_path = resolved_path.parent / f"{clean_name}.metadata.json"
            if meta_path.exists():
                try:
                    with open(meta_path, "r", encoding="utf-8") as mf:
                        m_data = json.load(mf)
                        final_filename = m_data.get("filename")
                except Exception:
                    pass
        if not final_filename:
            final_filename = resolved_path.name
            if "_" in final_filename and len(final_filename.split("_")[0]) == 36:
                final_filename = "_".join(final_filename.split("_")[1:])

        disposition_type = "inline" if inline else "attachment"
        return FileResponse(
            resolved_path,
            media_type=media_type,
            headers={"Content-Disposition": f'{disposition_type}; filename="{final_filename}"'},
        )

    # A designed page is meant to be looked at, not filed away, so it gets a route
    # that sends it inline instead of as an attachment.
    @_context.app.get("/v1/generated-docs/{doc_id}/preview")
    @_context.app.get("/api/v1/generated-docs/{doc_id}/preview")
    async def preview_generated_document(doc_id: str):
        from hinaa_api.artifacts.inventory import document_roots

        if not _legacy.re.fullmatch(r"[0-9a-fA-F-]{36}", doc_id):
            raise _legacy.HTTPException(status_code=404, detail="Preview not found")

        for root in document_roots():
            if not root.exists():
                continue
            # 1. HTML preview
            for candidate in sorted(root.glob(f"{doc_id}_*.html")):
                if candidate.is_file():
                    return _legacy.FileResponse(
                        candidate,
                        media_type="text/html; charset=utf-8",
                        headers={
                            "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'",
                            "X-Content-Type-Options": "nosniff",
                        },
                    )
            # 2. PDF preview inline
            for candidate in sorted(root.glob(f"*{doc_id}*.pdf")):
                if candidate.is_file():
                    return _legacy.FileResponse(
                        candidate,
                        media_type="application/pdf",
                        headers={
                            "Content-Disposition": f'inline; filename="{candidate.name}"',
                            "X-Content-Type-Options": "nosniff",
                        },
                    )
        raise _legacy.HTTPException(status_code=404, detail="Preview not found")
