"""Voice calls a video soundtrack needs: timed speech, sound effects, transcription.

Kept apart from the live-voice providers: a video line wants the whole clip and
its timings in one response, never a stream, and the transcription only checks
the finished file. Tests replace `make_client`.

ElevenLabs is first because it returns character timings with the audio. When
its key is missing, Fish Audio (Nepali and English) or Deepgram Aura (English)
speak the line, and Deepgram's word timestamps, when its key is set, give the
captions and lip-sync real timings instead of an even spread.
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
    """ElevenLabs specifically: AI sound effects need it."""
    return bool(_key())


def _secret(value) -> str:
    return value.get_secret_value() if value else ""


def _fish_key() -> str:
    return _secret(getattr(get_settings(), "fish_audio_api_key", None))


def _deepgram_key() -> str:
    return _secret(getattr(get_settings(), "deepgram_api_key", None))


def speech_providers(text: str = "") -> list[str]:
    """Vendors that can voice a line, best first for this text.

    Deepgram Aura speaks English only, so Devanagari lines skip it.
    HINAA_VOICE_PROVIDER moves a named vendor to the front.
    """
    order: list[str] = []
    if _key():
        order.append("elevenlabs")
    if _fish_key():
        order.append("fish-audio")
    if _deepgram_key() and not _DEVANAGARI.search(text):
        order.append("deepgram")
    preferred = getattr(get_settings(), "voice_provider", "elevenlabs")
    if preferred in order:
        order.remove(preferred)
        order.insert(0, preferred)
    return order


def speech_available() -> bool:
    return bool(speech_providers())


def can_check_speech() -> bool:
    return bool(_key() or _deepgram_key())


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
    """Audio bytes plus character alignment, from the first vendor that answers."""
    order = speech_providers(text)
    if not order:
        raise VoiceUnavailable(
            "No voice key is set (ELEVENLABS_API_KEY, FISH_AUDIO_API_KEY or DEEPGRAM_API_KEY), "
            "so this video has no voiceover.")
    errors: list[str] = []
    for vendor in order:
        try:
            if vendor == "elevenlabs":
                return await _speak_elevenlabs(text, voice, style=style, speed=speed)
            audio = await (_speak_fish(text, voice) if vendor == "fish-audio" else _speak_deepgram(text, voice))
            return audio, await _deepgram_alignment(audio, text)
        except (VoiceUnavailable, httpx.HTTPError) as exc:
            errors.append(f"{vendor}: {exc}")
    raise VoiceUnavailable(" | ".join(errors))


async def _speak_elevenlabs(text: str, voice: Optional[str] = None, *, style: float = 0.35,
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
        if _deepgram_key():
            with open(path, "rb") as handle:
                _, text = await _deepgram_words(handle.read(), "audio/mp4")
            return text
        raise VoiceUnavailable("No transcription key is set (ELEVENLABS_API_KEY or DEEPGRAM_API_KEY).")
    settings = get_settings()
    with open(path, "rb") as handle:
        files = {"file": ("check.m4a", handle.read(), "audio/mp4")}
    async with make_client() as client:
        response = await client.post(f"{_base()}/v1/speech-to-text", headers={"xi-api-key": key},
                                     data={"model_id": settings.elevenlabs_stt_model_id}, files=files)
    _raise(response, "transcription")
    return str(response.json().get("text") or "")


# ------------------------------------------------------------ other vendors

def _status(response: httpx.Response, vendor: str, what: str) -> None:
    if response.status_code == 200:
        return
    raise VoiceUnavailable(f"{vendor} {what} failed (HTTP {response.status_code}): {response.text[:200]}")


async def _speak_fish(text: str, voice: Optional[str]) -> bytes:
    settings = get_settings()
    name = (voice or "hina").strip().lower()
    reference = settings.fish_audio_hiro_voice_id if name in ("hiro", "male") else settings.fish_audio_hinaa_voice_id
    body: dict = {"text": text, "format": "mp3"}
    if reference:
        body["reference_id"] = reference
    headers = {"Authorization": f"Bearer {_fish_key()}"}
    model = (settings.fish_audio_model_id or "").removeprefix("fish-")
    if model:
        headers["model"] = model
    async with make_client() as client:
        response = await client.post(settings.fish_audio_base_url.rstrip("/") + "/v1/tts", headers=headers, json=body)
    _status(response, "Fish Audio", "speech")
    if not response.content:
        raise VoiceUnavailable("Fish Audio returned no audio for a voiceover line.")
    return response.content


async def _speak_deepgram(text: str, voice: Optional[str]) -> bytes:
    settings = get_settings()
    name = (voice or "hina").strip().lower()
    model = settings.deepgram_tts_model_hiro if name in ("hiro", "male") else settings.deepgram_tts_model_hinaa
    if name.startswith("aura-"):
        model = name
    async with make_client() as client:
        response = await client.post(settings.deepgram_base_url.rstrip("/") + "/v1/speak",
                                     params={"model": model, "encoding": "mp3"},
                                     headers={"Authorization": f"Token {_deepgram_key()}"}, json={"text": text})
    _status(response, "Deepgram", "speech")
    if not response.content:
        raise VoiceUnavailable("Deepgram returned no audio for a voiceover line.")
    return response.content


async def _deepgram_words(audio: bytes, mime: str = "audio/mpeg") -> tuple[list[dict], str]:
    settings = get_settings()
    async with make_client() as client:
        response = await client.post(settings.deepgram_base_url.rstrip("/") + "/v1/listen",
                                     params={"model": "nova-3", "punctuate": "true", "detect_language": "true"},
                                     headers={"Authorization": f"Token {_deepgram_key()}", "Content-Type": mime},
                                     content=audio)
    _status(response, "Deepgram", "transcription")
    channels = (response.json().get("results") or {}).get("channels") or [{}]
    alt = (channels[0].get("alternatives") or [{}])[0]
    return list(alt.get("words") or []), str(alt.get("transcript") or "")


def _norm(word: str) -> str:
    return re.sub(r"[^\w\u0900-\u097F]", "", word.lower())


def alignment_from_words(text: str, heard: list[dict]) -> Optional[dict]:
    """Deepgram word times mapped onto the script, as ElevenLabs-style character alignment.

    Script words are matched to heard words in order; a script word that was not
    heard is placed between its matched neighbours. Returns None when under half
    the words matched, so the caller falls back to an even spread.
    """
    import difflib

    script = text.split()
    if not script or not heard:
        return None
    said = [_norm(str(w.get("word") or w.get("punctuated_word") or "")) for w in heard]
    matcher = difflib.SequenceMatcher(a=[_norm(w) for w in script], b=said, autojunk=False)
    times: list[Optional[tuple[float, float]]] = [None] * len(script)
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            w = heard[block.b + k]
            times[block.a + k] = (float(w.get("start", 0.0)), float(w.get("end", 0.0)))
    if sum(1 for x in times if x) < max(1, len(script) / 2):
        return None
    end_all = float(heard[-1].get("end", 0.0))
    for i, slot in enumerate(times):
        if slot is None:
            prev = next((times[j][1] for j in range(i - 1, -1, -1) if times[j]), 0.0)
            nxt_i = next((j for j in range(i + 1, len(times)) if times[j]), None)
            nxt = times[nxt_i][0] if nxt_i is not None else max(end_all, prev + 0.3)
            run = (nxt_i if nxt_i is not None else len(times)) - i
            step = max(nxt - prev, 0.05) / run
            times[i] = (round(prev + step * 0.05, 3), round(prev + step * 0.95, 3))
    chars: list[str] = []
    starts: list[float] = []
    ends: list[float] = []
    for i, word in enumerate(script):
        s, e = times[i]
        e = max(e, s + 0.04)
        per = (e - s) / max(len(word), 1)
        for j, ch in enumerate(word):
            chars.append(ch)
            starts.append(round(s + per * j, 3))
            ends.append(round(s + per * (j + 1), 3))
        if i < len(script) - 1:
            chars.append(" ")
            starts.append(round(e, 3))
            ends.append(round(e, 3))
    return {"characters": chars, "character_start_times_seconds": starts, "character_end_times_seconds": ends}


async def _deepgram_alignment(audio: bytes, text: str) -> Optional[dict]:
    """Real word timings for a line another vendor spoke; None when Deepgram is not set or fails."""
    if not _deepgram_key():
        return None
    try:
        heard, _ = await _deepgram_words(audio)
    except (VoiceUnavailable, httpx.HTTPError, ValueError, KeyError, IndexError):
        return None
    return alignment_from_words(text, heard)
