from hinaa_api.tool_audit import classify_probe


def test_success_wrapper_cannot_hide_nested_failure():
    assert (
        classify_probe(
            {"status": "success", "data": {"data": {"error": "API key is not configured"}}}, 200
        )[0]
        == "broken"
    )
    assert classify_probe({"result": "Service API key is not configured."}, 200)[0] == "broken"


def test_simulation_is_not_real_and_blocked_network_is_not_provider_health():
    assert classify_probe({"status": "success", "mode": "mock"}, 200)[0] == "stub"
    assert (
        classify_probe({"status": "success", "results": []}, 200, blocked_requests=1)[0] == "broken"
    )


def test_actual_contract_and_explicit_guard_outcomes_are_distinct():
    assert classify_probe({"status": "success", "files": ["fixture.txt"]}, 200)[0] == "real"
    assert classify_probe({"code": "TOOL_DISABLED"}, 403, guarded=True)[0] == "risky"
    assert classify_probe({"status": "success"}, 200, guarded=True)[0] == "broken"


def test_catalog_marks_stale_evidence_broken_without_calling_handler(
    tmp_path, monkeypatch, settings
):
    import json

    from hinaa_api import tool_audit
    from hinaa_api.tools.registry import ToolDefinition, ToolRegistry

    registry = ToolRegistry()

    def handler():
        raise AssertionError("Inventory must never execute a handler")

    definition = ToolDefinition(
        name="audit_fixture",
        display_name="Audit fixture",
        description="Metadata only",
        parameters={},
        required_parameters=[],
    )
    registry.register(definition, handler)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "tools": [
                    {
                        "name": "audit_fixture",
                        "classification": "real",
                        "fingerprint": "old-version",
                    }
                ]
            }
        ),
        encoding="utf8",
    )
    monkeypatch.setattr(tool_audit, "registry", registry)
    monkeypatch.setattr(tool_audit, "MANIFEST", manifest)
    row = tool_audit.catalog(settings)["tools"][0]
    assert row["classification"] == "broken"
    assert row["probeCurrent"] is False
    assert row["evidence"] is None
