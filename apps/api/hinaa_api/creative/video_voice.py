"""ElevenLabs calls a video soundtrack needs: timed speech, sound effects, transcription.

Kept apart from the live-voice providers: a video line wants the whole clip and
its character timings in one response (with-timestamps), never a stream, and
the transcription only checks the finished file. Tests replace `make_client`.
"""

from __future__ import annotations

import re
from typing import Optional

import httpx

from ..config import get_settings

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_VOICE_ID = re.compile(r"^[A-Za-z0-9]{16,40}$")


class VoiceUnavailable(RuntimeError):
    pass


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=15.0))


def _key() -> str:
    settings = get_settings()
    return settings.elevenlabs_api_key.get_secret_value() if settings.elevenlabs_api_key else ""


def configured() -> bool:
    return bool(_key())


def resolve_voice(voice: Optional[str]) -> str:
    settings = get_settings()
    name = (voice or "hina").strip()
    if name.lower() in ("hina", "hinaa", "female", "default"):
        return settings.elevenlabs_hinaa_voice_id
    if name.lower() in ("hiro", "male"):
        return settings.elevenlabs_hiro_voice_id
    if _VOICE_ID.match(name):
        return name
    raise VoiceUnavailable(f"Unknown voice {name!r}: use hina, hiro or an ElevenLabs voice id.")


def model_for(text: str) -> str:
    """Nepali lines get the Nepali model; Hindi and English stay on the expressive one."""
    from ..voice.multilingual import LanguageClass, MultilingualNormalizer

    settings = get_settings()
    if _DEVANAGARI.search(text):
        lang = MultilingualNormalizer.detect_dominant_language(text)
        if lang in (LanguageClass.NEPALI, LanguageClass.MIXED_CODE_SWITCH):
            return settings.elevenlabs_tts_model_nepali
    return settings.elevenlabs_tts_model_expressive


def _base() -> str:
    return get_settings().elevenlabs_base_url.rstrip("/")


def _raise(response: httpx.Response, what: str) -> None:
    if response.status_code == 200:
        return
    detail = response.text[:300]
    if response.status_code in (401, 403):
        raise VoiceUnavailable(f"ElevenLabs refused the key for {what} (HTTP {response.status_code}): {detail}")
    raise VoiceUnavailable(f"ElevenLabs {what} failed (HTTP {response.status_code}): {detail}")


async def speak(text: str, voice: Optional[str] = None, *, style: float = 0.35,
                speed: float = 1.0) -> tuple[bytes, Optional[dict]]:
    """MP3 bytes plus the character alignment ElevenLabs measured."""
    key = _key()
    if not key:
        raise VoiceUnavailable("ELEVENLABS_API_KEY is not set, so Hina cannot voice this video yet.")
    voice_id = resolve_voice(voice)
    body = {
        "text": text,
        "model_id": model_for(text),
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": max(0.0, min(style, 1.0)),
                           "use_speaker_boost": True, "speed": max(0.7, min(speed, 1.2))},
    }
    async with make_client() as client:
        response = await client.post(f"{_base()}/v1/text-to-speech/{voice_id}/with-timestamps",
                                     params={"output_format": "mp3_44100_128"},
                                     headers={"xi-api-key": key}, json=body)
    _raise(response, "speech")
    import base64

    data = response.json()
    audio = base64.b64decode(data.get("audio_base64") or "")
    if not audio:
        raise VoiceUnavailable("ElevenLabs returned no audio for a voiceover line.")
    return audio, data.get("normalized_alignment") or data.get("alignment")


async def sound_effect(prompt: str, seconds: Optional[float] = None) -> bytes:
    key = _key()
    if not key:
        raise VoiceUnavailable("ELEVENLABS_API_KEY is not set, so only built-in sound effects are available.")
    body: dict = {"text": prompt, "prompt_influence": 0.45}
    if seconds:
        body["duration_seconds"] = max(0.5, min(float(seconds), 22.0))
    async with make_client() as client:
        response = await client.post(f"{_base()}/v1/sound-generation", headers={"xi-api-key": key}, json=body)
    _raise(response, "sound effect")
    return response.content


async def transcribe(path: str) -> str:
    key = _key()
    if not key:
        raise VoiceUnavailable("ELEVENLABS_API_KEY is not set.")
    settings = get_settings()
    with open(path, "rb") as handle:
        files = {"file": ("check.m4a", handle.read(), "audio/mp4")}
    async with make_client() as client:
        response = await client.post(f"{_base()}/v1/speech-to-text", headers={"xi-api-key": key},
                                     data={"model_id": settings.elevenlabs_stt_model_id}, files=files)
    _raise(response, "transcription")
    return str(response.json().get("text") or "")
