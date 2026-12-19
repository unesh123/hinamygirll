"""Catalog discovery must never infer, unlock a denied model or change a choice."""

import importlib.util
from pathlib import Path

import httpx
import pytest

from hinaa_api.config import Settings

spec = importlib.util.spec_from_file_location(
    "run_xkiro_catalog", Path(__file__).resolve().parents[1] / "scripts/run_xkiro_catalog.py"
)
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


def source_settings():
    return Settings(
        _env_file=None,
        XKIRO_API_KEY="test-catalog-credential",
        XKIRO_BASE_URL="https://gateway.invalid/v1",
        XKIRO_MODEL="qwen/test:free",
        XKIRO_ALLOWED_MODELS="qwen/test:free",
    )


def test_catalog_expands_only_confirmed_chat_access_without_inference():
    source = source_settings()
    requests = []

    def respond(request):
        requests.append(request)
        assert request.method == "GET"
        assert str(request.url) == "https://gateway.invalid/v1/models"
        assert request.headers["Authorization"] == "Bearer test-catalog-credential"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "qwen/test:free", "access": {"available": True}},
                    {"id": "minimax/test", "access": {"available": True}},
                    {"id": "minimax/test", "access": {"available": True}},
                    {
                        "id": "tier/denied",
                        "access": {"available": False, "reason": "plan_tier_too_low"},
                    },
                    {"id": "old/model", "access": {"available": False, "reason": "discontinued"}},
                    {"id": "unknown/access"},
                    {"id": "not/boolean", "access": {"available": "true"}},
                    {"id": "image/model", "modality": "image", "access": {"available": True}},
                    {"id": "*", "access": {"available": True}},
                    None,
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        configured, summary = launcher.catalog_settings(source, client)
    assert len(requests) == 1
    assert configured.xkiro_allowed_models == ["qwen/test:free", "minimax/test"]
    assert configured.active_xkiro_model == source.active_xkiro_model
    assert source.xkiro_allowed_models == ["qwen/test:free"]
    assert summary["available"] == 2
    assert summary["generationRequestsForVerification"] == 0
    assert "test-catalog-credential" not in str(summary)
    with pytest.raises(ValueError):
        configured.resolve_xkiro_model("tier/denied")


@pytest.mark.parametrize(
    "status,payload",
    [
        (401, {"error": "test-catalog-credential"}),
        (302, {}),
        (200, {}),
        (200, {"data": []}),
        (200, {"data": [{"id": "qwen/test:free", "access": {"available": False}}]}),
        (200, {"data": [{"id": "other/model", "access": {"available": True}}]}),
    ],
)
def test_catalog_failure_never_uses_a_wildcard_or_substitutes_default(status, payload):
    source = source_settings()
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, json=payload))
    ) as client:
        with pytest.raises(ValueError) as error:
            launcher.catalog_settings(source, client)
    assert "test-catalog-credential" not in str(error.value)
    assert source.xkiro_allowed_models == ["qwen/test:free"]
    assert source.active_xkiro_model == "qwen/test:free"
