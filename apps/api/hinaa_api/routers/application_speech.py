"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_speech(_context):
    @_context.app.post("/v1/text/humanize", response_model=_legacy.TextHumanizerResponse)
    async def text_humanize(body: _legacy.TextHumanizerRequest) -> _legacy.TextHumanizerResponse:
        import re

        text = body.text

        protected_map = {}
        counter = [0]

        def repl_protect(m):
            key = f"[[PROTECTED_SPAN_{counter[0]}]]"
            protected_map[key] = m.group(0)
            counter[0] += 1
            return key

        # Code
        text = re.sub(r'```.*?```', repl_protect, text, flags=re.DOTALL)
        text = re.sub(r'`[^`]+`', repl_protect, text)

        # Markdown Links
        text = re.sub(r'\[([^\]]+)\]\([^\)]+\)', repl_protect, text)
        # Raw Links
        text = re.sub(r'https?://[^\s]+', repl_protect, text)

        # Citations: [1], [1, 2]
        text = re.sub(r'\[\d+(?:,\s*\d+)*\]', repl_protect, text)

        # Paths: C:\foo\bar or /foo/bar
        text = re.sub(r'(?:[a-zA-Z]:\\|/)(?:[\w.-]+(?:\\|/))*[\w.-]+', repl_protect, text)

        # Numbers
        text = re.sub(r'\b\d+(?:\.\d+)?\b', repl_protect, text)

        # Emails
        text = re.sub(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}', repl_protect, text)

        # Hindi (Devanagari)
        text = re.sub(r'[\u0900-\u097F]+', repl_protect, text)

        external_transfer = False
        review_metrics = None
        review_ideas = None

        if body.action == "review":
            humanized = text
            sentences = [s.strip() for s in re.split(r'[.!?]+', body.text) if s.strip()]
            paragraphs = [p.strip() for p in body.text.split('\n\n') if p.strip()]

            word_count = len(re.findall(r'\b\w+\b', body.text))
            english_word_count = len(re.findall(r'\b[A-Za-z]+\b', body.text))

            long_sentences = 0
            dense_paragraphs = 0
            ideas = []

            openings = []
            for s in sentences:
                if re.search(r'[\u0900-\u097F]', s):
                    continue

                words = re.findall(r'\b[A-Za-z]+\b', s)
                if words:
                    opening = words[0].lower()
                    if openings and openings[-1] == opening:
                        ideas.append(f"Repetition: Consider varying sentence openings. Multiple sentences start with '{opening}'.")
                    openings.append(opening)

                    if len(words) > 30:
                        long_sentences += 1

            if long_sentences > 0:
                ideas.append(f"Length: Found {long_sentences} sentences over 30 words. Consider breaking them up for clarity.")

            for p in paragraphs:
                p_sentences = [s.strip() for s in re.split(r'[.!?]+', p) if s.strip()]
                p_words = len(re.findall(r'\b\w+\b', p))
                if len(p_sentences) > 5 or p_words > 100:
                    dense_paragraphs += 1

            if dense_paragraphs > 0:
                ideas.append(f"Density: Found {dense_paragraphs} dense paragraphs. Try splitting them to improve readability.")

            fillers = [r'\bactually\b', r'\bbasically\b', r'\bliterally\b', r'\bjust\b', r'\bvery\b']
            filler_count = sum(len(re.findall(f, body.text, flags=re.IGNORECASE)) for f in fillers)

            if filler_count > 0:
                ideas.append(f"Filler: Detected {filler_count} filler words. Removing them tightens the prose.")

            review_metrics = {
                "wordCount": word_count,
                "englishWordCount": english_word_count,
                "sentenceCount": len(sentences),
                "longEnglishSentences": long_sentences,
                "denseParagraphs": dense_paragraphs
            }
            review_ideas = ideas

        elif body.providerMode == "local":
            text = re.sub(r'\s+', ' ', text)
            fillers = [r'\bactually\b', r'\bbasically\b', r'\bliterally\b', r'\bjust\b', r'\bvery\b']
            for f in fillers:
                text = re.sub(f, '', text, flags=re.IGNORECASE)

            text = re.sub(r'\s+', ' ', text).strip()
            humanized = text
        else:
            # We enforce externalTextTransfer=False for this tool per requirements.
            external_transfer = False
            from hinaa_api.prompts.models import PromptPackage, PersonalitySettings, MoodSnapshot

            mode_prompts = {
                "natural": "Rewrite this text to sound more natural, flowing, and human-like. Fix typos but do not change the core meaning or facts.",
                "warm": "Rewrite this text to sound warm, empathetic, supportive, and friendly. Do not change the facts.",
                "professional": "Rewrite this text to sound professional, objective, and clear for a workplace setting.",
                "concise": "Rewrite this text to be as concise, brief, and direct as possible. Remove all filler."
            }
            instruction = mode_prompts.get(body.mode, mode_prompts["natural"])

            prompt = PromptPackage(
                companion_id="hinaa",
                interaction_mode="rest",
                system_instruction=f"You are a writing quality assistant. {instruction}\nReturn ONLY the final rewritten text. DO NOT add conversational filler like 'Here is the rewrite:'. Preserve any [[PROTECTED_*]] markers exactly as they appear.",
                user_contents=text,
                layers=[],
                prompt_version="1",
                safety_policy_version="1",
                companion_profile_version="1",
                fingerprint="humanizer",
                response_depth="conversational",
                language="en-US",
                personality=PersonalitySettings(),
                mood=MoodSnapshot(valence=0.0, arousal=0.0)
            )

            provider = _context.service._router.get_provider(body.providerMode, body.brainModel)

            try:
                humanized = await provider._chat_text(prompt)
                humanized = humanized.strip()
            except Exception as e:
                _legacy.logger.error(f"Humanizer LLM error: {e}")
                humanized = text

        for key, val in protected_map.items():
            humanized = humanized.replace(key, val)

        return _legacy.TextHumanizerResponse(
            originalText=body.text,
            humanizedText=humanized,
            protectedSpans=len(protected_map),
            externalTextTransfer=external_transfer,
            mode=body.mode,
            reviewMetrics=review_metrics,
            reviewIdeas=review_ideas
        )

    @_context.app.post("/v1/speech/synthesis/timed")
    @_context.app.post("/api/v1/speech/synthesis/timed")
    async def synthesize_timed(body: _legacy.SpeechRequest) -> _legacy.Response:
        """Audio plus vendor character timing for lip-sync.

        Opt-in and ElevenLabs-only. When timing is unavailable it still returns
        the audio with an empty alignment, so the client falls back to the text
        estimate and nothing is lost.
        """
        import base64
        import json as _json

        from hinaa_api.providers.elevenlabs import ElevenLabsHTTPStreamingProvider
        from hinaa_api.voice_performance import speech_text_for_tts

        started = _legacy.perf_counter()
        provider = _context.service.router.tts(body.providerMode, body.companionId, body.voiceEngine)
        if not isinstance(provider, ElevenLabsHTTPStreamingProvider):
            result = await _context.service.synthesize(body)
            final_audio, media_type = _legacy.ensure_wav_or_mp3(result.value, sample_rate=24_000)
            alignment: list[dict] | None = None
            provider_name = result.provider
        else:
            text = speech_text_for_tts(body.text) or body.text
            voice_id = (
                _context.service.settings.elevenlabs_hiro_voice_id
                if body.companionId == "hiro"
                else _context.service.settings.elevenlabs_hinaa_voice_id
            )
            try:
                audio_bytes, speech_alignment, _ms = await provider.synthesize_timed(
                    text, voice=voice_id
                )
                final_audio, media_type = _legacy.ensure_wav_or_mp3(audio_bytes, sample_rate=24_000)
                alignment = (
                    [
                        {"char": c, "startMs": s, "durationMs": d}
                        for c, s, d in zip(
                            speech_alignment.characters,
                            speech_alignment.start_times_ms,
                            speech_alignment.durations_ms,
                            strict=True,
                        )
                    ]
                    if speech_alignment is not None
                    else None
                )
                provider_name = "elevenlabs"
            except Exception:
                result = await _context.service.synthesize(body)
                final_audio, media_type = _legacy.ensure_wav_or_mp3(result.value, sample_rate=24_000)
                alignment = None
                provider_name = result.provider
        filename = "hinaa-turn.mp3" if media_type == "audio/mpeg" else "hinaa-turn.wav"
        alignment_header = base64.b64encode(
            _json.dumps(alignment or []).encode("utf-8")
        ).decode("ascii")
        return _legacy.Response(
            final_audio,
            media_type=media_type,
            headers={
                "X-HINAA-Provider": provider_name,
                "X-HINAA-Latency-Ms": str(int((_legacy.perf_counter() - started) * 1000)),
                "X-HINAA-Alignment": alignment_header,
                "Content-Disposition": f'inline; filename="{filename}"',
            },
        )

    @_context.app.post("/v1/speech/synthesis")
    @_context.app.post("/api/v1/speech/synthesis")
    async def synthesize(body: _legacy.SpeechRequest) -> _legacy.Response:
        started = _legacy.perf_counter()
        result = await _context.service.synthesize(body)
        final_audio, media_type = _legacy.ensure_wav_or_mp3(result.value, sample_rate=24_000)
        filename = "hinaa-turn.mp3" if media_type == "audio/mpeg" else "hinaa-turn.wav"
        return _legacy.Response(
            final_audio,
            media_type=media_type,
            headers={
                "X-HINAA-Provider": result.provider,
                "X-HINAA-Latency-Ms": str(result.latency_ms),
                "X-HINAA-Total-Ms": str(int((_legacy.perf_counter() - started) * 1000)),
                "Content-Disposition": f'inline; filename="{filename}"',
            },
        )
