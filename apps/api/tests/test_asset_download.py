"""Tests for P24 safe streaming asset downloader & Runtime A surface wiring."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest

from hinaa_api.harness.loop_tools import validate_action
from hinaa_api.harness.tool_surface import build_surface
from hinaa_api.tools.asset_download import asset_download


def _fake_mp4_bytes(size: int = 1024) -> bytes:
    header = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    if size <= len(header):
        return header[:size]
    return header + (b"A" * (size - len(header)))


def _fake_png_bytes() -> bytes:
    return b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfake-png-payload"


@pytest.mark.asyncio
async def test_asset_download_happy_path_writes_hashed_file_and_manifest(tmp_path: Path) -> None:
    payload = _fake_mp4_bytes(4096)
    expected_sha = hashlib.sha256(payload).hexdigest()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "video/mp4", "content-length": str(len(payload))},
            content=payload,
        )

    transport = httpx.MockTransport(handler)
    res = await asset_download(
        "https://cdn.example.com/media/trailer.mp4",
        dest_dir=tmp_path,
        transport=transport,
    )

    assert res["status"] == "success"
    assert res["sha256"] == expected_sha
    assert res["size_bytes"] == len(payload)
    assert res["detected_mime"] == "video/mp4"
    assert res["warning"] is None

    saved = Path(res["path"])
    assert saved.exists()
    assert saved.name == f"{expected_sha[:12]}-trailer.mp4"
    assert saved.read_bytes() == payload

    manifest = Path(res["manifest_path"])
    assert manifest.exists()
    lines = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 1
    assert lines[0]["sha256"] == expected_sha
    assert lines[0]["detected_mime"] == "video/mp4"


@pytest.mark.asyncio
async def test_asset_download_rejects_oversized_via_content_length_and_stream_counter(tmp_path: Path) -> None:
    def cl_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/octet-stream", "content-length": "9999999"},
            content=b"small",
        )

    res1 = await asset_download(
        "https://cdn.example.com/huge.bin",
        max_bytes=512,
        dest_dir=tmp_path,
        transport=httpx.MockTransport(cl_handler),
    )
    assert res1["status"] == "error"
    assert res1["code"] == "file_too_large"
    assert list(tmp_path.iterdir()) == []

    # Now lie/omit Content-Length and stream more than max_bytes across chunks
    big_chunk = b"X" * 1024

    class StreamingNoCL(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(5):
                yield big_chunk

    def stream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "video/mp4"}, stream=StreamingNoCL())

    res2 = await asset_download(
        "https://cdn.example.com/no-cl.mp4",
        max_bytes=2048,
        dest_dir=tmp_path,
        transport=httpx.MockTransport(stream_handler),
    )
    assert res2["status"] == "error"
    assert res2["code"] == "file_too_large"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "blocked_url",
    [
        "file:///etc/passwd",
        "http://127.0.0.1:8000/secret",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal.mp4",
        "http://[::ffff:127.0.0.1]/loopback",
        "https://metadata.google.internal/computeMetadata/v1/",
    ],
)
async def test_asset_download_blocks_direct_ssrf_targets(tmp_path: Path, blocked_url: str) -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, content=b"nope")

    res = await asset_download(
        blocked_url,
        dest_dir=tmp_path,
        transport=httpx.MockTransport(handler),
    )
    assert res["status"] == "error"
    assert res["code"] == "ssrf_blocked"
    assert called is False


@pytest.mark.asyncio
async def test_asset_download_blocks_ssrf_across_302_redirect_hop(tmp_path: Path) -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if request.url.host == "public.example.com":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, content=b"SECRET_METADATA")

    res = await asset_download(
        "https://public.example.com/redir",
        dest_dir=tmp_path,
        transport=httpx.MockTransport(handler),
    )
    assert res["status"] == "error"
    assert res["code"] == "ssrf_blocked"
    assert seen_urls == ["https://public.example.com/redir"]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_asset_download_flags_magic_byte_mime_mismatch_warning(tmp_path: Path) -> None:
    png_bytes = _fake_png_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "video/mp4", "content-length": str(len(png_bytes))},
            content=png_bytes,
        )

    res = await asset_download(
        "https://cdn.example.com/disguised_clip.mp4",
        dest_dir=tmp_path,
        transport=httpx.MockTransport(handler),
    )
    assert res["status"] == "success"
    assert res["detected_mime"] == "image/png"
    assert res["warning"] is not None
    assert "extension_mime_mismatch" in res["warning"]


@pytest.mark.asyncio
async def test_asset_download_missing_ytdlp_returns_typed_error_for_platform_and_html(tmp_path: Path) -> None:
    res_platform = await asset_download(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        dest_dir=tmp_path,
        ytdlp_loader=lambda: None,
    )
    assert res_platform["status"] == "error"
    assert res_platform["code"] == "missing_dependency"
    assert res_platform["dependency"] == "yt-dlp"

    def html_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=b"<!doctype html><html><body><p>Watch page</p></body></html>",
        )

    res_html = await asset_download(
        "https://cdn.example.com/landing",
        dest_dir=tmp_path,
        transport=httpx.MockTransport(html_handler),
        ytdlp_loader=lambda: None,
    )
    assert res_html["status"] == "error"
    assert res_html["code"] == "missing_dependency"
    assert res_html["dependency"] == "yt-dlp"


def test_asset_download_reachable_on_runtime_a_surface_and_rejected_when_unwired() -> None:
    surface_list = build_surface()
    surface_map = {spec.name: spec for spec in surface_list}
    assert "asset_download" in surface_map

    spec, parsed, err = validate_action(
        {"type": "asset_download", "url": "https://cdn.example.com/clip.mp4", "confirm": True},
        surface=surface_map,
    )
    assert err is None
    assert spec is not None and spec.name == "asset_download"
    assert parsed is not None

    unwired_map = {s.name: s for s in build_surface(enabled={"read_file"})}
    bad_spec, bad_parsed, bad_err = validate_action(
        {"type": "asset_download", "url": "https://cdn.example.com/clip.mp4", "confirm": True},
        surface=unwired_map,
    )
    assert bad_spec is None
    assert bad_parsed is None
    assert bad_err is not None
    assert "unknown action type" in bad_err
