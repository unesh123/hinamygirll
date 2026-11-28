"""Windows Credential Manager / Keyring Integration for HINAA OS (Phase 1/Phase 15).

Provides encrypted, OS-backed secret storage using Windows Credential Manager via the `keyring` library,
automatic zero-leak log redaction, and multi-tier fallback to environment variables.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Optional

try:
    import keyring
    import keyring.errors
    _KEYRING_AVAILABLE = True
except ImportError:
    keyring = None  # type: ignore[assignment]
    _KEYRING_AVAILABLE = False

from .secrets import SecretScrubber, get_keystore_manager

logger = logging.getLogger("hinaa.security.credential_store")

SERVICE_NAME = "hinaa_os"

# Standard known credential keys
STANDARD_CREDENTIAL_KEYS = [
    "HINA_CLAUDE_KEY",
    "HINA_OPENAI_KEY",
    "HINA_GITHUB_KEY",
    "HINA_GEMINI_KEY",
    "HINA_ELEVENLABS_KEY",
    "HINA_CAVOTI_KEY",
    "HINA_OXION_KEY",
    "HINA_ANTHROPIC_KEY",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "GITHUB_TOKEN",
    "ELEVENLABS_API_KEY",
]


def mask_secret(secret_value: str | None) -> str:
    """Mask a secret value for safe logging, UI display, or status reporting."""
    if not secret_value:
        return "[UNSET]"
    clean = str(secret_value).strip()
    if len(clean) <= 8:
        return "[REDACTED]"
    if clean.startswith("sk-"):
        return f"{clean[:5]}...{clean[-4:]}"
    if clean.startswith("ghp_") or clean.startswith("gho_") or clean.startswith("ghu_"):
        return f"{clean[:6]}...{clean[-4:]}"
    return f"{clean[:3]}...{clean[-3:]}"


class CredentialStore:
    """Secure credential custody backed by Windows Credential Manager."""

    def __init__(self, service_name: str = SERVICE_NAME) -> None:
        self.service_name = service_name
        self._in_memory_fallback: dict[str, str] = {}
        self.scrubber: SecretScrubber = get_keystore_manager().scrubber
        self._register_initial_env_secrets()

    def _register_initial_env_secrets(self) -> None:
        """Register known environment secrets with the scrubber."""
        for key in STANDARD_CREDENTIAL_KEYS:
            val = os.environ.get(key)
            if val:
                self.scrubber.register_secret(val)

    @property
    def is_keyring_active(self) -> bool:
        """Return True if keyring backend is available and operational."""
        if not _KEYRING_AVAILABLE or keyring is None:
            return False
        try:
            backend = keyring.get_keyring()
            return backend is not None and "fail" not in backend.__class__.__name__.lower()
        except Exception:
            return False

    def store_secret(self, key_name: str, secret_value: str) -> bool:
        """Store a secret securely in Windows Credential Manager."""
        if not secret_value or not key_name:
            return False

        # Register immediately in universal scrubber
        self.scrubber.register_secret(secret_value)

        # 1. Try Windows Credential Manager via keyring
        if self.is_keyring_active:
            try:
                keyring.set_password(self.service_name, key_name, secret_value)
                logger.info("Securely stored secret '%s' in OS Credential Manager.", key_name)
                return True
            except Exception as exc:
                logger.warning("Failed to store secret in keyring (%s); using in-memory fallback.", exc)

        # 2. In-memory fallback
        self._in_memory_fallback[key_name] = secret_value
        return True

    def get_secret(self, key_name: str) -> Optional[str]:
        """Retrieve a secret, checking Keyring, then environment fallbacks."""
        # 1. Check Windows Credential Manager
        if self.is_keyring_active:
            try:
                val = keyring.get_password(self.service_name, key_name)
                if val:
                    self.scrubber.register_secret(val)
                    return val
            except Exception as exc:
                logger.debug("Keyring query for '%s' failed: %s", key_name, exc)

        # 2. Check in-memory store
        if key_name in self._in_memory_fallback:
            val = self._in_memory_fallback[key_name]
            self.scrubber.register_secret(val)
            return val

        # 3. Check environment directly
        for env_key in [key_name, f"HINA_{key_name}", f"HINAA_{key_name}"]:
            val = os.environ.get(env_key)
            if val:
                self.scrubber.register_secret(val)
                return val

        return None

    def delete_secret(self, key_name: str) -> bool:
        """Delete a secret from OS Credential Manager and memory."""
        deleted = False
        if self.is_keyring_active:
            try:
                keyring.delete_password(self.service_name, key_name)
                deleted = True
            except Exception:
                pass

        if key_name in self._in_memory_fallback:
            del self._in_memory_fallback[key_name]
            deleted = True

        return deleted

    def list_credentials(self) -> list[dict[str, Any]]:
        """List known credentials and their masked status (never leaking plaintext)."""
        results: list[dict[str, Any]] = []
        for key in STANDARD_CREDENTIAL_KEYS:
            secret = self.get_secret(key)
            if secret:
                source = "keyring" if (self.is_keyring_active and keyring.get_password(self.service_name, key)) else "env"
                results.append({
                    "key_name": key,
                    "is_configured": True,
                    "masked_value": mask_secret(secret),
                    "source": source,
                })
            else:
                results.append({
                    "key_name": key,
                    "is_configured": False,
                    "masked_value": "[UNSET]",
                    "source": "none",
                })
        return results

    def redact_text(self, text: str) -> str:
        """Sanitize text by replacing all known credentials with redaction markers."""
        return self.scrubber.scrub(text)


_global_credential_store: Optional[CredentialStore] = None


def get_credential_store() -> CredentialStore:
    """Retrieve global singleton CredentialStore."""
    global _global_credential_store
    if _global_credential_store is None:
        _global_credential_store = CredentialStore()
    return _global_credential_store
