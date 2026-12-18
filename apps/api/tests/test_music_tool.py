"""compose_music calls ElevenLabs Music correctly, saves real MP3s and fails honestly."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from hinaa_api.tools import music_tool

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" * 600


@pytest.fixture
def env(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(music_tool, "DOCS_DIR", tmp_path)
    settings = SimpleNamespace(elevenlabs_api_key=SecretStr("test-key"), elevenlabs_base_url="https://api.elevenlabs.io")
    monkeypatch.setattr(music_tool, "get_settings", lambda: settings)

    def use(handler):
        def transport(request):
            seen["request"] = request
            return handler(request)
        monkeypatch.setattr(music_tool, "_make_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(transport)))

    return SimpleNamespace(tmp=tmp_path, seen=seen, use=use, settings=settings)


def run(params):
    return asyncio.run(music_tool.compose_music_handler(music_tool.MusicParams(**params)))


def test_request_matches_the_elevenlabs_music_api(env):
    env.use(lambda r: httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"}))
    result = run({"prompt": "Lo-fi Nepali flute over soft drums, 80 BPM", "title": "Kathmandu Dusk", "duration_seconds": 20})
    req = env.seen["request"]
    assert req.method == "POST" and req.url.path == "/v1/music"
    assert req.url.params["output_format"] == "mp3_44100_128"
    assert req.headers["xi-api-key"] == "test-key"
    body = json.loads(req.content)
    assert body == {"prompt": "Lo-fi Nepali flute over soft drums, 80 BPM", "music_length_ms": 20000,
                    "model_id": "music_v2_5", "force_instrumental": True}
    assert result["status"] == "success"
    saved = env.tmp / result["audioDoc"]
    assert saved.read_bytes() == MP3 and saved.suffix == ".mp3"
    assert json.loads((env.tmp / f"{result['docId']}.metadata.json").read_text())["kind"] == "music"


def test_missing_key_is_explained_without_a_request(env):
    env.settings.elevenlabs_api_key = None
    env.use(lambda r: pytest.fail("no request expected"))
    result = run({"prompt": "anything goes here"})
    assert result["status"] == "error" and "ELEVENLABS_API_KEY" in result["error"]


@pytest.mark.parametrize("code, hint", [(401, "invalid"), (402, "credits"), (422, "rejected"), (429, "rate limited")])
def test_http_errors_are_reported_with_a_reason(env, code, hint):
    env.use(lambda r: httpx.Response(code, json={"detail": "nope"}))
    result = run({"prompt": "upbeat synthwave"})
    assert result["status"] == "error" and str(code) in result["error"] and hint in result["error"]
    assert list(env.tmp.glob("*.mp3")) == []


def test_non_audio_body_is_never_saved_as_a_song(env):
    env.use(lambda r: httpx.Response(200, content=b"<html>error</html>" * 100, headers={"content-type": "text/html"}))
    result = run({"prompt": "upbeat synthwave"})
    assert result["status"] == "error" and list(env.tmp.glob("*.mp3")) == []


def test_compose_music_is_paid_and_waits_for_approval():
    from hinaa_api.agent.tool_execution import classify

    assert classify("compose_music", {"prompt": "x"}, SimpleNamespace())[0] == "paid"
