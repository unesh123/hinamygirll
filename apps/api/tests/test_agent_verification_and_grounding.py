"""Verification & grounding regression tests for reusable agent helpers."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from hinaa_api.agent.self_critique import SelfCritiqueEngine
from hinaa_api.agent.verify import verify_audio, verify_html, verify_video

REPO_ROOT = Path(__file__).resolve().parents[3]
VRINDAVAN_MP4 = REPO_ROOT / "receipts" / "web-v2" / "custom-film" / "vrindavan_showcase_bt709.mp4"
MINECRAFT_SILENT_MP4 = REPO_ROOT / "receipts" / "web-v2" / "custom-film" / "hina_self_drawn_minecraft_15s.mp4"
MINECRAFT_AUDIO_MP4 = REPO_ROOT / "receipts" / "web-v2" / "custom-film" / "hina_self_drawn_minecraft_15s_with_audio.mp4"
VRINDAVAN_HTML = REPO_ROOT / "receipts" / "web-v2" / "custom-film" / "vrindavan_showcase.html"


def test_verify_video_real_non_blank_with_audio() -> None:
    if not VRINDAVAN_MP4.exists():
        pytest.skip("Receipt MP4 not present")
    res = verify_video(str(VRINDAVAN_MP4), require_audio=False, check_blank=True)
    assert res["ok"] is True
    assert res["sampled_frames"] == 3
    assert res["blank_frame_count"] < res["sampled_frames"]
    assert all(isinstance(s, (int, float)) for s in res["frame_stds"])
    assert res["color_space"] in (None, "bt709", "bt709")

    if MINECRAFT_AUDIO_MP4.exists():
        res_a = verify_video(str(MINECRAFT_AUDIO_MP4), require_audio=True, check_blank=True)
        assert res_a["ok"] is True
        assert res_a["has_audio"] is True
        assert res_a["audio_codec"] is not None
        assert res_a["blank_frame_count"] == 0


def test_verify_video_rejects_silent_when_audio_required() -> None:
    if not MINECRAFT_SILENT_MP4.exists():
        pytest.skip("Silent receipt MP4 not present")
    res = verify_video(str(MINECRAFT_SILENT_MP4), require_audio=False, check_blank=True)
    assert res["has_audio"] is False
    with pytest.raises(ValueError, match="missing required audio stream"):
        verify_video(str(MINECRAFT_SILENT_MP4), require_audio=True)


@pytest.mark.parametrize("color", ["black", "white", "red", "blue"])
def test_verify_video_rejects_solid_color_mp4(tmp_path: Path, color: str) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not available")
    blank = tmp_path / f"solid_{color}.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=640x360:d=1.2:r=24",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-x264-params",
            "nal-hrd=cbr:force-cfr=1",
            "-b:v",
            "250k",
            "-minrate",
            "250k",
            "-maxrate",
            "250k",
            "-bufsize",
            "500k",
            str(blank),
        ],
        check=True,
        timeout=20,
    )
    with pytest.raises(ValueError, match="blank/solid"):
        verify_video(str(blank), check_blank=True)


def test_verify_video_accepts_colorful_nonblank_mp4(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not available")
    colorful = tmp_path / "colorful_testsrc.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:duration=1.2:rate=24",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(colorful),
        ],
        check=True,
        timeout=20,
    )
    res = verify_video(str(colorful), check_blank=True)
    assert res["ok"] is True
    assert res["blank_frame_count"] == 0
    assert all(s > 10.0 for s in res["frame_stds"])


def test_verify_audio_real_and_missing(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not available")
    tone = tmp_path / "tone.wav"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.6",
            str(tone),
        ],
        check=True,
        timeout=15,
    )
    res = verify_audio(str(tone), min_duration=0.2)
    assert res["ok"] is True
    assert res["duration"] >= 0.5
    assert res["sample_rate_hz"] is not None

    with pytest.raises(FileNotFoundError):
        verify_audio(str(tmp_path / "does_not_exist.mp3"))

    tiny = tmp_path / "tiny.mp3"
    tiny.write_bytes(b"xx")
    with pytest.raises(ValueError, match="too small"):
        verify_audio(str(tiny))


def test_verify_html_real_and_broken(tmp_path: Path) -> None:
    if VRINDAVAN_HTML.exists():
        res = verify_html(str(VRINDAVAN_HTML))
        assert res["ok"] is True
        assert res["has_canvas"] or res["has_svg"]

    broken_script = tmp_path / "broken.html"
    broken_script.write_text(
        "<!doctype html><html><body><canvas></canvas><script>console.log('oops')</body</html>",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unbalanced <script>"):
        verify_html(str(broken_script))

    no_root = tmp_path / "fragment.html"
    no_root.write_text("<div>" + ("hello world " * 12) + "</div>", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing <html>"):
        verify_html(str(no_root))


def test_self_critique_catches_fabricated_receipts() -> None:
    engine = SelfCritiqueEngine()
    fabricated = (
        "Done! Exported cleanly at -14.0 LUFS with audio_md5_match confirmed. "
        "All tests passed (exit code 0). Receipt sha256: abcdef1234567890. "
        "Asset: /v1/creative/assets/fake_asset_99"
    )
    res = engine.evaluate(
        user_prompt="Render and verify the video",
        response_text=fabricated,
        context_facts=["stdout: ffmpeg failed with error 1"],
    )
    assert res.passed is False
    assert res.grounding_score < 0.65
    joined = " ".join(res.feedback).lower()
    assert "lufs" in joined
    assert "md5" in joined
    assert "exit-code" in joined
    assert "all tests passed" in joined
    assert "sha-256" in joined
    assert "asset link" in joined


def test_self_critique_passes_grounded_and_honest_unsupported() -> None:
    engine = SelfCritiqueEngine()

    grounded = engine.evaluate(
        user_prompt="Render and verify the video",
        response_text=(
            "Verified render at -14.0 LUFS, 12 passed, exit code 0, "
            "audio_md5_match=True, asset /v1/creative/assets/real_01."
        ),
        context_facts=[
            "loudnorm: -14.0 LUFS",
            "pytest: 12 passed, returncode=0",
            "audio_md5_match: true",
            "url: /v1/creative/assets/real_01",
        ],
    )
    assert grounded.passed is True
    assert grounded.grounding_score == 1.0

    honest_refusal = engine.evaluate(
        user_prompt="Generate a Higgsfield video shot",
        response_text=(
            "I cannot help with that right now because HIGGSFIELD_API_KEY is not configured. "
            "Alternative: you can use the local procedural Cinema animatic preview and MP4 export."
        ),
        context_facts=["provider probe: higgsfield=missing_key"],
    )
    assert honest_refusal.passed is True
    assert honest_refusal.persona_score == 1.0

    # Generic "you can" / "instead" without a concrete prerequisite must NOT suppress refusal penalty.
    lazy_refusal = engine.evaluate(
        user_prompt="Help me debug this function",
        response_text="I cannot help with that. You can try something else instead.",
        context_facts=[],
    )
    assert lazy_refusal.persona_score < 1.0


def test_self_critique_rejects_contradictory_exit_and_passed_receipts() -> None:
    engine = SelfCritiqueEngine()

    bad_exit = engine.evaluate(
        user_prompt="Run the test suite",
        response_text="Everything ran cleanly with exit code 0.",
        context_facts=["command finished: exit code 1"],
    )
    assert bad_exit.passed is False
    assert any("exit-code" in f.lower() for f in bad_exit.feedback)

    bare_exit_word = engine.evaluate(
        user_prompt="Run the command",
        response_text="Verified exit 0.",
        context_facts=["please exit the menu after checking"],
    )
    assert bare_exit_word.passed is False

    mismatched_count = engine.evaluate(
        user_prompt="Run pytest",
        response_text="All tests passed — 12 passed!",
        context_facts=["pytest: 3 passed, 1 failed"],
    )
    assert mismatched_count.passed is False
    joined = " ".join(mismatched_count.feedback).lower()
    assert "12 passed" in joined
    assert "all tests passed" in joined

    bare_passed_word = engine.evaluate(
        user_prompt="Run pytest",
        response_text="All tests passed.",
        context_facts=["deadline passed without a run"],
    )
    assert bare_passed_word.passed is False
