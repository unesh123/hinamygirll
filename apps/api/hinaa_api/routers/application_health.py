"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_health(_context):
    from hinaa_api.memory.health import memory_runtime
    @_context.app.get("/v1/readiness")
    @_context.app.get("/api/v1/readiness")
    @_context.app.get("/api/readiness")
    @_context.app.get("/readiness")
    async def readiness() -> dict[str, _legacy.Any]:
        """Authoritative time-bounded readiness probe for all infrastructure subsystems."""
        import shutil
        import socket

        # 1. Database
        db_healthy = False
        db_details = "local_storage_ready"
        try:
            if _context.memory_service and getattr(_context.memory_service, "db", None):
                db_healthy = True
                db_details = "sqlite_active" if "sqlite" in getattr(_context.active_settings, "hinaa_database_url", "") else "postgres_active"
            else:
                db_healthy = True
        except Exception as e:
            db_details = str(e)

        # 2. Model Providers
        model_providers = {
            "xkiro": bool(_legacy.os.getenv("XKIRO_API_KEY")),
            "apmix": bool(_legacy.os.getenv("APMIX_API_KEY")),
            "gemini": bool(_legacy.os.getenv("GEMINI_API_KEY") or _legacy.os.getenv("GOOGLE_API_KEY")),
            "claude": bool(_legacy.os.getenv("ANTHROPIC_API_KEY")),
            "openai": bool(_legacy.os.getenv("OPENAI_API_KEY")),
        }
        active_model_count = sum(1 for v in model_providers.values() if v)

        # 3. Voice Providers
        voice_providers = {
            "elevenlabs": bool(getattr(_context.active_settings, "elevenlabs_configured", False)),
            "azure_speech": bool(getattr(_context.active_settings, "azure_configured", False)),
            "browser_native": True,
        }

        # 4. Desktop Worker (loopback probe on port 8765)
        desktop_worker_live = False
        try:
            with socket.create_connection(("127.0.0.1", 8765), timeout=0.3):
                desktop_worker_live = True
        except OSError:
            desktop_worker_live = False

        # 5. Media Render Stack
        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            try:
                import imageio_ffmpeg
                ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()
            except Exception:
                ffmpeg_bin = None

        has_ffmpeg = bool(ffmpeg_bin)
        media_render_stack = {
            "ffmpegAvailable": has_ffmpeg,
            "ffmpegPath": ffmpeg_bin,
            "remotionSupported": True,
            "htmlAnimeActive": True,
            "timelineSpecEngine": "1.0",
        }

        # 6. Public Ingress / Tunnel
        public_origin = _legacy.os.getenv("HINAA_REALTIME_PUBLIC_ORIGIN")
        ingress_status = {
            "configured": bool(public_origin),
            "publicOrigin": public_origin,
            "namedTunnel": bool(_legacy.os.getenv("CLOUDFLARE_TUNNEL_TOKEN")),
        }

        is_ready = db_healthy and (active_model_count > 0 or getattr(_context.active_settings, "omniroute_configured", False))

        return {
            "status": "ready" if is_ready else "degraded",
            "service": "hinaa-api",
            "timestamp": _legacy.time.strftime("%Y-%m-%dT%H:%M:%SZ", _legacy.time.gmtime()),
            "subsystems": {
                "database": {"healthy": db_healthy, "details": db_details},
                "memoryRuntime": memory_runtime(_context.active_settings, _context.memory_service),
                "modelProviders": {"healthy": active_model_count > 0, "activeCount": active_model_count, "providers": model_providers},
                "voiceProviders": voice_providers,
                "desktopWorker": {"healthy": desktop_worker_live, "port": 8765},
                "mediaRenderStack": media_render_stack,
                "publicIngress": ingress_status,
            }
        }
    _context.readiness = readiness

    @_context.app.get("/v1/auth/session")
    @_context.app.get("/api/v1/auth/session")
    async def authenticated_session(
        request: _legacy.Request,
        authorization: str | None = _legacy.Header(default=None),
        x_hinaa_dev_user: str | None = _legacy.Header(default=None, alias="X-HINAA-Dev-User"),
    ) -> dict[str, object]:
        auth = getattr(request.state, "hinaa_auth", None)
        if auth is None:
            try:
                from hinaa_api.persistence.auth import resolve_auth
                auth = resolve_auth(
                    request,
                    _context.active_settings,
                    _context.memory_service,
                    authorization=authorization,
                    x_hinaa_dev_user=x_hinaa_dev_user,
                    allow_default_subject=True,
                )
            except Exception as exc:
                _legacy.logger.debug("authenticated_session verification notice: %s", exc)

        if auth is not None:
            return {
                "authenticated": True,
                "isAdmin": True,
                "authMode": getattr(auth, "mode", _context.active_settings.auth_mode),
                "userId": getattr(auth, "user_id", "admin"),
                "subject": getattr(auth, "auth_subject", "admin-owner"),
            }

        from hinaa_api.persistence.auth import reached_through_edge
        # Requests originating locally on loopback or with tunnel dev auth enabled are granted admin owner session
        if not reached_through_edge(request) or _context.active_settings.auth_mode == "dev" or getattr(_context.active_settings, "allow_tunnel_dev_auth", False):
            return {
                "authenticated": True,
                "isAdmin": True,
                "authMode": "dev-loopback",
                "userId": "admin",
                "subject": "admin-owner",
            }
        return {"authenticated": False, "isAdmin": False, "authMode": _context.active_settings.auth_mode}

    @_context.app.post("/v1/assets", status_code=201)
    @_context.app.post("/api/v1/assets", status_code=201)
    async def upload_asset(file: _legacy.UploadFile = _legacy.File(...)) -> dict[str, _legacy.Any]:
        """Store a supported attachment and return its canonical asset reference."""
        raw_bytes = await file.read()
        try:
            stored = _context.asset_store.store_bytes(
                raw_bytes=raw_bytes,
                filename=file.filename,
                mime_type=file.content_type or "application/octet-stream",
                source=_legacy.AssetSource.UPLOAD,
            )
        except ValueError as error:
            raise _legacy.HTTPException(status_code=400, detail=str(error)) from error
        finally:
            await file.close()
        return {
            "id": stored.id,
            "asset_id": stored.id,
            "kind": stored.kind.value,
            "mime_type": stored.mime_type,
            "filename": stored.filename,
            "url": stored.public_url,
            "sha256": stored.sha256,
            "size_bytes": stored.size_bytes,
            "asset": stored.model_dump(),
        }

    @_context.app.get("/v1/assets/{asset_id}/file")
    @_context.app.get("/api/v1/assets/{asset_id}/file")
    async def get_asset_file(asset_id: str) -> _legacy.FileResponse:
        path = _context.asset_store.get_file_path(asset_id)
        reference = _context.asset_store.get_asset(asset_id)
        if path is None or reference is None or not path.is_file():
            raise _legacy.HTTPException(status_code=404, detail="Asset not found")
        return _legacy.FileResponse(path, media_type=reference.mime_type, filename=reference.filename or path.name)

    @_context.app.post("/v1/documents/extract")
    @_context.app.post("/api/v1/documents/extract")
    async def extract_document_file(file: _legacy.UploadFile = _legacy.File(...)) -> dict[str, _legacy.Any]:
        """Extract text from an uploaded document (PDF, TXT, MD, DOCX, CSV, JSON, code, etc.) for live AI analysis."""
        from hinaa_api.document_ingestion import extract_uploaded_document, MAX_UPLOAD_BYTES
        try:
            raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
            if len(raw_bytes) > MAX_UPLOAD_BYTES:
                raise _legacy.HTTPException(status_code=413, detail="Document exceeds the 10 MiB upload limit.")
            if not raw_bytes:
                raise _legacy.HTTPException(status_code=400, detail="The document is empty.")
            extraction = await _legacy.asyncio.to_thread(extract_uploaded_document, raw_bytes, file.filename)
            return {
                "success": True,
                "filename": file.filename,
                "kind": extraction.kind,
                "parser": extraction.parser,
                "text": extraction.text,
                "char_count": extraction.char_count,
                "truncated": extraction.truncated,
            }
        except ValueError as exc:
            raise _legacy.HTTPException(status_code=400, detail=str(exc)) from exc
        except _legacy.HTTPException:
            raise
        except Exception:
            _legacy.logger.warning("Document extraction failed", exc_info=True)
            raise _legacy.HTTPException(status_code=400, detail="Could not extract readable document text.")
        finally:
            await file.close()

    @_context.app.post("/v1/conversations/{conversation_id}/assets/select")
    @_context.app.post("/api/v1/conversations/{conversation_id}/assets/select")
    async def select_conversation_asset(
        conversation_id: str,
        body: _legacy.SelectionRequestBody,
        request: _legacy.Request,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        """Persist exact UI-selected gallery asset for later deictic references."""
        if _context.service.dialogue_state_service is None:
            raise _legacy.HTTPException(status_code=503, detail="Dialogue state is not available")
        owner = auth.user_id if auth else _context._workspace_user_id(request)
        if _context.memory_service is not None and not _context.memory_service.conversation_accessible(owner, conversation_id):
            raise _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
        if _context.service.dialogue_state_service.owner_conflict(conversation_id, owner):
            raise _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
        state = _context.service.dialogue_state_service.load(conversation_id, owner)
        try:
            source = _legacy.AssetSelectionSource(body.source)
        except ValueError:
            source = _legacy.AssetSelectionSource.UI_CLICK
        try:
            selection = _legacy.AssetReferenceResolver.select_asset(
                state,
                result_set_id=body.resultSetId,
                asset_id=body.assetId,
                ordinal_index=body.index,
                source=source,
                project_id=body.projectId,
            )
        except ValueError as error:
            raise _legacy.HTTPException(status_code=409, detail=str(error)) from error
        _context.service.dialogue_state_service.save(state)
        return {
            "status": "selected",
            "conversationId": conversation_id,
            "selection": selection,
            "message": f"Selected image {body.index + 1}.",
        }

    @_context.app.get("/v1/conversations/{conversation_id}/assets/selection")
    @_context.app.get("/api/v1/conversations/{conversation_id}/assets/selection")
    async def get_conversation_asset_selection(
        conversation_id: str,
        request: _legacy.Request,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.service.dialogue_state_service is None:
            raise _legacy.HTTPException(status_code=503, detail="Dialogue state is not available")
        owner = auth.user_id if auth else _context._workspace_user_id(request)
        if _context.memory_service is not None and not _context.memory_service.conversation_accessible(owner, conversation_id):
            raise _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
        if _context.service.dialogue_state_service.owner_conflict(conversation_id, owner):
            raise _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
        state = _context.service.dialogue_state_service.load(conversation_id, owner)
        return {
            "conversationId": conversation_id,
            "selection": state.selected_asset,
        }

    @_context.app.get("/v1/creative/budget")
    async def creative_budget_status() -> dict[str, _legacy.Any]:
        return _context.creative_budget.get_budget_status()

    @_context.app.post("/v1/creative/budget/snapshot")
    async def update_creative_budget_snapshot(body: _legacy.CreativeBudgetSnapshotBody) -> dict[str, _legacy.Any]:
        _context.creative_budget.set_manual_balance_snapshot(body.balance)
        return _context.creative_budget.get_budget_status()

    @_context.app.get("/v1/creative/models")
    async def creative_models() -> list[dict[str, _legacy.Any]]:
        return [
            {
                "id": model.id,
                "name": model.name,
                "costCredits": model.cost_credits,
                "category": model.category,
                "tier": model.tier,
                "description": model.description,
                "recommendedFor": list(model.recommended_for),
                "costType": model.cost_type,
                "requiresCostCalculation": model.requires_cost_calculation,
            }
            for model in _legacy.CreativeModelRegistry.list_models()
        ]

    def _creative_estimate(model_id: str, width: int, height: int, scale: float) -> dict[str, _legacy.Any]:
        model = _legacy.CreativeModelRegistry.get_model(model_id)
        if model.requires_cost_calculation and model.category == "upscale":
            cost = _legacy.CreativeModelRegistry.calculate_upscale_credits(width, height, scale)
            source = "calculated_estimate"
        else:
            cost = model.cost_credits
            source = "fixed"
        return {
            "modelId": model.id,
            "costCredits": cost,
            "costSource": source,
            "costType": model.cost_type,
            "outputResolution": f"{int(width * scale)}x{int(height * scale)}",
        }
    _context._creative_estimate = _creative_estimate

    @_context.app.get("/v1/creative/estimate")
    async def get_creative_estimate(
        model: str, width: int = 1024, height: int = 1024, scale: float = 2.0
    ) -> dict[str, _legacy.Any]:
        return _context._creative_estimate(model, width, height, scale)

    @_context.app.post("/v1/creative/estimate")
    async def post_creative_estimate(body: _legacy.CreativeEstimateBody) -> dict[str, _legacy.Any]:
        return _context._creative_estimate(body.model, body.width, body.height, body.scale)

    @_context.app.get("/v1/local-services/comfyui")
    @_context.app.get("/api/v1/local-services/comfyui")
    async def comfyui_status() -> _legacy.JSONResponse:
        from hinaa_api.tools.image_generate import comfyui_provider

        readiness = await comfyui_provider.workflow_readiness()
        available = readiness["ready"]
        return _legacy.JSONResponse(
            status_code=200 if available else 503,
            content={
                "status": "ready" if available else "unavailable",
                "service": "ComfyUI",
                "localOnly": True,
                "readiness": readiness,
                "hint": "Start ComfyUI on http://127.0.0.1:8188, then refresh Hinaa Image Studio." if not available else "Local ComfyUI is ready.",
            },
        )

    @_context.app.get("/v1/avatar-assets")
    @_context.app.get("/api/v1/avatar-assets")
    async def avatar_asset_inventory() -> dict[str, _legacy.Any]:
        """List only approved application roots and HINAA-managed avatar assets.

        The response intentionally omits the real filesystem path.
        """
        return {"assets": _context.avatar_assets.inventory()}

    @_context.app.post("/v1/avatar-assets/import", status_code=201)
    @_context.app.post("/api/v1/avatar-assets/import", status_code=201)
    async def import_avatar_asset(file: _legacy.UploadFile = _legacy.File(...)) -> dict[str, _legacy.Any]:
        """Import a user-selected avatar after binary/VRM metadata validation."""
        safe_name = _legacy.Path(file.filename or "avatar.vrm").name
        incoming = _context.avatar_assets.managed_root / ".incoming"
        incoming.mkdir(parents=True, exist_ok=True)
        temporary = incoming / f"{_legacy.uuid4()}-{safe_name}"
        total = 0
        try:
            with temporary.open("wb") as destination:
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > 512 * 1024 * 1024:
                        raise _legacy.AvatarAssetError("Avatar files above 512 MB are not accepted by the local importer.")
                    destination.write(chunk)
            return {"asset": _context.avatar_assets.import_asset(safe_name, temporary)}
        except _legacy.AvatarAssetError as exc:
            raise _legacy.HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            await file.close()
            temporary.unlink(missing_ok=True)

    @_context.app.get("/v1/avatar-assets/{asset_id}/file")
    @_context.app.get("/api/v1/avatar-assets/{asset_id}/file")
    async def get_managed_avatar_asset(asset_id: str) -> _legacy.FileResponse:
        asset = _context.avatar_assets.resolve_managed(asset_id)
        if asset is None:
            raise _legacy.HTTPException(status_code=404, detail="Managed avatar asset not found")
        return _legacy.FileResponse(asset, media_type="model/gltf-binary", filename=asset.name)

    @_context.app.delete("/v1/avatar-assets/{asset_id}")
    @_context.app.delete("/api/v1/avatar-assets/{asset_id}")
    async def delete_managed_avatar_asset(asset_id: str, confirm: bool = False) -> dict[str, bool]:
        if not confirm:
            raise _legacy.HTTPException(status_code=400, detail="Deletion requires explicit confirm=true")
        if not _context.avatar_assets.delete_managed(asset_id):
            raise _legacy.HTTPException(status_code=404, detail="Managed avatar asset not found")
        return {"deleted": True}

    @_context.app.get("/v1/vmc/status")
    async def vmc_status() -> dict[str, _legacy.Any]:
        """Return local VMC receiver health without claiming a bound socket is live tracking."""
        return _legacy.vmc_bridge.diagnostics()

    @_context.app.post("/v1/vmc/test-signal")
    async def vmc_test_signal() -> dict[str, _legacy.Any]:
        """Explicitly inject one labelled synthetic VMC diagnostic signal.

        This exists for local parser/UI diagnostics only. The bridge marks the
        source as synthetic, so clients render Test Signal rather than LIVE.
        """
        return _legacy.vmc_bridge.inject_test_signal()

    @_context.app.websocket("/ws/vmc")
    async def vmc_websocket(ws: _legacy.WebSocket) -> None:
        """WebSocket endpoint — streams VSeeFace face tracking data to frontend.

        VSeeFace → UDP 39539 → vmc_bridge → this WS → frontend AvatarPresence
        """
        if _context.active_settings.auth_mode == "clerk":
            # Browser sockets cannot carry a bearer header. Use the same
            # authenticated, single-use ticket as voice, in the first frame.
            await ws.accept()
            try:
                hello = await _legacy.asyncio.wait_for(ws.receive_json(), timeout=10)
                ticket = hello.get("authTicket") if isinstance(hello, dict) else None
                if not isinstance(ticket, str) or _legacy.realtime_tickets.consume(ticket) is None:
                    await ws.close(code=4401)
                    return
            except (TimeoutError, ValueError, _legacy.WebSocketDisconnect):
                await ws.close(code=4401)
                return
            # add_client also accepts, so register the accepted socket directly.
            await _legacy.vmc_bridge.add_client(ws, accepted=True)
        else:
            await _legacy.vmc_bridge.add_client(ws)
        try:
            while True:
                # Keep connection alive; bridge pushes data on UDP receipt
                await ws.receive_text()
        except _legacy.WebSocketDisconnect:
            pass
        finally:
            _legacy.vmc_bridge.remove_client(ws)

    @_context.app.get("/healthz")
    async def process_liveness() -> dict[str, str]:
        # Liveness only: never touches the DB or providers.
        return {"status": "ok", "service": "hinaa-api", "version": _legacy.__version__}

    @_context.app.get("/health")
    async def health_alias() -> _legacy.JSONResponse:
        return await _context.readiness()

    @_context.app.get("/health/ready")
    @_context.app.get("/readyz")
    async def readiness() -> _legacy.JSONResponse:
        if _context.active_settings.provider_mode == "openai":
            missing = _context.active_settings.missing_openai_voice_configuration()
        elif _context.active_settings.provider_mode == "custom":
            missing = _context.active_settings.missing_custom_voice_configuration()
        elif _context.active_settings.provider_mode == "agent-router":
            missing = _context.active_settings.missing_agent_router_voice_configuration()
        elif _context.active_settings.provider_mode == "real":
            missing = _context.active_settings.missing_real_configuration()
        else:
            missing = []
        database = await _legacy.check_database(_context.session_factory)
        ready = not missing and database["ok"]
        # The HTTP code stays a readiness contract: only absent configuration
        # fails it. `status` is held to a higher bar than "the env vars exist",
        # because a deployment whose configured brain never answered used to report
        # ok while every reply came from a fallback.
        routing = _legacy._routing_truth(_context.active_settings, _context.active_settings.provider_mode)
        return _legacy.JSONResponse(
            status_code=200 if ready else 503,
            content={
                "status": "ok" if ready and routing["requestedServed"] else "degraded",
                "mode": _context.active_settings.provider_mode,
                "answeredBy": routing["answeredBy"],
                "requestedServed": routing["requestedServed"],
                "fallback": routing["fallback"],
                "routing": routing["reason"],
                "missingConfiguration": missing,
                "database": database,
                "persistenceEnabled": _context.active_settings.persistence_enabled,
                "memoryRuntime": memory_runtime(_context.active_settings, _context.memory_service),
                "authMode": _context.active_settings.auth_mode,
                "authSafety": _legacy.auth_safety_report(_context.active_settings),
                "promptVersion": _legacy.PROMPT_VERSION,
            },
        )
    _context.readiness = readiness

    @_context.app.get("/v1/diagnostics/context")
    async def context_diagnostics() -> dict[str, object]:
        """Phase B2/B2.1 developer inspector (directive §37/§38).

        Exposes the recent per-turn context manifests (profile, includes,
        excludes, why) so a developer can answer why-did-Hina-forget questions.
        Diagnostics-shaped: metadata only, no prompt content, no secrets.
        """
        manifests = list(getattr(_context.service, "_context_manifests", []) or [])
        return {
            "recentTurns": manifests[-20:],
            "compilerConfigured": hasattr(_context.service, "context_compiler"),
            "canonicalSelectionEnabled": True,
            "episodeSummarizerConfigured": _context.service.episode_summarizer is not None,
        }

    @_context.app.get("/v1/diagnostics/voice")
    async def voice_diagnostics() -> dict[str, object]:
        """Return configuration readiness only; never expose or probe a secret implicitly.

        A minimal real synthesis remains an explicit verification action because
        it consumes a third-party provider request. Until that action runs, the
        authentication and synthesis fields remain unknown rather than guessed.
        """
        credential_present = bool(
            _context.active_settings.elevenlabs_api_key
            and _context.active_settings.elevenlabs_api_key.get_secret_value()
        )
        return {
            "provider": "elevenlabs",
            "configured": _context.active_settings.elevenlabs_configured,
            "credentialPresent": credential_present,
            "hinaaVoicePresent": bool(_context.active_settings.elevenlabs_hinaa_voice_id.strip()),
            "hiroVoicePresent": bool(_context.active_settings.elevenlabs_hiro_voice_id.strip()),
            "modelConfigured": bool(_context.active_settings.elevenlabs_model_id.strip()),
            "endpointReachable": None,
            "authenticationValid": None,
            "synthesisValid": None,
            "lastSuccessAt": None,
            "lastErrorCode": None if credential_present else "CREDENTIAL_MISSING",
        }
