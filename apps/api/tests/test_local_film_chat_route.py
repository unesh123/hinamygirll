"""Regression tests for integrated local_film chat-to-MP4 route & caption grounding."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hinaa_api.creative.local_film.planner import parse
from hinaa_api.offline_chat import create_app


def test_parse_defaults_captions_off_unless_requested() -> None:
    assert parse("Create a 5-second vertical sunrise video over layered mountains.")["captions"] is False
    assert parse("Create a 4-second vertical ocean waves video, no captions")["captions"] is False
    assert parse("Create a 4-second ocean video without text")["captions"] is False
    assert parse("Create a 4-second ocean video, no overlays or labels")["captions"] is False
    assert parse("Create a 4-second text-free sea video")["captions"] is False
    assert parse("Create a 4-second ocean video with no subtitles")["captions"] is False
    assert parse("Create a 5-second paper collage video.")["captions"] is False
    assert parse("Create a 5-second paper collage video, no text or captions")["captions"] is False


def test_parse_enables_captions_only_when_explicit_and_not_opted_out() -> None:
    quoted = parse('Create a 5-second sunrise video titled "Golden Morning"')
    assert quoted["captions"] is True
    assert quoted["title"] == "Golden Morning"

    explicit = parse("Create a 5-second sunrise video with captions")
    assert explicit["captions"] is True

    paper = parse("Create a 5-second paper typography collage video")
    assert paper["captions"] is True

    # Opt-out always wins even if a title or keyword appears.
    override = parse('Create a 5-second sunrise video "Golden Morning" with no text')
    assert override["captions"] is False
    assert override["title"] is None


@pytest.mark.parametrize(
    "prompt",
    [
        "Create a 10-second photoreal 16:9 video of a dragon singing",
        "Create a 2-second sunrise video",
        "Create a 3-minute ocean video",
        "Create a 5-second video of a puppy running in a park",
        "Create a 5-second vertical video of a fox running through a forest. No text or captions",
        "Create a 5-second ocean video with a whale swimming",
        "Create a 5-second city video with a train passing",
        "Create a 5-second space video with an astronaut floating",
        "Create a 5-second sunset video of a kangaroo leaping over hills",
        "Create a 5-second video of an abstract concept",
    ],
)
def test_parse_rejects_unsupported_briefs_honestly(prompt: str) -> None:
    with pytest.raises(ValueError):
        parse(prompt)


def test_offline_chat_rejects_unsupported_and_missing_header(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HINAA_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("HINAA_FILM_WEB", raising=False)
    app = create_app()
    client = TestClient(app)

    assert client.get("/api/health").json()["profile"] == "offline-film"

    # Missing X-Hina-Film header must be blocked.
    r_csrf = client.post(
        "/api/local-film",
        data={"prompt": "Create a 4-second sunrise video"},
        headers={"content-length": "200"},
    )
    assert r_csrf.status_code == 403

    # Unsupported brief returns 422 with clear capability limit message.
    r_bad = client.post(
        "/api/local-film",
        data={"prompt": "Create a 10-second photoreal 16:9 video of a dragon singing"},
        headers={"x-hina-film": "1", "content-length": "200"},
    )
    assert r_bad.status_code == 422
    assert "vertical 2D" in r_bad.json()["detail"]

    # Non-MP4 attachment rejected honestly.
    r_txt = client.post(
        "/api/local-film",
        data={"prompt": "Create a 4-second ocean video, no captions"},
        files={"reference": ("notes.txt", b"hello", "text/plain")},
        headers={"x-hina-film": "1"},
    )
    assert r_txt.status_code == 422
    assert "MP4" in r_txt.json()["detail"]
