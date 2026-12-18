"""Settings domain methods; public exports remain at hinaa_api.config."""
from __future__ import annotations
from typing import Literal
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.config")

class SettingsProperties:
    @property
    def azure_configured(self) -> bool:
        return bool(
            self.azure_speech_key
            and self.azure_speech_key.get_secret_value()
            and self.azure_speech_region
        )
    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.get_secret_value())
    @property
    def gemini_allowed_models(self) -> list[str]:
        configured = [
            model.strip() for model in self.gemini_allowed_models_raw.split(",") if model.strip()
        ]
        models = list(configured)
        if self.gemini_model:
            if self.gemini_model in models:
                models.remove(self.gemini_model)
            models.insert(0, self.gemini_model)
        return models or [self.gemini_model]
    def resolve_gemini_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.gemini_model
        if model not in self.gemini_allowed_models:
            return self.gemini_model
        return model
    @property
    def claude_configured(self) -> bool:
        return bool(self.claude_api_key and self.claude_api_key.get_secret_value() and self.active_claude_base_url)
    @property
    def active_claude_key(self) -> _legacy.SecretStr | None:
        if self.claude_api_key and self.claude_api_key.get_secret_value():
            return self.claude_api_key
        return None
    @property
    def active_claude_base_url(self) -> str | None:
        value = self.claude_base_url.strip().rstrip("/")
        return value or None
    @property
    def is_mwapi_claude_gateway(self) -> bool:
        return _legacy.urlparse(self.active_claude_base_url or "").hostname == "api.mwapi.dev"
    @property
    def active_claude_protocol(self) -> Literal["anthropic", "openai-compatible"]:
        if self.claude_protocol != "auto":
            return self.claude_protocol
        # The provider's successful HINAA verification uses its Claude-compatible
        # Messages route with Bearer authorization; keep OpenAI mode opt-in.
        return "anthropic"
    def _normalize_claude_model(self, model: str) -> str:
        if self.is_mwapi_claude_gateway:
            return _legacy.MWAPI_CLAUDE_MODEL_ALIASES.get(model, model)
        return model
    @property
    def active_claude_model(self) -> str:
        return self._normalize_claude_model(self.claude_model or self.claude_model_default)
    def claude_tier_model(self, tier: Literal["fast", "default", "deep"]) -> str:
        if tier == "fast":
            return self._normalize_claude_model(self.claude_model_fast)
        if tier == "deep":
            return self._normalize_claude_model(self.claude_model_deep)
        return self.active_claude_model
    @property
    def claude_allowed_models(self) -> list[str]:
        configured = [model.strip() for model in self.claude_allowed_models_raw.split(",") if model.strip()]
        if self.is_mwapi_claude_gateway and (
            not configured
            or self.claude_allowed_models_raw == _legacy.OFFICIAL_CLAUDE_DEFAULT_MODELS
            or all(model in _legacy.MWAPI_CLAUDE_MODEL_ALIASES for model in configured)
        ):
            # A legacy browser/backend list containing only official IDs is not
            # an intentional gateway restriction; replace it with the documented
            # gateway catalog so the model selector immediately recovers.
            configured = _legacy.MWAPI_CLAUDE_DEFAULT_MODELS.split(",")
        models = [self._normalize_claude_model(model) for model in configured]
        active_model = self.active_claude_model
        if active_model and active_model not in models:
            models.insert(0, active_model)
        return list(dict.fromkeys(models))
    def resolve_claude_model(self, requested: str | None = None) -> str:
        model = self._normalize_claude_model((requested or "").strip() or self.active_claude_model)
        if model not in self.claude_allowed_models:
            allowed = ", ".join(self.claude_allowed_models)
            raise ValueError(f"Claude model is not in HINAA_CLAUDE_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def qwen_configured(self) -> bool:
        return bool(self.qwen_api_key and self.qwen_api_key.get_secret_value() and self.active_qwen_base_url)
    @property
    def active_qwen_key(self) -> _legacy.SecretStr | None:
        if self.qwen_api_key and self.qwen_api_key.get_secret_value():
            return self.qwen_api_key
        return None
    @property
    def active_qwen_base_url(self) -> str | None:
        value = self.qwen_base_url.strip().rstrip("/")
        return value or None
    @property
    def qwen_allowed_models(self) -> list[str]:
        configured = [model.strip() for model in self.qwen_allowed_models_raw.split(",") if model.strip()]
        models = configured or [self.qwen_model]
        if self.qwen_model and self.qwen_model not in models:
            models.insert(0, self.qwen_model)
        return list(dict.fromkeys(models))
    def resolve_qwen_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.qwen_model
        if model not in self.qwen_allowed_models:
            allowed = ", ".join(self.qwen_allowed_models)
            raise ValueError(f"Qwen model is not in HINAA_QWEN_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def groq_configured(self) -> bool:
        return bool(self.groq_api_key and self.groq_api_key.get_secret_value())
    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.get_secret_value())
    @property
    def custom_configured(self) -> bool:
        return bool(
            (self.openai_codex_api_key and self.openai_codex_api_key.get_secret_value() and self.openai_codex_base_url)
            or (self.codecraft_api_key and self.codecraft_api_key.get_secret_value() and self.active_codecraft_base_url)
        )
    @property
    def agent_router_configured(self) -> bool:
        return bool(
            self.agent_router_api_key
            and self.agent_router_api_key.get_secret_value()
            and self.active_agent_router_base_url
        )
    @property
    def codecraft_configured(self) -> bool:
        return bool(
            self.codecraft_api_key
            and self.codecraft_api_key.get_secret_value()
            and self.active_codecraft_base_url
        )
    @property
    def youcom_configured(self) -> bool:
        return bool(self.youcom_api_key and self.youcom_api_key.get_secret_value())
    @property
    def exa_configured(self) -> bool:
        return bool(self.exa_api_key and self.exa_api_key.get_secret_value().strip())
    @property
    def active_exa_base_url(self) -> str:
        url = (self.exa_base_url or "https://api.exa.ai").rstrip("/")
        if "dashboard.exa.ai" in url:
            return "https://api.exa.ai"
        return url
    @property
    def magnific_configured(self) -> bool:
        if self.magnific_disabled:
            return False
        primary = self.magnific_api_key and self.magnific_api_key.get_secret_value().strip()
        fallback = self.freepik_api_key and self.freepik_api_key.get_secret_value().strip()
        return bool(primary or fallback)
    @property
    def cx_gateway_configured(self) -> bool:
        return bool(
            self.cx_gateway_api_key
            and self.cx_gateway_api_key.get_secret_value()
            and self.cx_gateway_base_url
        )
    @property
    def active_cx_key(self) -> _legacy.SecretStr | None:
        if self.cx_gateway_api_key and self.cx_gateway_api_key.get_secret_value():
            return self.cx_gateway_api_key
        return None
    @property
    def cx_allowed_models(self) -> list[str]:
        models = [m.strip() for m in self.cx_gateway_allowed_models_raw.split(",") if m.strip()]
        return models or [self.cx_gateway_model]
    @property
    def active_cx_base_url(self) -> str | None:
        value = (self.cx_gateway_base_url or "").strip().rstrip("/")
        if not value:
            return None
        return value if value.endswith("/v1") else f"{value}/v1"
    def resolve_cx_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.cx_gateway_model
        if model in self.cx_allowed_models:
            return model
        if model.startswith("cx/") and model[3:] in self.cx_allowed_models:
            return model
        if f"cx/{model}" in self.cx_allowed_models:
            return model
        # Default gracefully to cx_gateway_model if requested is not listed
        return self.cx_gateway_model
    @property
    def active_freepik_key(self) -> _legacy.SecretStr | None:
        return self.freepik_api_key or self.magnific_api_key
    @property
    def freepik_configured(self) -> bool:
        key = self.active_freepik_key
        return bool(key and key.get_secret_value().strip())
    @property
    def magnific_daily_credit_budget(self) -> int:
        return self.magnific_daily_soft_target_override or 1600
    @property
    def fish_audio_configured(self) -> bool:
        return bool(self.fish_audio_api_key and self.fish_audio_api_key.get_secret_value())
    @property
    def fish_audio_voice_ids(self) -> tuple[str, str]:
        return self.fish_audio_hinaa_voice_id, self.fish_audio_hiro_voice_id
    @property
    def elevenlabs_configured(self) -> bool:
        return bool(
            self.elevenlabs_api_key
            and self.elevenlabs_api_key.get_secret_value()
            and self.elevenlabs_voice_id
        )
    @property
    def deepgram_configured(self) -> bool:
        return bool(self.deepgram_api_key and self.deepgram_api_key.get_secret_value())
    @property
    def active_openai_key(self) -> _legacy.SecretStr | None:
        if self.openai_api_key and self.openai_api_key.get_secret_value():
            return self.openai_api_key
        return None
    @property
    def active_openai_model(self) -> str:
        return self.openai_model
    @property
    def active_custom_key(self) -> _legacy.SecretStr | None:
        if self.openai_codex_api_key and self.openai_codex_api_key.get_secret_value():
            return self.openai_codex_api_key
        if self.codecraft_api_key and self.codecraft_api_key.get_secret_value():
            return self.codecraft_api_key
        return None
    @property
    def active_custom_model(self) -> str:
        if self.openai_codex_api_key and self.openai_codex_api_key.get_secret_value():
            return self.openai_codex_model
        if self.codecraft_api_key and self.codecraft_api_key.get_secret_value():
            return self.codecraft_model
        return self.openai_codex_model
    @property
    def custom_allowed_models(self) -> list[str]:
        configured = [
            model.strip()
            for model in self.openai_codex_allowed_models_raw.split(",")
            if model.strip()
        ]
        if self.codecraft_configured:
            configured.extend(self.codecraft_allowed_models)
        models = list(dict.fromkeys(configured)) or [self.active_custom_model]
        if self.active_custom_model and self.active_custom_model not in models:
            models.insert(0, self.active_custom_model)
        return models
    def resolve_custom_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_custom_model
        if "*" not in self.custom_allowed_models and model not in self.custom_allowed_models:
            allowed = ", ".join(self.custom_allowed_models)
            raise ValueError(
                f"Custom gateway model is not in OPENAI_CODEX_ALLOWED_MODELS: {allowed}"
            )
        return model
    @property
    def active_custom_base_url(self) -> str | None:
        value = (self.openai_codex_base_url or "").strip().rstrip("/")
        if not value and self.codecraft_configured:
            return self.active_codecraft_base_url
        if not value:
            return None
        return value if value.endswith("/v1") else f"{value}/v1"
    @property
    def openai_allowed_models(self) -> list[str]:
        configured = [
            model.strip() for model in self.openai_allowed_models_raw.split(",") if model.strip()
        ]
        models = configured or ["gpt-5-mini"]
        if self.openai_model and self.openai_model not in models:
            models.append(self.openai_model)
        return models
    def resolve_openai_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_openai_model
        if model not in self.openai_allowed_models:
            allowed = ", ".join(self.openai_allowed_models)
            raise ValueError(f"OpenAI model is not in HINAA_OPENAI_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def active_agent_router_key(self) -> _legacy.SecretStr | None:
        if self.agent_router_api_key and self.agent_router_api_key.get_secret_value():
            return self.agent_router_api_key
        return None
    @property
    def active_agent_router_model(self) -> str:
        return self.agent_router_model
    @property
    def active_agent_router_base_url(self) -> str | None:
        value = (self.agent_router_base_url or "").strip().rstrip("/")
        if not value:
            return None
        if value.endswith("/dashboard"):
            value = value[:-10].rstrip("/")
        return value if value.endswith("/v1") else f"{value}/v1"
    @property
    def agent_router_allowed_models(self) -> list[str]:
        configured = [
            model.strip()
            for model in self.agent_router_allowed_models_raw.split(",")
            if model.strip()
        ]
        models = configured or [self.agent_router_model]
        if self.agent_router_model and self.agent_router_model not in models:
            models.insert(0, self.agent_router_model)
        return models
    def resolve_agent_router_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_agent_router_model
        if "*" not in self.agent_router_allowed_models and model not in self.agent_router_allowed_models:
            allowed = ", ".join(self.agent_router_allowed_models)
            raise ValueError(
                f"Agent router model is not in AGENT_ROUTER_ALLOWED_MODELS: {allowed}"
            )
        return model
    @property
    def active_codecraft_key(self) -> _legacy.SecretStr | None:
        if self.codecraft_api_key and self.codecraft_api_key.get_secret_value():
            return self.codecraft_api_key
        return None
    @property
    def active_codecraft_model(self) -> str:
        return self.codecraft_model
    @property
    def active_codecraft_base_url(self) -> str | None:
        value = (self.codecraft_base_url or "").strip().rstrip("/")
        if not value:
            return None
        if value.endswith("/dashboard"):
            value = value[:-10].rstrip("/")
        return value if value.endswith("/v1") else f"{value}/v1"
    @property
    def codecraft_allowed_models(self) -> list[str]:
        configured = [
            model.strip()
            for model in self.codecraft_allowed_models_raw.split(",")
            if model.strip()
        ]
        models = configured or [self.codecraft_model]
        if self.codecraft_model and self.codecraft_model not in models:
            models.insert(0, self.codecraft_model)
        return list(dict.fromkeys(models))
    def resolve_codecraft_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_codecraft_model
        if "*" not in self.codecraft_allowed_models and model not in self.codecraft_allowed_models:
            allowed = ", ".join(self.codecraft_allowed_models)
            raise ValueError(
                f"CodeCraft model is not in CODE_CRAFT_ALLOWED_MODELS: {allowed}"
            )
        return model
    @property
    def ollama_configured(self) -> bool:
        return bool(self.ollama_base_url and self.ollama_base_url.strip())
    @property
    def active_ollama_base_url(self) -> str:
        value = (self.ollama_base_url or "http://localhost:11434").strip().rstrip("/")
        if not value.endswith("/v1"):
            value = f"{value}/v1"
        return value
    @property
    def active_ollama_model(self) -> str:
        return self.ollama_model or "dolphin-mistral:7b"
    @property
    def ollama_allowed_models(self) -> list[str]:
        configured = [
            m.strip()
            for m in self.ollama_allowed_models_raw.split(",")
            if m.strip()
        ]
        return configured or ["*"]
    def resolve_ollama_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_ollama_model
        if "*" not in self.ollama_allowed_models and model not in self.ollama_allowed_models:
            allowed = ", ".join(self.ollama_allowed_models)
            raise ValueError(f"Ollama model is not in OLLAMA_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def active_omniroute_base_url(self) -> str:
        value = (self.omniroute_base_url or "").strip().rstrip("/")
        if not value:
            return ""
        if "://" not in value:
            value = f"http://{value}"
        if not value.endswith("/v1"):
            value = f"{value}/v1"
        return value
    @property
    def omniroute_is_local(self) -> bool:
        """Only a loopback gateway counts as this deployment's fallback.

        The brief for OmniRoute is a local gateway that keeps her talking when
        the paid brains are down. A remote URL would route the owner's prompts
        through somebody else's server, so it is refused here rather than warned
        about.
        """
        host = (_legacy.urlparse(self.active_omniroute_base_url).hostname or "").lower()
        return host in {"127.0.0.1", "localhost", "::1", "0.0.0.0"}
    @property
    def omniroute_configured(self) -> bool:
        """Declared, not proven. Whether the gateway answers is measured live."""
        return bool(self.omniroute_enabled and self.omniroute_is_local)
    @property
    def pgsgrove_configured(self) -> bool:
        return bool(
            self.pgsgrove_api_key
            and self.pgsgrove_api_key.get_secret_value()
            and self.active_pgsgrove_base_url
        )
    @property
    def active_pgsgrove_key(self) -> _legacy.SecretStr | None:
        if self.pgsgrove_api_key and self.pgsgrove_api_key.get_secret_value():
            return self.pgsgrove_api_key
        return None
    @property
    def active_pgsgrove_base_url(self) -> str | None:
        value = (self.pgsgrove_base_url or "").strip().rstrip("/")
        return value or None
    @property
    def active_pgsgrove_model(self) -> str:
        return self.pgsgrove_model or "glm-5.3-flash"
    @property
    def pgsgrove_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.pgsgrove_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_pgsgrove_model]
        if self.active_pgsgrove_model and self.active_pgsgrove_model not in models:
            models.insert(0, self.active_pgsgrove_model)
        return list(dict.fromkeys(models))
    def resolve_pgsgrove_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_pgsgrove_model
        if "*" not in self.pgsgrove_allowed_models and model not in self.pgsgrove_allowed_models:
            allowed = ", ".join(self.pgsgrove_allowed_models)
            raise ValueError(f"PGSGrove model is not in PGSGROVE_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def seekai_configured(self) -> bool:
        return bool(
            self.seekai_api_key
            and self.seekai_api_key.get_secret_value()
            and self.active_seekai_base_url
        )
    @property
    def active_seekai_key(self) -> _legacy.SecretStr | None:
        if self.seekai_api_key and self.seekai_api_key.get_secret_value():
            return self.seekai_api_key
        return None
    @property
    def active_seekai_base_url(self) -> str | None:
        value = (self.seekai_base_url or "").strip().rstrip("/")
        return value or None
    @property
    def active_seekai_model(self) -> str:
        return self.seekai_model or "glm-5.3-flash"
    @property
    def seekai_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.seekai_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_seekai_model]
        if self.active_seekai_model and self.active_seekai_model not in models:
            models.insert(0, self.active_seekai_model)
        return list(dict.fromkeys(models))
    def resolve_seekai_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_seekai_model
        if "*" not in self.seekai_allowed_models and model not in self.seekai_allowed_models:
            allowed = ", ".join(self.seekai_allowed_models)
            raise ValueError(f"SeekAI model is not in SEEKAI_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def tokentable_configured(self) -> bool:
        return bool(
            self.tokentable_api_key
            and self.tokentable_api_key.get_secret_value()
            and self.active_tokentable_base_url
        )
    @property
    def active_tokentable_key(self) -> _legacy.SecretStr | None:
        if self.tokentable_api_key and self.tokentable_api_key.get_secret_value():
            return self.tokentable_api_key
        return None
    @property
    def active_tokentable_base_url(self) -> str | None:
        value = (self.tokentable_base_url or "").strip().rstrip("/")
        return value or None
    @property
    def active_tokentable_model(self) -> str:
        return self.tokentable_model or "auto"
    @property
    def tokentable_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.tokentable_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_tokentable_model]
        if self.active_tokentable_model and self.active_tokentable_model not in models:
            models.insert(0, self.active_tokentable_model)
        return list(dict.fromkeys(models))
    def resolve_tokentable_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_tokentable_model
        if "*" not in self.tokentable_allowed_models and model not in self.tokentable_allowed_models:
            allowed = ", ".join(self.tokentable_allowed_models)
            raise ValueError(f"TokenTable model is not in TOKENTABLE_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def xkiro_configured(self) -> bool:
        return bool(
            (
                (self.xkiro_api_key and self.xkiro_api_key.get_secret_value())
                or (self.xkiro_api_key1 and self.xkiro_api_key1.get_secret_value())
            )
            and self.active_xkiro_base_url
        )
    @property
    def active_xkiro_key(self) -> _legacy.SecretStr | None:
        if self.xkiro_api_key and self.xkiro_api_key.get_secret_value():
            return self.xkiro_api_key
        if self.xkiro_api_key1 and self.xkiro_api_key1.get_secret_value():
            return self.xkiro_api_key1
        return None
    @property
    def active_xkiro_keys(self) -> list[str]:
        keys: list[str] = []
        if self.xkiro_api_key and self.xkiro_api_key.get_secret_value():
            keys.append(self.xkiro_api_key.get_secret_value())
        if self.xkiro_api_key1 and self.xkiro_api_key1.get_secret_value():
            keys.append(self.xkiro_api_key1.get_secret_value())
        return keys
    @property
    def active_xkiro_base_url(self) -> str | None:
        value = (self.xkiro_base_url or "").strip().rstrip("/")
        return value or None
    @property
    def active_xkiro_model(self) -> str:
        return self.xkiro_model or "qwen/qwen3.8-max:free"
    @property
    def xkiro_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.xkiro_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_xkiro_model]
        if self.active_xkiro_model and self.active_xkiro_model not in models:
            models.insert(0, self.active_xkiro_model)
        return list(dict.fromkeys(models))
    def resolve_xkiro_model(self, requested: str | None = None) -> str:
        req = (requested or "").strip()
        if not req:
            return self.active_xkiro_model
        if "*" not in self.xkiro_allowed_models and req not in self.xkiro_allowed_models:
            allowed = ", ".join(self.xkiro_allowed_models)
            raise ValueError(f"XKiro model '{req}' is not in XKIRO_ALLOWED_MODELS: {allowed}")
        return req
    @property
    def fal_configured(self) -> bool:
        """True only when a fal.ai key is present — the video provider's gate."""
        return bool(self.fal_api_key and self.fal_api_key.get_secret_value())
    @property
    def hf_configured(self) -> bool:
        """True only when a free HF token is present — the $0 video gate."""
        return bool(self.hf_api_key and self.hf_api_key.get_secret_value())
    def resolve_primary_brain(self) -> tuple[str | None, str]:
        """Which brain Hina should actually run on, and why.

        Returns (provider_mode, reason). ``None`` means "no explicit primary
        requested — keep provider_mode as configured today". A requested
        frontier brain is used only when its key is configured; otherwise the
        answer is the pinned Qwen gateway with the reason spelled out, so the
        choice is visible instead of a silent downgrade.
        """
        requested = (self.primary_brain or "").strip().lower()
        if not requested:
            return None, ""
        keyed = {
            "claude": self.claude_configured,
            "gemini": self.gemini_configured,
            "openai": self.openai_configured,
            "qwen": self.qwen_configured,
            "coarena": self.coarena_configured,
            "cavoti": self.cavoti_configured,
            "explabs": self.explabs_configured,
            "xkiro": bool(
                self.active_xkiro_key
                and self.active_xkiro_key.get_secret_value()
            ),
        }
        if requested not in keyed:
            return "xkiro", (
                f"HINAA_PRIMARY_BRAIN={requested!r} is not a known brain; "
                "staying on the pinned Qwen gateway."
            )
        if keyed[requested]:
            return requested, f"Primary brain {requested} selected; key configured."
        return "xkiro", (
            f"Primary brain {requested} was requested but its API key is not "
            "configured; staying on the pinned Qwen gateway."
        )
    @property
    def cavoti_configured(self) -> bool:
        return bool(
            self.cavoti_api_key
            and self.cavoti_api_key.get_secret_value()
            and self.active_cavoti_base_url
        )
    @property
    def active_cavoti_key(self) -> _legacy.SecretStr | None:
        if self.cavoti_api_key and self.cavoti_api_key.get_secret_value():
            return self.cavoti_api_key
        return None
    @property
    def active_cavoti_base_url(self) -> str | None:
        value = (self.cavoti_base_url or "").strip().rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or None
    @property
    def active_cavoti_model(self) -> str:
        return self.cavoti_model or "claude-fable-5"
    @property
    def cavoti_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.cavoti_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_cavoti_model]
        if self.active_cavoti_model and self.active_cavoti_model not in models:
            models.insert(0, self.active_cavoti_model)
        return list(dict.fromkeys(models))
    def resolve_cavoti_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_cavoti_model
        if "*" not in self.cavoti_allowed_models and model not in self.cavoti_allowed_models:
            allowed = ", ".join(self.cavoti_allowed_models)
            raise ValueError(f"Cavoti model is not in CAVOTI_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def apmix_configured(self) -> bool:
        return bool(
            self.apmix_api_key
            and self.apmix_api_key.get_secret_value()
            and self.active_apmix_base_url
        )
    @property
    def active_apmix_key(self) -> _legacy.SecretStr | None:
        if self.apmix_api_key and self.apmix_api_key.get_secret_value():
            return self.apmix_api_key
        return None
    @property
    def active_apmix_base_url(self) -> str | None:
        value = (self.apmix_base_url or "").strip().rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or None
    @property
    def active_apmix_model(self) -> str:
        return self.apmix_model or "claude-sonnet-4-6-free"
    @property
    def apmix_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.apmix_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_apmix_model]
        if self.active_apmix_model and self.active_apmix_model not in models:
            models.insert(0, self.active_apmix_model)
        return list(dict.fromkeys(models))
    def resolve_apmix_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_apmix_model
        if "*" not in self.apmix_allowed_models and model not in self.apmix_allowed_models:
            allowed = ", ".join(self.apmix_allowed_models)
            raise ValueError(f"APMIX model is not in APMIX_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def oxion_configured(self) -> bool:
        return bool(
            self.oxion_api_key
            and self.oxion_api_key.get_secret_value()
            and self.active_oxion_base_url
        )
    @property
    def active_oxion_key(self) -> _legacy.SecretStr | None:
        if self.oxion_api_key and self.oxion_api_key.get_secret_value():
            return self.oxion_api_key
        return None
    @property
    def active_oxion_base_url(self) -> str | None:
        value = (self.oxion_base_url or "").strip().rstrip("/")
        if value.endswith("/dashboard"):
            value = value[:-len("/dashboard")].rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or None
    @property
    def active_oxion_model(self) -> str:
        return self.oxion_model or "claude-fable-5.1"
    @property
    def oxion_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.oxion_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_oxion_model]
        if self.active_oxion_model and self.active_oxion_model not in models:
            models.insert(0, self.active_oxion_model)
        return list(dict.fromkeys(models))
    def resolve_oxion_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_oxion_model
        if "*" not in self.oxion_allowed_models and model not in self.oxion_allowed_models:
            allowed = ", ".join(self.oxion_allowed_models)
            raise ValueError(f"Oxion model is not in OXION_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def respan_configured(self) -> bool:
        return bool(
            self.respan_api_key
            and self.respan_api_key.get_secret_value()
            and self.active_respan_base_url
        )
    @property
    def active_respan_key(self) -> _legacy.SecretStr | None:
        if self.respan_api_key and self.respan_api_key.get_secret_value():
            return self.respan_api_key
        return None
    @property
    def active_respan_base_url(self) -> str | None:
        value = (self.respan_base_url or "").strip().rstrip("/")
        if value.endswith("/dashboard"):
            value = value[:-len("/dashboard")].rstrip("/")
        if value and not value.endswith("/api") and not value.endswith("/v1"):
            value = f"{value}/api"
        return value or None
    @property
    def active_respan_model(self) -> str:
        return self.respan_model or "gpt-4o-mini"
    @property
    def respan_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.respan_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_respan_model]
        if self.active_respan_model and self.active_respan_model not in models:
            models.insert(0, self.active_respan_model)
        return list(dict.fromkeys(models))
    def resolve_respan_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_respan_model
        if "*" not in self.respan_allowed_models and model not in self.respan_allowed_models:
            allowed = ", ".join(self.respan_allowed_models)
            raise ValueError(f"Respan model is not in RESPAN_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def coarena_configured(self) -> bool:
        return bool(
            self.coarena_api_key
            and self.coarena_api_key.get_secret_value()
            and self.active_coarena_base_url
        )
    @property
    def active_coarena_key(self) -> _legacy.SecretStr | None:
        if self.coarena_api_key and self.coarena_api_key.get_secret_value():
            return self.coarena_api_key
        return None
    @property
    def active_coarena_base_url(self) -> str | None:
        value = (self.coarena_base_url or "").strip().rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or "https://coarena.ai/api/v1"
    @property
    def active_coarena_model(self) -> str:
        return self.coarena_model or "claude-sonnet-5-5"
    @property
    def coarena_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.coarena_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_coarena_model]
        if self.active_coarena_model and self.active_coarena_model not in models:
            models.insert(0, self.active_coarena_model)
        return list(dict.fromkeys(models))
    def resolve_coarena_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_coarena_model
        if "*" not in self.coarena_allowed_models and model not in self.coarena_allowed_models:
            allowed = ", ".join(self.coarena_allowed_models)
            raise ValueError(f"Coarena model is not in COARENA_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def articul8_configured(self) -> bool:
        return bool(
            self.articul8_api_key
            and self.articul8_api_key.get_secret_value()
            and self.active_articul8_base_url
        )
    @property
    def active_articul8_key(self) -> _legacy.SecretStr | None:
        if self.articul8_api_key and self.articul8_api_key.get_secret_value():
            return self.articul8_api_key
        return None
    @property
    def active_articul8_base_url(self) -> str | None:
        value = (self.articul8_base_url or "").strip().rstrip("/")
        # The account dashboard is not an OpenAI-compatible inference API.
        if not value or _legacy.urlparse(value).hostname in {"app.articul8.ai", "api.articul8.ai", "articul8.ai", "www.articul8.ai"}:
            return "https://api.articul8.ai/bivia"
        return value
    @property
    def active_articul8_model(self) -> str:
        return self.articul8_model or "bivia-1.0"
    @property
    def articul8_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.articul8_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_articul8_model]
        if self.active_articul8_model and self.active_articul8_model not in models:
            models.insert(0, self.active_articul8_model)
        return list(dict.fromkeys(models))
    def resolve_articul8_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_articul8_model
        if "*" not in self.articul8_allowed_models and model not in self.articul8_allowed_models:
            allowed = ", ".join(self.articul8_allowed_models)
            raise ValueError(f"Articul8 model is not in ARTICUL8_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def explabs_configured(self) -> bool:
        return bool(
            self.explabs_api_key
            and self.explabs_api_key.get_secret_value().strip()
            and self.active_explabs_base_url
        )
    @property
    def active_explabs_key(self) -> _legacy.SecretStr | None:
        if self.explabs_api_key and self.explabs_api_key.get_secret_value().strip():
            return self.explabs_api_key
        return None
    @property
    def active_explabs_base_url(self) -> str:
        value = (self.explabs_base_url or "").strip().rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or "https://api.experientiallabs.ai/v1"
    @property
    def active_explabs_model(self) -> str:
        return self.explabs_model or "claude-opus-5.5"
    @property
    def explabs_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.explabs_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_explabs_model]
        if self.active_explabs_model and self.active_explabs_model not in models:
            models.insert(0, self.active_explabs_model)
        return list(dict.fromkeys(models))
    def resolve_explabs_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_explabs_model
        if "*" not in self.explabs_allowed_models and model not in self.explabs_allowed_models:
            allowed = ", ".join(self.explabs_allowed_models)
            raise ValueError(f"Experiential model is not in EXPLABS_ALLOWED_MODELS: {allowed}")
        return model
    @property
    def browserbase_configured(self) -> bool:
        return bool(self.browserbase_api_key and self.browserbase_api_key.get_secret_value().strip())
    @property
    def bright_data_configured(self) -> bool:
        ws = self.bright_data_browser_ws and self.bright_data_browser_ws.get_secret_value().strip()
        api = self.bright_data_api_key and self.bright_data_api_key.get_secret_value().strip()
        return bool(ws or api)
    @property
    def capsolver_configured(self) -> bool:
        return bool(self.capsolver_api_key and self.capsolver_api_key.get_secret_value().strip())
    @property
    def ez_captcha_configured(self) -> bool:
        return bool(self.ez_captcha_api_key and self.ez_captcha_api_key.get_secret_value().strip())
    @property
    def stabilityai_configured(self) -> bool:
        return bool(self.stabilityai_api_key and self.stabilityai_api_key.get_secret_value().strip())
    @property
    def browser_use_configured(self) -> bool:
        return bool(self.browser_use_api_key and self.browser_use_api_key.get_secret_value().strip())
    @property
    def customgpt_configured(self) -> bool:
        return bool(self.customgpt_api_key and self.customgpt_api_key.get_secret_value().strip())
    @property
    def beautiful_ai_configured(self) -> bool:
        return bool(self.beautiful_ai_api_key and self.beautiful_ai_api_key.get_secret_value().strip())
    @property
    def active_omniroute_key(self) -> str:
        if self.omniroute_api_key and self.omniroute_api_key.get_secret_value().strip():
            return self.omniroute_api_key.get_secret_value().strip()
        return ""
    @property
    def active_openai_key_label(self) -> Literal["primary", "codex", "none"]:
        if self.active_openai_key is None:
            return "none"
        return "primary"
    @property
    def local_stt_configured(self) -> bool:
        return bool(self.local_stt_command and self.local_stt_command.strip())
    @property
    def local_tts_configured(self) -> bool:
        return bool(self.local_tts_command and self.local_tts_command.strip())
    @property
    def has_voice_provider(self) -> bool:
        return (
            self.deepgram_configured
            or self.elevenlabs_configured
            or (
                bool(self.azure_speech_key and self.azure_speech_key.get_secret_value())
                and bool(self.azure_speech_region)
            )
        )
    def missing_real_configuration(self) -> list[str]:
        missing: list[str] = []
        if not self.has_voice_provider:
            missing.append("ELEVENLABS_API_KEY (or AZURE_SPEECH_KEY + AZURE_SPEECH_REGION)")
        if not self.gemini_api_key or not self.gemini_api_key.get_secret_value():
            missing.append("GEMINI_API_KEY")
        return missing
    def missing_openai_voice_configuration(self) -> list[str]:
        missing: list[str] = []
        if not self.has_voice_provider:
            missing.append("ELEVENLABS_API_KEY (or AZURE_SPEECH_KEY + AZURE_SPEECH_REGION)")
        if self.active_openai_key is None:
            missing.append("OPENAI_API_KEY")
        return missing
    def missing_custom_voice_configuration(self) -> list[str]:
        missing: list[str] = []
        if not self.has_voice_provider:
            missing.append("ELEVENLABS_API_KEY (or AZURE_SPEECH_KEY + AZURE_SPEECH_REGION)")
        if not self.openai_codex_api_key or not self.openai_codex_api_key.get_secret_value():
            missing.append("OPENAI_CODEX_API_KEY")
        if not self.active_custom_base_url:
            missing.append("OPENAI_CODEX_BASE_URL")
        return missing
    def missing_agent_router_voice_configuration(self) -> list[str]:
        missing: list[str] = []
        if not self.has_voice_provider:
            missing.append("ELEVENLABS_API_KEY (or AZURE_SPEECH_KEY + AZURE_SPEECH_REGION)")
        if not self.agent_router_api_key or not self.agent_router_api_key.get_secret_value():
            missing.append("AGENT_ROUTER_API_KEY")
        return missing
