"""Defect 4: the clerk auth gate no longer skips agency, neural-lab, identity, personality.

Before the fix main.py's auth middleware exempted every path under /api/agency,
/v1/agency, /api/neural-lab, /v1/neural-lab, /api/identity, /v1/identity,
/api/personality and /v1/personality, so anonymous internet callers could
drive the agency loop and rewrite the persona every user talks to.
"""

from __future__ import annotations

from time import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.main import AUTH_EXEMPT_PREFIXES, create_app

EDGE = {"cf-ray": "test-edge"}
PARTY = "https://hinaa.example"


@pytest.fixture(scope="module")
def keys() -> tuple[str, str]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    return private_pem, public_pem


def _token(private_key: str, subject: str) -> str:
    now = int(time())
    return jwt.encode(
        {"sub": subject, "sid": "sess", "azp": PARTY, "iat": now, "nbf": now - 1, "exp": now + 120},
        private_key,
        algorithm="RS256",
        headers={"kid": "hinaa-test"},
    )


def _app(tmp_path, public_key: str, allowed: str | None):
    kwargs = dict(
        HINAA_PROVIDER_MODE="mock",
        HINAA_DATABASE_URL="sqlite+pysqlite:///:memory:",
        HINAA_AUTH_MODE="clerk",
        HINAA_PERSISTENCE_ENABLED=True,
        HINAA_LOCAL_WORKSPACE_DIR=tmp_path,
        CLERK_JWT_KEY=public_key,
        CLERK_AUTHORIZED_PARTIES=PARTY,
        HINAA_VMC_PORT=0,
        _env_file=None,
    )
    if allowed is not None:
        kwargs["HINAA_ALLOWED_USER_IDS"] = allowed
    return create_app(Settings(**kwargs))


PROTECTED_READS = [
    "/api/identity",
    "/v1/identity",
    "/api/personality/profile",
    "/v1/personality/profile",
    "/api/personality/mood",
    "/v1/personality/mood",
    "/api/agency/status",
    "/v1/agency/status",
    "/api/neural-lab/audit",
    "/v1/neural-lab/models",
    "/api/neural-lab/datasets",
    "/v1/neural-lab/benchmark",
    "/api/neural-lab/adapters",
]

PROTECTED_WRITES = [
    ("/v1/identity/mode", {"mode": "operator"}),
    ("/api/identity/traits", {"warmth": 0.0}),
    ("/v1/personality/profile", {"activeMode": "operator"}),
    ("/api/personality/stimulus", {"stimulus": "casual_chat"}),
    ("/api/agency/trigger", {}),
    ("/v1/agency/pause", {}),
    ("/api/agency/resume", {}),
    ("/v1/neural-lab/train", {}),
]


def test_exempt_prefixes_no_longer_cover_private_routes() -> None:
    for prefix in ("/api/agency", "/v1/agency", "/api/neural-lab", "/v1/neural-lab",
                   "/api/identity", "/v1/identity", "/api/personality", "/v1/personality"):
        assert not any(prefix.startswith(p) for p in AUTH_EXEMPT_PREFIXES), prefix


@pytest.mark.parametrize("path", PROTECTED_READS)
def test_reads_require_a_session(tmp_path, keys, path) -> None:
    _, public_key = keys
    with TestClient(_app(tmp_path, public_key, "*")) as client:
        assert client.get(path, headers=EDGE).status_code == 401


@pytest.mark.parametrize("path,body", PROTECTED_WRITES)
def test_anonymous_writes_are_refused_and_change_nothing(tmp_path, keys, path, body) -> None:
    from hinaa_api.identity import get_identity_manager

    _, public_key = keys
    before = get_identity_manager().identity.model_dump()
    with TestClient(_app(tmp_path, public_key, "*")) as client:
        assert client.post(path, json=body, headers=EDGE).status_code == 401
    assert get_identity_manager().identity.model_dump() == before


def test_signed_in_user_reads_but_cannot_rewrite_shared_persona(tmp_path, keys) -> None:
    from hinaa_api.identity import get_identity_manager

    private_key, public_key = keys
    before = get_identity_manager().identity.model_dump()
    bearer = {**EDGE, "Authorization": f"Bearer {_token(private_key, 'user_guest')}"}
    with TestClient(_app(tmp_path, public_key, "*")) as client:
        assert client.get("/v1/identity", headers=bearer).status_code == 200
        assert client.get("/api/personality/profile", headers=bearer).status_code == 200
        for path, body in PROTECTED_WRITES[:4]:
            denied = client.post(path, json=body, headers=bearer)
            assert denied.status_code == 403, (path, denied.text)
            assert denied.json()["code"] == "PERSONA_ADMIN_REQUIRED"
        put = client.put("/v1/personality/profile", json={"activeMode": "operator"}, headers=bearer)
        assert put.status_code == 403
    assert get_identity_manager().identity.model_dump() == before


def test_instance_owner_can_update_persona(tmp_path, keys) -> None:
    from hinaa_api.identity import get_identity_manager

    private_key, public_key = keys
    current_mode = get_identity_manager().identity.active_mode.value
    owner = {**EDGE, "Authorization": f"Bearer {_token(private_key, 'user_owner')}"}
    with TestClient(_app(tmp_path, public_key, "user_owner")) as client:
        response = client.post("/v1/identity/mode", json={"mode": current_mode}, headers=owner)
    assert response.status_code == 200, response.text


def test_public_routes_stay_public(tmp_path, keys) -> None:
    _, public_key = keys
    with TestClient(_app(tmp_path, public_key, "*")) as client:
        assert client.get("/health/live", headers=EDGE).status_code == 200
        assert client.get("/api/telemetry/metrics", headers=EDGE).status_code != 401
