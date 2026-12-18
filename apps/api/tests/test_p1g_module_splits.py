"""Behavior-preserving split gates; no new product behavior is specified here."""

from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path

from scripts.audit_module_splits import audit_module_splits, normalize_contract

REPOSITORY = Path(__file__).resolve().parents[3]
EVIDENCE = REPOSITORY / "docs/evidence"


def _digest(value):
    return hashlib.sha256(
        json.dumps(
            normalize_contract(value), sort_keys=True, separators=(",", ":"), default=str
        ).encode()
    ).hexdigest()


def test_no_api_python_module_exceeds_1500_lines():
    assert audit_module_splits()["oversized"] == []


def test_all_moved_definitions_match_the_merged_baseline():
    report = audit_module_splits()
    assert report["definitionsChecked"] >= 450
    assert report["mismatches"] == []


def test_openapi_contract_is_unchanged(client):
    baseline = json.loads((EVIDENCE / "p1g-contracts.json").read_text(encoding="utf8"))
    assert _digest(client.app.openapi()) == baseline["before"]["openapi"]


def test_settings_fields_and_validator_order_are_unchanged():
    from hinaa_api.config import Settings

    baseline = json.loads((EVIDENCE / "p1g-contracts.json").read_text(encoding="utf8"))
    assert _digest(Settings.model_json_schema()) == baseline["before"]["settings"]
    decorators = Settings.__pydantic_decorators__
    order = {
        kind: [
            {
                "name": name,
                "qualname": value.func.__qualname__,
                "mode": getattr(value.info, "mode", None),
            }
            for name, value in getattr(decorators, kind).items()
        ]
        for kind in ("model_validators", "field_validators")
    }
    assert _digest(order) == baseline["before"]["settingsValidators"]


def test_route_bindings_stay_with_their_own_application(client, settings):
    from hinaa_api.main import create_app

    other = create_app(settings)

    def context(app):
        endpoint = next(
            route.endpoint
            for route in app.routes
            if getattr(route, "path", None) == "/v1/conversations"
        )
        return inspect.getclosurevars(endpoint).nonlocals["_context"]

    first, second = context(client.app), context(other)
    assert first is not second
    assert first.service is client.app.state.service
    assert second.service is other.state.service
    assert first.memory_service is client.app.state.memory_service
    assert second.memory_service is other.state.memory_service
