"""Edge Neural TTS Provider for HINAA (unlimited, zero-invoice, cute feminine neural voices).

Uses Microsoft Edge Neural Voices via `edge-tts`:
- English cute/bright female: `en-US-AnaNeural`, `en-US-AvaMultilingualNeural`, `en-US-JennyNeural`
- Hindi female: `hi-IN-SwaraNeural`
- Nepali female: `ne-NP-HemkalaNeural`
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter

import edge_tts

from .base import ProviderResult, TTSProvider

logger = logging.getLogger("hinaa.edge_tts")

DEFAULT_CUTE_GIRL_VOICE = "en-US-AnaNeural"
NEPALI_FEMALE_VOICE = "ne-NP-HemkalaNeural"
HINDI_FEMALE_VOICE = "hi-IN-SwaraNeural"

_NEPALI_SCRIPT_MARKERS = ("मलाई", "तिमी", "तपाईं", "हजुर", "हुन्छ", "गर्ने", "कस्तो", "कसरी", "छु", "छ")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


def pick_edge_voice(text: str, requested_voice: str | None = None, companion_id: str = "hinaa") -> str:
    req = (requested_voice or "").strip()
    if req.startswith(("en-", "hi-", "ne-", "ja-", "ko-")):
        return req
    if companion_id == "hiro":
        if _DEVANAGARI_RE.search(text or ""):
            return "hi-IN-MadhurNeural"
        return "en-US-AndrewMultilingualNeural"
    if _DEVANAGARI_RE.search(text or ""):
        if any(tok in (text or "") for tok in _NEPALI_SCRIPT_MARKERS):
            return NEPALI_FEMALE_VOICE
        return HINDI_FEMALE_VOICE
    return DEFAULT_CUTE_GIRL_VOICE


class EdgeNeuralTTSProvider(TTSProvider):
    id: str = "edge-tts"

    def __init__(self, *, default_voice: str = DEFAULT_CUTE_GIRL_VOICE, pitch: str = "+4Hz", rate: str = "+6%") -> None:
        self._default_voice = default_voice
        self._pitch = pitch
        self._rate = rate

    async def synthesize(self, text: str, voice: str = "", *, companion_id: str = "hinaa") -> ProviderResult[bytes]:
        started = perf_counter()
        clean = (text or "").strip() or "Hi there!"
        chosen_voice = pick_edge_voice(clean, voice or self._default_voice, companion_id=companion_id)
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                comm = edge_tts.Communicate(clean, chosen_voice, pitch=self._pitch, rate=self._rate)
                audio_parts: list[bytes] = []
                async for chunk in comm.stream():
                    if chunk.get("type") == "audio" and isinstance(chunk.get("data"), (bytes, bytearray)):
                        audio_parts.append(bytes(chunk["data"]))
                audio_bytes = b"".join(audio_parts)
                if audio_bytes:
                    latency_ms = int((perf_counter() - started) * 1000)
                    return ProviderResult(audio_bytes, f"edge-tts:{chosen_voice}", latency_ms)
                last_exc = RuntimeError(f"Edge TTS returned empty audio stream for voice '{chosen_voice}'.")
            except Exception as exc:
                last_exc = exc
                logger.warning("Edge TTS attempt %d failed for voice %s: %s", attempt + 1, chosen_voice, exc)
            if attempt < 2:
                await asyncio.sleep(0.35 * (attempt + 1))

        if os.name == "nt":
            sapi_bytes = await asyncio.to_thread(_synthesize_windows_sapi_wav, clean, companion_id)
            if sapi_bytes:
                latency_ms = int((perf_counter() - started) * 1000)
                return ProviderResult(sapi_bytes, "windows-sapi:fallback", latency_ms)

        raise RuntimeError(f"Edge TTS failed for voice '{chosen_voice}': {last_exc}")


def _synthesize_windows_sapi_wav(text: str, companion_id: str = "hinaa") -> bytes:
    """Offline Windows System.Speech WAV synthesis fallback when edge_tts sockets drop."""
    if os.name != "nt":
        return b""
    with tempfile.TemporaryDirectory(prefix="hina_sapi_") as tmp:
        tmp_dir = Path(tmp)
        txt_file = tmp_dir / "speech.txt"
        wav_file = tmp_dir / "speech.wav"
        txt_file.write_text(text, encoding="utf-8")
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$gender = if ($env:HINA_TTS_GENDER -eq 'Male') { [System.Speech.Synthesis.VoiceGender]::Male } else { [System.Speech.Synthesis.VoiceGender]::Female }; "
            "try { $s.SelectVoiceByHints($gender) } catch {}; "
            "$s.SetOutputToWaveFile($env:HINA_TTS_OUT); "
            "$txt = [System.IO.File]::ReadAllText($env:HINA_TTS_TXT, [System.Text.Encoding]::UTF8); "
            "$s.Speak($txt); "
            "$s.Dispose()"
        )
        env = dict(os.environ)
        env["HINA_TTS_TXT"] = str(txt_file)
        env["HINA_TTS_OUT"] = str(wav_file)
        env["HINA_TTS_GENDER"] = "Male" if companion_id == "hiro" else "Female"
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            shell=False,
            check=False,
        )
        if proc.returncode == 0 and wav_file.is_file():
            data = wav_file.read_bytes()
            if len(data) > 512:
                return data
    return b""
