import pytest
from hinaa_api.tools.kinetic_reel_tool import (
    PRESET_CONFIGS,
    build_kinetic_reel_html,
    KineticReelParams,
)


def test_15_presets_exist():
    assert len(PRESET_CONFIGS) == 15
    expected_keys = [
        "claude-keynote",
        "higgsfield-liquid",
        "cyber-redline",
        "tokyo-sakuga",
        "brutalist-swiss",
        "neon-monolith",
        "quantum-void",
        "hyper-grid",
        "velvet-noir",
        "acid-gradient",
        "retro-terminal",
        "solar-flare",
        "cobalt-matrix",
        "titanium-apex",
        "starlight-horizon",
    ]
    for key in expected_keys:
        assert key in PRESET_CONFIGS, f"Missing preset: {key}"
        cfg = PRESET_CONFIGS[key]
        assert "name" in cfg
        assert "primary" in cfg
        assert "bg" in cfg
        assert "tagline" in cfg
        assert "climax_metric" in cfg
        assert "climax_punch" in cfg


def test_html_composition_contains_hina_seek_and_viewport():
    html = build_kinetic_reel_html(
        preset_key="brutalist-swiss",
        topic="Autonomous Architecture",
        duration_sec=10,
    )
    # Check resolution & viewport
    assert 'width: 1080px; height: 1920px;' in html or 'width: 1080px' in html
    assert 'viewport" content="width=1080, height=1920' in html

    # Check frame-exact seeking hook
    assert "window.__hinaSeek = function(t)" in html
    assert "window.__drawCanvasAt = function(t)" in html
    assert "durationSec = 10" in html

    # Check topic injection
    assert "AUTONOMOUS ARCHITECTURE" in html or "Autonomous Architecture" in html


def test_kinetic_reel_params_defaults_and_validation():
    p = KineticReelParams(topic="Mastery")
    assert p.preset == "claude-keynote"
    assert p.duration == 14

    p_custom = KineticReelParams(
        topic="Quantum Leap",
        preset="quantum-void",
        duration=20,
        hook_highlight="SUPERPOSITION",
    )
    assert p_custom.preset == "quantum-void"
    assert p_custom.duration == 20
    assert p_custom.hook_highlight == "SUPERPOSITION"
