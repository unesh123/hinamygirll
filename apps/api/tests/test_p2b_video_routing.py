"""Video asks reach Hina's own keyless renderer, and her prompt says she has it."""

from hinaa_api.tools.intent_gate import sanction_tools


ASKS = [
    "Can you make a high-level, advanced MP4 video, kind of like motion graphics?",
    "make a 10 second reel about Nepal with voice and music",
    "create a promo video for my app",
    "make an instagram video with sound",
    "build a motion graphics intro",
]


def test_video_asks_are_routed_to_render_html_video():
    for ask in ASKS:
        allowed = set(sanction_tools(ask).allowed)
        assert "render_html_video" in allowed, ask
        assert "make_video" in allowed, ask
        assert "compose_music" in allowed, ask
        assert "create_motion_video" not in allowed, ask


def test_plain_talk_about_videos_does_not_start_a_render():
    for text in ("what is a reel", "I watched a video yesterday", "play some lofi videos"):
        assert "render_html_video" not in set(sanction_tools(text).allowed), text


def test_prompt_no_longer_claims_video_is_disabled():
    from hinaa_api.prompts import safety
    text = "\n".join(str(v) for v in vars(safety).values() if isinstance(v, str))
    assert "strictly disabled across HINAA OS" not in text
    assert "render_html_video" in text


def test_capability_line_names_the_keyless_renderer():
    from types import SimpleNamespace
    from hinaa_api.capabilities import video_provider_status
    s = SimpleNamespace(fal_configured=False, hf_configured=False)
    line = video_provider_status(s)
    assert "render_html_video" in line and "no key" in line
