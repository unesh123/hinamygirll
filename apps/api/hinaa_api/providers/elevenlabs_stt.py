"""Moved definitions; public import paths are preserved by hinaa_api.providers.elevenlabs."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.providers.elevenlabs")

class ElevenLabsSTTProvider:
    """ElevenLabs Scribe v2 Realtime STT provider adapter."""

    id: str = "elevenlabs-scribe-v2"

    def __init__(self, config: _legacy.ElevenLabsConfig) -> None:
        self._config = config
        self._last_final_transcript: str = ""

    async def transcribe(self, pcm: bytes, language: str = "ne") -> _legacy.ProviderResult[str]:
        import time
        import io
        import wave
        import httpx

        if not pcm:
            return _legacy.ProviderResult("", "elevenlabs-scribe-v2", 0)

        start = time.time()

        wav_io = io.BytesIO()
        with wave.open(wav_io, 'wb') as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(16000)
            wav_file.writeframes(pcm)

        audio_bytes = wav_io.getvalue()

        url = f"{self._config.base_url}/v1/speech-to-text"
        headers = {
            "xi-api-key": self._config.api_key,
        }
        files = {
            "file": ("audio.wav", audio_bytes, "audio/wav")
        }
        data = {
            "model_id": "scribe_v2",
            "tag_audio_events": "false",
            "diarize": "false",
            "num_speakers": "1",
        }
        # Explicit language code hint: ElevenLabs Scribe v2 requires "language_code"
        # for non-English audio (e.g. "hin" for Hindi/Hinglish, "nep" for Nepali).
        lang = (language or "").lower()
        if not lang or lang in ("auto", "default") or any(h in lang for h in ("hi", "hin", "mixed")):
            data["language_code"] = "hin"
        elif any(n in lang for n in ("ne", "nep")):
            data["language_code"] = "nep"
        elif "en" in lang:
            data["language_code"] = "eng"
        elif lang:
            data["language_code"] = lang[:3]

        from hinaa_api.errors import HinaaError

        result_text = ""
        try:
            client = _legacy._shared_client()
            response = await client.post(
                url, headers=headers, files=files, data=data,
                timeout=self._config.request_timeout_s,
            )
            if response.status_code == 200:
                raw_text = response.json().get("text", "")
                # Clean out non-verbal audio event markers like [tone], [laughter], [music], [sigh], etc.
                import re
                result_text = re.sub(r"\[[a-zA-Z0-9_\s-]+\]", "", raw_text).strip()
                _legacy.logger.info("ElevenLabs STT raw: %r -> cleaned: %r", raw_text, result_text)
            else:
                # Previously this branch only logged and returned "", which the
                # realtime layer treated as "the user said nothing" — making
                # every STT failure look like Hinaa is deaf. Raise instead so
                # the client sees the real failure code.
                _legacy.logger.error("ElevenLabs STT error %s: %s", response.status_code, response.text)
                mapped = _legacy.map_elevenlabs_http_error(response.status_code)
                raise HinaaError(
                    f"ELEVENLABS_STT_{mapped.value.upper()}",
                    f"ElevenLabs speech recognition failed (HTTP {response.status_code}).",
                    503,
                    True,
                )
        except HinaaError:
            raise
        except httpx.TimeoutException as exc:
            raise HinaaError(
                "ELEVENLABS_STT_TIMEOUT",
                "ElevenLabs speech recognition timed out.",
                504,
                True,
            ) from exc
        except Exception as exc:
            _legacy.logger.exception("ElevenLabs STT request failed")
            raise HinaaError(
                "ELEVENLABS_STT_REQUEST_FAILED",
                "ElevenLabs speech recognition request failed.",
                503,
                True,
            ) from exc

        elapsed_ms = int((time.time() - start) * 1000)
        return _legacy.ProviderResult(result_text, "elevenlabs-scribe-v2", elapsed_ms)

    def filter_transcript(self, text: str, is_final: bool = False) -> str | None:
        """Filters empty finals, duplicate finals, and preserves Devanagari/multilingual scripts."""
        cleaned = text.strip()
        if not cleaned:
            return None
        if is_final:
            if cleaned == self._last_final_transcript:
                return None
            self._last_final_transcript = cleaned
        return cleaned
