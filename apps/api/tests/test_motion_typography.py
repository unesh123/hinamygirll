"""Tests for P25 honest lyric alignment modes and motion typography composition compilation."""

from __future__ import annotations

from pathlib import Path

from hinaa_api.creative.lyric_video import LyricVideoSpec, build_page_data
from hinaa_api.motion_studio import BeatGrid, MotionComposition, align_lyrics_to_audio, compile_composition


def test_align_lyrics_honestly_reports_line_proportion_beat_snapped() -> None:
    grid = BeatGrid(
        bpm=120.0,
        beats=[0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0],
        downbeats=[0.0, 2.0, 4.0, 6.0],
        confidence=0.85,
        duration_seconds=6.0,
        cut_timestamps=[2.0, 4.0],
        scene_durations=[2.0, 2.0, 2.0],
        cut_mode="beat_locked",
    )
    res = align_lyrics_to_audio(
        ["First neon verse", "Second blade flash", "Final echo fades"],
        beat_grid=grid,
        total_duration=6.0,
    )
    assert res["alignment_mode"] == "line_proportion_beat_snapped"
    assert res["word_level"] is False
    assert "no word-level forced aligner" in res["note"].lower()
    lines = res["lines"]
    assert len(lines) == 3
    assert lines[0]["start"] == 0.0
    assert lines[-1]["end"] == 6.0
    for item in lines:
        assert item["word_timestamps"] is None
        assert item["end"] > item["start"]
        if item["end"] < 6.0:
            assert min(abs(item["end"] - b) for b in grid.beats) <= 0.04


def test_align_lyrics_uses_configured_forced_aligner_when_supplied() -> None:
    def fake_forced_aligner(lines: list[str], audio_path: str | Path | None):
        return [
            {"index": i, "text": ln, "start": i * 1.5, "end": (i + 1) * 1.5, "word_timestamps": [{"word": ln, "start": i * 1.5, "end": (i + 1) * 1.5}]}
            for i, ln in enumerate(lines)
        ]

    res = align_lyrics_to_audio(["Hello world", "Next line"], forced_aligner=fake_forced_aligner)
    assert res["alignment_mode"] == "forced_aligner"
    assert res["word_level"] is True
    assert res["lines"][0]["word_timestamps"] is not None


def test_lyric_video_page_data_reports_honest_alignment_mode() -> None:
    spec = LyricVideoSpec(lines=[{"text": "Alpha"}, {"text": "Omega"}])
    page_data = build_page_data(spec, audio_duration=4.0)
    assert page_data["alignment_mode"] == "line_proportion_beat_snapped"

    explicit_spec = LyricVideoSpec(lines=[{"text": "Alpha", "start": 0.0, "end": 2.0}, {"text": "Omega", "start": 2.0, "end": 4.0}])
    explicit_data = build_page_data(explicit_spec, audio_duration=4.0)
    assert explicit_data["alignment_mode"] == "explicit_timestamps"


def test_motion_composition_typography_and_compiler_preserve_beat_cuts(tmp_path: Path) -> None:
    comp = MotionComposition.model_validate(
        {
            "version": 2,
            "fps": 30,
            "accents": [0.5, 1.0, 1.5, 2.0, 2.5],
            "beat_cuts": [1.5],
            "alignment_mode": "line_proportion_beat_snapped",
            "scenes": [
                {
                    "duration": 1.5,
                    "background": "#090d16",
                    "accent": "#38bdf8",
                    "layers": [
                        {
                            "kind": "text",
                            "text": "PRECISION EDIT",
                            "x": 0.5,
                            "y": 0.5,
                            "size": 0.08,
                            "max_width": 0.8,
                            "per_glyph": {"mode": "elastic", "by": "char", "stagger_s": 0.04},
                        }
                    ],
                },
                {
                    "duration": 1.5,
                    "background": "#0f172a",
                    "accent": "#a855f7",
                    "layers": [{"kind": "text", "text": "HINA STUDIO", "x": 0.5, "y": 0.5, "size": 0.08, "max_width": 0.8}],
                },
            ],
        }
    )
    assert comp.beat_cuts == [1.5]
    assert comp.alignment_mode == "line_proportion_beat_snapped"
    assert comp.safe_zone_warnings(1080, 1920) == []
    html = compile_composition(comp, tmp_path, 1080, 1920)
    assert "PRECISION EDIT" in html
    assert "window.setAnimationTime" in html
