"""Tests for HINA Anime Lip-Sync Studio (`apps/api/hinaa_api/anime_studio/`)."""

from __future__ import annotations

from pathlib import Path

from hinaa_api.anime_studio import (
    DEFAULT_FONT_PATH,
    audio_stream_md5,
    build_mouth_track,
    check_image_edit_capability,
    group_caption_words,
    phoneme_units,
)
from hinaa_api.agent.agentic_runner import DEFAULT_AGENTIC_TOOLS
from hinaa_api.tools.registry import registry


def test_mukta_bold_font_bundled() -> None:
    assert DEFAULT_FONT_PATH.exists(), f"Missing font: {DEFAULT_FONT_PATH}"
    assert DEFAULT_FONT_PATH.stat().st_size > 100_000


def test_phoneme_units_devanagari_and_english_bilabials() -> None:
    deva = phoneme_units("माँ")
    assert any(u[0] == "c" and u[1] == 0.0 for u in deva), "Bilabial म must close mouth (0.0)"
    assert any(u[0] == "v" and u[1] >= 0.9 for u in deva), "Vowel आ must open wide"

    en = phoneme_units("marry")
    assert en and en[0][0] == "c" and en[0][1] == 0.0
    en_fb = phoneme_units("bump")
    assert any(u[0] == "c" and u[1] == 0.0 for u in en_fb)


def test_mouth_track_pins_bilabials_and_leads_audio() -> None:
    import numpy as np

    fps = 30
    N = 90
    env = np.full(N, 0.2, dtype=np.float32)
    words = [["माँ", 0.5, 1.0, "r"]]
    o, w, pin = build_mouth_track(words, "r", N, env, fps=fps, lead_sec=0.035)
    assert pin.any(), "Expected bilabial closure pin frames for माँ"
    assert (o[pin] == 0.0).all(), "Pinned bilabial frames must stay strictly closed (0.0)"
    assert o.max() > 0.5, "Vowel frames must open mouth"
    assert len(w) == N


def test_group_caption_words_respects_speaker_and_length() -> None:
    words = [
        ["अरे", 0.1, 0.3, "k"],
        ["बहुत", 0.35, 0.6, "k"],
        ["मारती", 0.65, 0.9, "k"],
        ["हो", 0.95, 1.1, "k"],
        ["हाँ?", 1.2, 1.4, "r"],
    ]
    groups = group_caption_words(words)
    assert len(groups) >= 2
    assert groups[-1][0][3] == "r"
    assert all(len(g) <= 3 for g in groups)


def test_tools_registered_and_in_agentic_defaults() -> None:
    registered = set(registry.list_tools())
    assert "audio_extract_verify" in registered
    assert "anime_lipsync_render" in registered
    assert "audio_extract_verify" in DEFAULT_AGENTIC_TOOLS
    assert "anime_lipsync_render" in DEFAULT_AGENTIC_TOOLS


def test_capability_report_is_honest() -> None:
    cap = check_image_edit_capability()
    assert "image_edit_configured" in cap
    assert "providers" in cap
    assert "note" in cap


def test_audio_stream_md5_handles_missing_file() -> None:
    res = audio_stream_md5(Path("nonexistent_audio_file_12345.mp4"))
    assert res["ok"] is False
    assert res["md5"] is None


def test_asr_and_stems_tools_registered_and_honest() -> None:
    from hinaa_api.anime_studio import asr_and_stems_status, separate_vocal_stem, transcribe_word_timestamps

    registered = set(registry.list_tools())
    assert "audio_transcribe_words" in registered
    assert "audio_separate_stems" in registered
    assert "audio_transcribe_words" in DEFAULT_AGENTIC_TOOLS
    assert "audio_separate_stems" in DEFAULT_AGENTIC_TOOLS

    status = asr_and_stems_status()
    assert status["playwright_installed"] is True

    # Missing file fails honestly without fabricating output
    assert transcribe_word_timestamps("missing_file_xyz.mp3")["ok"] is False
    assert separate_vocal_stem("missing_file_xyz.mp3", "out_tmp_xyz")["ok"] is False


def test_skills_and_mcp_and_swarm_tools_enabled() -> None:
    for name in (
        "list_workspace_skills",
        "read_workspace_skill",
        "github_mcp",
        "subagent_fork",
        "subagent_fork_batch",
        "swarm_orchestrate",
        "workspace_spawn_subagent",
    ):
        assert name in DEFAULT_AGENTIC_TOOLS, f"Missing from DEFAULT_AGENTIC_TOOLS: {name}"
