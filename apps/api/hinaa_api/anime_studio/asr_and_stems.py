"""Word-level ASR transcription (`faster-whisper`) & vocal stem separation (`demucs`).

Honest runtime behavior:
  - Uses local `faster-whisper` (GPU CUDA when available, CPU fallback) if installed.
  - Uses local `demucs` (`htdemucs`) for vocal/music stem separation if installed.
  - If a package is missing from the Python environment, returns `ok: False` with the
    exact install command and hardware note — never fabricates transcripts or stems.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
from pathlib import Path
from typing import Any


def asr_and_stems_status() -> dict[str, Any]:
    """Report which local ASR & stem-separation backends are installed right now."""
    return {
        "faster_whisper_installed": importlib.util.find_spec("faster_whisper") is not None,
        "demucs_installed": importlib.util.find_spec("demucs") is not None,
        "librosa_installed": importlib.util.find_spec("librosa") is not None,
        "soundfile_installed": importlib.util.find_spec("soundfile") is not None,
        "playwright_installed": importlib.util.find_spec("playwright") is not None,
    }


def transcribe_word_timestamps(
    media_path: str | Path,
    *,
    language: str | None = None,
    model_size: str = "small",
    default_speaker: str = "r",
) -> dict[str, Any]:
    """Extract word-level timestamps `[[word, start, end, speaker], ...]` via `faster-whisper`."""
    src = Path(media_path)
    if not src.exists():
        return {"ok": False, "error": f"Media file not found: {src}", "words": []}

    if importlib.util.find_spec("faster_whisper") is None:
        return {
            "ok": False,
            "error": (
                "faster-whisper is not installed in apps/api/.venv. "
                "Install with: apps\\api\\.venv\\Scripts\\python.exe -m pip install faster-whisper"
            ),
            "words": [],
        }

    try:
        from faster_whisper import WhisperModel  # type: ignore[import-untyped]
    except Exception as exc:
        return {"ok": False, "error": f"Failed to import faster_whisper: {exc}", "words": []}

    device = "cuda" if shutil.which("nvidia-smi") else "cpu"
    compute_type = "float16" if device == "cuda" else "int8"

    try:
        model = WhisperModel(model_size, device=device, compute_type=compute_type)
        segments, info = model.transcribe(
            str(src),
            language=language,
            word_timestamps=True,
            vad_filter=True,
        )
        words: list[list[Any]] = []
        full_text_parts: list[str] = []
        for seg in segments:
            full_text_parts.append((seg.text or "").strip())
            for w in seg.words or []:
                token = (w.word or "").strip()
                if not token:
                    continue
                words.append([token, round(float(w.start), 3), round(float(w.end), 3), default_speaker])
    except Exception as exc:
        return {
            "ok": False,
            "device": device,
            "error": f"faster-whisper transcription failed: {exc}",
            "words": [],
        }

    return {
        "ok": True,
        "engine": "faster-whisper",
        "model_size": model_size,
        "device": device,
        "language": getattr(info, "language", language),
        "duration_sec": round(float(getattr(info, "duration", 0.0)), 3),
        "text": " ".join(p for p in full_text_parts if p),
        "word_count": len(words),
        "words": words,
    }


def separate_vocal_stem(
    media_path: str | Path,
    out_dir: str | Path,
    *,
    model: str = "htdemucs",
    two_stems: str = "vocals",
    timeout: int = 300,
) -> dict[str, Any]:
    """Separate vocal and accompaniment stems using Meta Demucs (`htdemucs`)."""
    src = Path(media_path)
    if not src.exists():
        return {"ok": False, "error": f"Media file not found: {src}"}

    if importlib.util.find_spec("demucs") is None:
        return {
            "ok": False,
            "error": (
                "demucs is not installed in apps/api/.venv. "
                "Install with: apps\\api\\.venv\\Scripts\\python.exe -m pip install demucs"
            ),
        }

    dst = Path(out_dir)
    dst.mkdir(parents=True, exist_ok=True)
    import sys

    cmd = [
        sys.executable,
        "-m",
        "demucs.separate",
        "-n",
        model,
        "--two-stems",
        two_stems,
        "-o",
        str(dst),
        str(src),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if proc.returncode != 0:
        return {
            "ok": False,
            "error": (proc.stderr or proc.stdout or "demucs separation failed").strip()[:1200],
        }

    stem_dir = dst / model / src.stem
    vocals = stem_dir / "vocals.wav"
    no_vocals = stem_dir / "no_vocals.wav"
    return {
        "ok": vocals.exists(),
        "engine": "demucs",
        "model": model,
        "vocals_path": str(vocals) if vocals.exists() else None,
        "accompaniment_path": str(no_vocals) if no_vocals.exists() else None,
        "stem_dir": str(stem_dir),
    }
