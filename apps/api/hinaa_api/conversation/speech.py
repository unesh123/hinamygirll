"""ConversationService domain methods; public exports remain at hinaa_api.services."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.services")

class Speech:
    def _get_deepgram_tts_provider(self) -> _legacy.DeepgramTTSProvider | None:
        if not self.settings.deepgram_configured:
            return None
        assert self.settings.deepgram_api_key
        if self._deepgram_tts_provider is None:
            if hasattr(self.router, "_deepgram_tts_provider") and self.router._deepgram_tts_provider is not None:
                self._deepgram_tts_provider = self.router._deepgram_tts_provider
            else:
                self._deepgram_tts_provider = _legacy.DeepgramTTSProvider(
                    api_key=self.settings.deepgram_api_key.get_secret_value(),
                    base_url=self.settings.deepgram_base_url,
                )
        return self._deepgram_tts_provider
    async def transcribe(self, pcm: bytes, language: str, mode: str) -> _legacy.ProviderResult[str]:
        attempts: list[str] = []
        for provider in self.router.stt_candidates(mode, language):
            try:
                async with _legacy.asyncio.timeout(self.settings.provider_timeout_seconds):
                    result = await provider.transcribe(pcm, language)
            except TimeoutError:
                attempts.append(f"{provider.id}=timeout")
                _legacy.logger.warning("STT %s timed out; trying the next provider", provider.id)
                continue
            except _legacy.HinaaError as error:
                if not error.retryable:
                    # "Not configured" is a fact about this vendor, not a flake.
                    # Another provider cannot make it truer, so say it plainly.
                    raise
                attempts.append(f"{provider.id}={error.code}")
                _legacy.logger.warning(
                    "STT %s rejected the audio (%s: %s); trying the next provider",
                    provider.id, error.code, error.developer_message or error.message,
                )
                continue
            except Exception as error:
                attempts.append(f"{provider.id}={type(error).__name__}")
                _legacy.logger.warning("STT %s failed unexpectedly", provider.id, exc_info=True)
                continue
            if result.value.strip():
                return result
            attempts.append(f"{provider.id}=empty")
        raise _legacy.HinaaError(
            "STT_UNAVAILABLE",
            "I could not make out any words in that.",
            504,
            True,
            developer_message="; ".join(attempts) or "no speech-to-text provider configured",
        ) from None
    async def synthesize(self, request: _legacy.SpeechRequest) -> _legacy.ProviderResult[bytes]:
        # The speaker button reads the same text the bubble shows, so the voice
        # channel gets the shaping the Talk path already applies: emoji and the
        # pet name stay on screen and are never read aloud. A reply that is
        # nothing but decoration keeps its original text instead of going silent.
        text = _legacy.speech_text_for_tts(request.text) or request.text
        try:
            async with _legacy.asyncio.timeout(12.0 if request.realtime else max(25.0, self.settings.provider_timeout_seconds)):
                provider = self.router.tts(request.providerMode, request.companionId, request.voiceEngine)
                if isinstance(provider, _legacy.DeepgramTTSProvider):
                    dg_voice = (
                        self.settings.deepgram_tts_model_hiro
                        if request.companionId == "hiro"
                        else self.settings.deepgram_tts_model_hinaa
                    )
                    try:
                        return await provider.synthesize(text, voice=dg_voice)
                    except Exception as dg_err:
                        _legacy.logger.warning("Deepgram synthesis failed (%s), attempting secondary voice fallback: %s", type(dg_err).__name__, dg_err)
                        if self.settings.fish_audio_configured and self.settings.fish_audio_voice_ids[0]:
                            try:
                                voice_id = (
                                    self.settings.fish_audio_hiro_voice_id
                                    if request.companionId == "hiro" and self.settings.fish_audio_hiro_voice_id
                                    else self.settings.fish_audio_hinaa_voice_id
                                )
                                fa = _legacy.FishAudioTTSProvider(
                                    _legacy.FishAudioConfig(
                                        api_key=self.settings.fish_audio_api_key.get_secret_value(),
                                        base_url=self.settings.fish_audio_base_url,
                                        voice_id=voice_id,
                                        model_id=self.settings.fish_audio_model_id,
                                        output_format=self.settings.fish_audio_output_format,
                                        request_timeout_s=self.settings.fish_audio_timeout_seconds,
                                    )
                                )
                                return await fa.synthesize(
                                    text,
                                    voice=voice_id,
                                    language_hint=request.language.split("-")[0] if request.language != "mixed" else "auto",
                                )
                            except Exception as fa_err:
                                _legacy.logger.warning("Secondary Fish Audio fallback failed: %s", fa_err)
                        if self.settings.elevenlabs_configured:
                            try:
                                el_provider = _legacy.make_elevenlabs_provider(
                                    self.elevenlabs_config(), mode=self.settings.elevenlabs_transport
                                )
                                el_voice = (
                                    self.settings.elevenlabs_hiro_voice_id
                                    if request.companionId == "hiro"
                                    else self.settings.elevenlabs_hinaa_voice_id
                                )
                                return await el_provider.synthesize_full(text, voice_id=el_voice)
                            except Exception as el_err:
                                _legacy.logger.warning("Secondary ElevenLabs fallback failed: %s", el_err)
                        raise
                if isinstance(
                    provider,
                    (
                        _legacy.ElevenLabsHTTPStreamingProvider,
                        _legacy.ElevenLabsWebSocketStreamingProvider,
                    ),
                ):
                    voice_id = (
                        self.settings.elevenlabs_hiro_voice_id
                        if request.companionId == "hiro"
                        else self.settings.elevenlabs_hinaa_voice_id
                    )
                    return await self._voice_with_fallback(
                        provider,
                        text=text,
                        companion_id=request.companionId,
                        voice_id=voice_id,
                        model_id=(_legacy.choose_live_tts_model(
                            text,
                            configured_model=self.settings.elevenlabs_model_id,
                            fast_model=self.settings.elevenlabs_tts_model_fast,
                            nepali_model=self.settings.elevenlabs_tts_model_nepali,
                        ) if request.realtime else _legacy.choose_text_tts_model(
                            text,
                            configured_model=self.settings.elevenlabs_model_id,
                            nepali_model=self.settings.elevenlabs_tts_model_nepali,
                        )),
                        # Without this the bubble voice falls back to the "warm"
                        # performance pace, and the two speech channels disagree on
                        # how fast she talks. One calibration ("natural") is the
                        # single source of truth for both live and bubble voice.
                        rate=_legacy.resolve_calibration("natural").rate,
                    )
                voice = _legacy.resolve_voice(
                    request.companionId,
                    self.settings.azure_speech_female_voice,
                    self.settings.azure_speech_male_voice,
                    request.language,
                )
                if isinstance(provider, _legacy.FishAudioTTSProvider):
                    voice_id = self.settings.fish_audio_voice_ids[0 if request.companionId == "hinaa" else 1]
                    try:
                        return await provider.synthesize(
                            text,
                            voice=voice_id,
                            language_hint=request.language.split("-")[0] if request.language != "mixed" else "auto",
                        )
                    except Exception as fa_err:
                        _legacy.logger.warning("Fish Audio synthesis failed (%s), falling back to secondary voice: %s", type(fa_err).__name__, fa_err)
                        if self.settings.deepgram_configured:
                            dg_voice = (
                                self.settings.deepgram_tts_model_hiro
                                if request.companionId == "hiro"
                                else self.settings.deepgram_tts_model_hinaa
                            )
                            dg = self._get_deepgram_tts_provider()
                            if dg is not None:
                                return await dg.synthesize(text, voice=dg_voice)
                            raise
                return await provider.synthesize(text, voice)
        except TimeoutError as error:
            raise _legacy.HinaaError(
                "PROVIDER_TIMEOUT", "Voice synthesis took too long.", 504, True
            ) from error
    async def _voice_with_fallback(
        self,
        provider,
        *,
        text: str,
        companion_id: _legacy.CompanionId,
        voice_id: str,
        model_id: str,
        delivery_mode: str = "warm",
        rate: float | None = None,
        turn_id: str | None = None,
    ) -> _legacy.ProviderResult[bytes]:
        """Speak with ElevenLabs, or with the Deepgram Aura fallback if it refuses.

        Her voice is an identity, so the primary is never silently skipped. But an
        account that runs out of characters must not leave her mute: when the
        vendor answers with a status another vendor can cure, the reply is spoken
        by the configured fallback and the degradation is written to the run
        ledger, where the owner reads the reason instead of hearing silence.
        """
        if _legacy.voice_on_cooldown(_legacy._ELEVENLABS_PROVIDER):
            # The account already refused us inside this window; do not make the
            # owner wait through the same vendor timeout before she speaks.
            cooled = await self._deepgram_voice(
                text=text, companion_id=companion_id, turn_id=turn_id
            )
            if cooled is not None:
                return cooled
        ledger = _legacy.get_run_ledger()
        started = _legacy.time.perf_counter()
        try:
            async with _legacy.asyncio.timeout(max(15.0, self.settings.provider_timeout_seconds)):
                result = await provider.synthesize_full(
                    text,
                    voice=voice_id,
                    delivery_mode=delivery_mode,
                    companion_id=companion_id,
                    model_id=model_id,
                    rate=rate,
                )
            ledger.record_tts(
                provider="elevenlabs",
                voice_id=voice_id,
                model_id=model_id,
                output_format=self.settings.elevenlabs_output_format,
                latency_ms=int((_legacy.time.perf_counter() - started) * 1000),
                ok=True,
                audio_bytes=len(result.value),
                turn_id=turn_id,
            )
            return result
        except Exception as error:
            _legacy.note_voice_failure(_legacy._ELEVENLABS_PROVIDER, error)
            ledger.record_tts(
                provider="elevenlabs",
                voice_id=voice_id,
                model_id=model_id,
                output_format=self.settings.elevenlabs_output_format,
                latency_ms=int((_legacy.time.perf_counter() - started) * 1000),
                ok=False,
                error=str(error),
                turn_id=turn_id,
            )
            fallback = await self._deepgram_fallback(
                text=text, companion_id=companion_id, cause=error, turn_id=turn_id
            )
            if fallback is not None:
                return fallback
            raise _legacy.HinaaError(
                "TTS_FAILED", f"ElevenLabs TTS failed: {error}", 503, True
            ) from error
    async def _deepgram_fallback(
        self,
        *,
        text: str,
        companion_id: _legacy.CompanionId,
        cause: Exception,
        turn_id: str | None = None,
    ) -> _legacy.ProviderResult[bytes] | None:
        """Last-resort voice. Returns None when there is nothing to fall back to."""
        if not self.settings.deepgram_configured or not _legacy.is_fallback_worthy(cause):
            return None
        return await self._deepgram_voice(
            text=text, companion_id=companion_id, turn_id=turn_id
        )
    async def _deepgram_voice(
        self,
        *,
        text: str,
        companion_id: _legacy.CompanionId,
        turn_id: str | None = None,
    ) -> _legacy.ProviderResult[bytes] | None:
        """Speak with the configured Aura fallback voice, or None if it fails."""
        if not self.settings.deepgram_configured:
            return None
        assert self.settings.deepgram_api_key
        voice = _legacy.fallback_voice_id(
            companion_id,
            hinaa_voice=self.settings.deepgram_tts_model_hinaa,
            hiro_voice=self.settings.deepgram_tts_model_hiro,
        )
        provider = self._get_deepgram_tts_provider()
        if provider is None:
            return None
        ledger = _legacy.get_run_ledger()
        started = _legacy.time.perf_counter()
        try:
            async with _legacy.asyncio.timeout(max(20.0, self.settings.provider_timeout_seconds)):
                result = await provider.synthesize(text, voice=voice)
            _legacy.logger.warning(
                "Voice fell back to Deepgram Aura %s: primary voice refused",
                voice,
            )
            ledger.record_tts(
                provider="deepgram-fallback",
                voice_id=voice,
                model_id=voice,
                output_format="wav",
                latency_ms=int((_legacy.time.perf_counter() - started) * 1000),
                ok=True,
                audio_bytes=len(result.value),
                turn_id=turn_id,
            )
            return result
        except Exception as error:
            _legacy.logger.error("Voice fallback also failed: %s", error)
            ledger.record_tts(
                provider="deepgram-fallback",
                voice_id=voice,
                model_id=voice,
                output_format="wav",
                latency_ms=int((_legacy.time.perf_counter() - started) * 1000),
                ok=False,
                error=str(error),
                turn_id=turn_id,
            )
            return None
    async def synthesize_text(
        self,
        text: str,
        companion_id: _legacy.CompanionId,
        mode: _legacy.ProviderMode,
        calibration: str = "natural",
        rate: float | None = None,
        pitch_semitones: float | None = None,
        volume: float | None = None,
        delivery_mode: str = "warm",
        language: str = "mixed",
        live: bool = False,
        voice_engine: str | None = None,
    ) -> _legacy.ProviderResult[bytes]:
        provider = self.router.tts(mode, companion_id, voice_engine)
        if isinstance(provider, _legacy.DeepgramTTSProvider):
            has_devanagari = bool(_legacy.re.search(r"[\u0900-\u097F]", text))
            if has_devanagari and self.settings.azure_configured:
                # Deepgram Aura is English-only and cannot pronounce Devanagari.
                # Azure hi-IN-SwaraNeural is the authentic native Indian Hindi voice!
                try:
                    azure_voice = (
                        self.settings.azure_speech_male_voice
                        if companion_id == "hiro"
                        else self.settings.azure_speech_female_voice
                    )
                    azure_provider = _legacy.AzureSpeechProvider(
                        self.settings.azure_speech_key.get_secret_value(),
                        self.settings.azure_speech_region,
                    )
                    return await azure_provider.synthesize_calibrated(text, azure_voice, 1.15, 0.5, 1.0)
                except Exception as az_err:
                    _legacy.logger.warning("Azure Hindi speech synthesis attempt: %s", az_err)

            dg_voice = (
                self.settings.deepgram_tts_model_hiro
                if companion_id == "hiro"
                else self.settings.deepgram_tts_model_hinaa
            )
            try:
                async with _legacy.asyncio.timeout(max(30.0, self.settings.provider_timeout_seconds)):
                    return await provider.synthesize(text, voice=dg_voice)
            except Exception as deepgram_err:
                _legacy.logger.warning("Deepgram synthesis failed (%s), attempting secondary fallback: %s", type(deepgram_err).__name__, deepgram_err)
                if self.settings.fish_audio_configured and self.settings.fish_audio_voice_ids[0]:
                    try:
                        voice_id = (
                            self.settings.fish_audio_hiro_voice_id
                            if companion_id == "hiro" and self.settings.fish_audio_hiro_voice_id
                            else self.settings.fish_audio_hinaa_voice_id
                        )
                        fa = _legacy.FishAudioTTSProvider(
                            _legacy.FishAudioConfig(
                                api_key=self.settings.fish_audio_api_key.get_secret_value(),
                                base_url=self.settings.fish_audio_base_url,
                                voice_id=voice_id,
                                model_id=self.settings.fish_audio_model_id,
                                output_format=self.settings.fish_audio_output_format,
                                request_timeout_s=self.settings.fish_audio_timeout_seconds,
                            )
                        )
                        return await fa.synthesize(text, voice=voice_id)
                    except Exception:
                        pass
                if self.settings.azure_configured:
                    try:
                        azure_voice = (
                            self.settings.azure_speech_male_voice
                            if companion_id == "hiro"
                            else self.settings.azure_speech_female_voice
                        )
                        azure_provider = _legacy.AzureSpeechProvider(
                            self.settings.azure_speech_key.get_secret_value(),
                            self.settings.azure_speech_region,
                        )
                        return await azure_provider.synthesize_calibrated(text, azure_voice, 1.1, 0.5, 1.0)
                    except Exception as az_err:
                        _legacy.logger.warning("Azure Speech fallback also failed: %s", az_err)
                raise _legacy.HinaaError("TTS_FAILED", f"Deepgram TTS failed: {deepgram_err}", 503, True) from deepgram_err

        if isinstance(provider, _legacy.FishAudioTTSProvider):
            # Language hint auto-detects Nepali (Devanagari) vs English per turn.
            voice_id = (
                self.settings.fish_audio_voice_ids[0]
                if companion_id == "hinaa"
                else self.settings.fish_audio_voice_ids[1]
            )
            if not voice_id:
                raise _legacy.HinaaError("TTS_FAILED", "Fish Audio voice id is not configured.", 503, True)
            try:
                async with _legacy.asyncio.timeout(self.settings.provider_timeout_seconds):
                    return await provider.synthesize(text, voice=voice_id, language_hint=language.split("-")[0] if language != "mixed" else "auto")
            except Exception as error:
                raise _legacy.HinaaError("TTS_FAILED", f"Fish Audio TTS failed: {error}", 503, True) from error
        if isinstance(
            provider,
            (_legacy.ElevenLabsHTTPStreamingProvider, _legacy.ElevenLabsWebSocketStreamingProvider),
        ):
            # Select per-companion voice ID
            if companion_id == "hiro":
                voice_id = self.settings.elevenlabs_hiro_voice_id
            else:
                voice_id = self.settings.elevenlabs_hinaa_voice_id
            # A live turn buys latency with the fast model; typed chat keeps the
            # configured voice. Both go to a Nepali-capable model when the text
            # is Nepali, which is the only case where the configured model is
            # provably unable to say what she was asked to say.
            chosen_model = (
                _legacy.choose_live_tts_model(
                    text,
                    configured_model=self.settings.elevenlabs_model_id,
                    fast_model=self.settings.elevenlabs_tts_model_fast,
                    nepali_model=self.settings.elevenlabs_tts_model_nepali,
                )
                if live
                else _legacy.choose_text_tts_model(
                    text,
                    configured_model=self.settings.elevenlabs_model_id,
                    nepali_model=self.settings.elevenlabs_tts_model_nepali,
                )
            )
            return await self._voice_with_fallback(
                provider,
                text=text,
                companion_id=companion_id,
                voice_id=voice_id,
                model_id=chosen_model,
                delivery_mode=delivery_mode,
                # Same rule as the Azure path below: an explicit rate wins,
                # otherwise the calibration decides. The live client sends
                # "natural" and has no picker, so this value is her pace.
                rate=rate if rate is not None else _legacy.resolve_calibration(calibration).rate,
            )
        if mode in {"mock", "local"}:
            return await self.synthesize(
                _legacy.SpeechRequest(text=text, companionId=companion_id, providerMode=mode)
            )
        if not isinstance(provider, _legacy.AzureSpeechProvider):
            raise _legacy.HinaaError("TTS_FAILED", "Speech synthesis provider is unavailable.", 503, True)
        voice = _legacy.resolve_voice(
            companion_id,
            self.settings.azure_speech_female_voice,
            self.settings.azure_speech_male_voice,
            language,
        )
        tuning = _legacy.resolve_calibration(calibration)
        try:
            async with _legacy.asyncio.timeout(self.settings.provider_timeout_seconds):
                return await provider.synthesize_calibrated(
                    text,
                    voice,
                    rate if rate is not None else tuning.rate,
                    pitch_semitones if pitch_semitones is not None else tuning.pitch_semitones,
                    volume if volume is not None else tuning.volume,
                )
        except TimeoutError as error:
            raise _legacy.HinaaError(
                "PROVIDER_TIMEOUT", "Voice synthesis took too long.", 504, True
            ) from error
