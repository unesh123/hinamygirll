"""
Test Suite for Honest Agent Guarantees & Web Preview Tools.

Verifies:
1. ClaimVerificationGuard detects unproven actions, fake URLs, and fabricated deployments.
2. RepetitionDetector detects >80% duplicated replies across consecutive turns.
3. Model configurations contain zero synthetic model names (e.g. claude-fable-5).
4. WebPreviewManager creates clean project scaffolds, starts live previews, and stops servers cleanly.
"""

import os
import shutil
import tempfile
import pytest
from pathlib import Path

from hinaa_api.cognitive.claim_checker import ClaimVerificationGuard, RepetitionDetector
from hinaa_api.tools.web_preview_tools import WebPreviewManager
from hinaa_api.config import get_settings
from hinaa_api.capabilities import build_capability_registry


def test_claim_verification_guard_detects_unproven_claims():
    guard = ClaimVerificationGuard()

    # Unproven claim: claims file was saved and site was deployed, but tool_events is empty
    unproven_response = (
        "I have created and saved the file to output/sites/demo/index.html and "
        "deployed your application live at https://secure-transfer.hinaa.ai/demo. "
        "Check it out now!"
    )
    res = guard.verify_claims(unproven_response, tool_events=[])
    assert not res["is_honest"]
    assert len(res["unverified_claims"]) >= 1

    # Sanitized response should flag or strip the unproven claims
    sanitized = guard.sanitize_response(unproven_response, res)
    assert "[UNVERIFIED CLAIM" in sanitized or "unverified" in sanitized.lower()

    # Honest claim with actual tool event evidence
    honest_response = "I created the file index.html with Three.js particles."
    honest_events = [
        {"tool": "write_file", "parameters": {"file_path": "index.html"}, "output": {"status": "success"}}
    ]
    honest_res = guard.verify_claims(honest_response, tool_events=honest_events)
    assert honest_res["is_honest"]


def test_repetition_detector():
    detector = RepetitionDetector(similarity_threshold=0.80)

    history = [
        "I am working on your task right now, babe! Let me check the directory.",
        "Here are the files in your project directory.",
    ]

    # Exactly identical or >80% similar reply
    duplicate_reply = "I am working on your task right now, babe! Let me check the directory."
    assert detector.is_repetitive(duplicate_reply, history)

    # Substantially new reply
    new_reply = "All unit tests have passed successfully across 12 test files."
    assert not detector.is_repetitive(new_reply, history)


def test_zero_synthetic_model_names_in_config_and_capabilities():
    settings = get_settings()
    forbidden = ("fake-model", "mock-llm", "placeholder", "dummy-model")
    for attr in ("active_cavoti_model", "active_oxion_model", "codecraft_model"):
        val = getattr(settings, attr, "").lower()
        assert val
        for token in forbidden:
            assert token not in val

    registry = build_capability_registry(settings)
    assert len(registry.models) > 0
    for model in registry.models:
        mid = model.id.lower()
        for token in forbidden:
            assert token not in mid


def test_web_preview_manager_lifecycle():
    with tempfile.TemporaryDirectory() as tmpdir:
        mgr = WebPreviewManager(output_dir=tmpdir)

        # 1. Create project
        create_res = mgr.create_web_project("sample-app", template="particle-hero")
        assert create_res["ok"]
        project_dir = Path(create_res["directory"])
        assert project_dir.exists()
        assert (project_dir / "index.html").exists()

        html_content = (project_dir / "index.html").read_text(encoding="utf-8")
        assert "three" in html_content.lower() or "canvas" in html_content.lower()

        # 2. Start preview on auto port
        start_res = mgr.start_preview("sample-app")
        assert start_res["status"] == "running"
        assert "http://127.0.0.1:" in start_res["url"]
        assert start_res["iframe_card"]["type"] in ("website_preview", "website_preview_card")

        # 3. Stop preview
        stop_res = mgr.stop_preview("sample-app")
        assert stop_res["status"] in ("stopped", "not_running")
