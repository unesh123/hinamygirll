import importlib.util as u
import shutil
import sys

mods = ["edge_tts", "gtts", "pyttsx3", "piper", "TTS", "openai", "requests", "numpy", "scipy"]
for m in mods:
    print("MOD", m, bool(u.find_spec(m)))
for b in ["ffmpeg", "ffprobe", "espeak-ng", "espeak", "say", "piper", "festival", "flite"]:
    print("BIN", b, shutil.which(b))
print("PY", sys.version)
