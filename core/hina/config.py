"""HINA Core settings. Everything comes from the environment (core/.env), never from code."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


CORE_DIR = Path(__file__).resolve().parent.parent
_load_dotenv(CORE_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    xkiro_api_key: str = field(default_factory=lambda: os.environ.get("XKIRO_API_KEY", ""))
    xkiro_base_url: str = field(default_factory=lambda: os.environ.get("XKIRO_BASE_URL", "https://api.xkiro.com/v1").rstrip("/"))
    model_fast: str = field(default_factory=lambda: os.environ.get("HINA_MODEL_FAST", ""))
    model_deep: str = field(default_factory=lambda: os.environ.get("HINA_MODEL_DEEP", ""))
    max_steps: int = field(default_factory=lambda: int(os.environ.get("HINA_MAX_STEPS", "12")))
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("HINA_DATA_DIR", str(CORE_DIR / "data"))))
    allow_code: bool = field(default_factory=lambda: _bool("HINA_ALLOW_CODE", True))
    code_timeout: int = field(default_factory=lambda: int(os.environ.get("HINA_CODE_TIMEOUT", "30")))
    exa_api_key: str = field(default_factory=lambda: os.environ.get("EXA_API_KEY", ""))
    github_token: str = field(default_factory=lambda: os.environ.get("GITHUB_TOKEN", ""))
    elevenlabs_api_key: str = field(default_factory=lambda: os.environ.get("ELEVENLABS_API_KEY", ""))
    elevenlabs_voice_id: str = field(default_factory=lambda: os.environ.get("ELEVENLABS_VOICE_ID", ""))
    owner_name: str = field(default_factory=lambda: os.environ.get("HINA_OWNER_NAME", "Okieee"))
    timezone: str = field(default_factory=lambda: os.environ.get("HINA_TIMEZONE", "Asia/Kathmandu"))

    @property
    def workspace(self) -> Path:
        return self.data_dir / "workspace"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "hina.db"

    def model_for(self, mode: str) -> str:
        if mode == "deep" and self.model_deep:
            return self.model_deep
        return self.model_fast or self.model_deep

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.workspace.mkdir(parents=True, exist_ok=True)


settings = Settings()
