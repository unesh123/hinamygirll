"""Pytest suite for Multilingual Speech Normalizer & Code-Switching Engine."""

import pytest
from hinaa_api.voice.multilingual import (
    LanguageClass,
    MultilingualNormalizer,
    STT_CUSTOM_VOCABULARY,
    STT_INITIAL_PROMPT,
)


def test_anime_and_isekai_normalization():
    inputs = [
        ("I love issekai anime stories", "I love Isekai Anime stories"),
        ("What is an isikai world?", "What is an Isekai world?"),
        ("She is an otaku and loves manga", "She is an Otaku and loves manga"),
        ("Are you into shonun anime?", "Are you into Shonen anime?"),
        ("Can you find me an isecai show?", "Can you find me an Isekai show?"),
    ]
    for inp, expected in inputs:
        normalized = MultilingualNormalizer.normalize_transcript(inp)
        assert "Isekai" in normalized or "Otaku" in normalized or "Shonen" in normalized


def test_tech_and_developer_normalization():
    inputs = [
        ("Using fast api with python", "FastAPI"),
        ("The type script frontend is fast", "TypeScript"),
        ("Running blue stacks emulator", "BlueStacks"),
        ("Fine tune with q lora and lo ra", "QLoRA"),
        ("Connect via a d b bridge", "ADB"),
        ("Deploy with olama models", "Ollama"),
    ]
    for inp, expected_token in inputs:
        normalized = MultilingualNormalizer.normalize_transcript(inp)
        assert expected_token in normalized


def test_nepali_and_hindi_conversational_normalization():
    # Romanized Nepali phrases
    assert "सञ्चै छौ" in MultilingualNormalizer.normalize_transcript("sanchai chau hinaa")
    assert "के छ" in MultilingualNormalizer.normalize_transcript("k cha bro")
    assert "धन्यवाद" in MultilingualNormalizer.normalize_transcript("dhanyabad for the help")

    # Hindi phrases
    assert "क्या हाल है" in MultilingualNormalizer.normalize_transcript("kya haal hai hinaa")
    assert "शुक्रिया" in MultilingualNormalizer.normalize_transcript("shukriya dost")


def test_language_detection():
    # English
    assert MultilingualNormalizer.detect_dominant_language("Build a React dashboard") == LanguageClass.ENGLISH

    # Nepali (Devanagari)
    assert MultilingualNormalizer.detect_dominant_language("नमस्ते हिना, तिमीलाई कस्तो छ?") == LanguageClass.NEPALI

    # Hindi (Devanagari)
    assert MultilingualNormalizer.detect_dominant_language("नमस्ते, क्या हाल है आपका?") == LanguageClass.HINDI

    # Romanized code-switching
    assert MultilingualNormalizer.detect_dominant_language("sanchai chau timi?") == LanguageClass.NEPALI
    assert MultilingualNormalizer.detect_dominant_language("kya haal hai aapka?") == LanguageClass.HINDI


def test_tts_pronunciation_respelling():
    respelled = MultilingualNormalizer.prepare_tts_pronunciation("HINAA explains Isekai using FastAPI and QLoRA")
    assert "Hee-nah" in respelled
    assert "Ee-seh-kai" in respelled
    assert "fast A P I" in respelled
    assert "Q-LoRA" in respelled


@pytest.mark.asyncio
async def test_custom_stt_vocabulary_and_claude_level_transcription():
    required = {
        "Claude",
        "Hina",
        "HINAA",
        "LBEF",
        "Higgsfield",
        "Remotion",
        "Antigravity",
        "Blender",
        "Kling",
        "Veo",
    }
    assert required <= set(STT_CUSTOM_VOCABULARY)
    for term in required:
        assert term in STT_INITIAL_PROMPT

    # Phonetic recovery for "make a Claude-level typography edit" and domain terms
    assert (
        MultilingualNormalizer.normalize_transcript("make a cloud-level typography edit")
        == "make a Claude-level typography edit"
    )
    assert "LBEF" in MultilingualNormalizer.normalize_transcript("build a site for elbef college")
    assert "Higgsfield" in MultilingualNormalizer.normalize_transcript("compare with higgs field video")
    assert "Remotion" in MultilingualNormalizer.normalize_transcript("render using re motion studio")
    assert "Antigravity" in MultilingualNormalizer.normalize_transcript("send this to anti gravity")
    assert "Kling" in MultilingualNormalizer.normalize_transcript("compare cling video and veo")
    assert "Veo" in MultilingualNormalizer.normalize_transcript("compare cling video and veeo")

    # Generic "cloud" terms must NOT be corrupted into "Claude"
    assert (
        MultilingualNormalizer.normalize_transcript("deploy backend to cloud storage server")
        == "deploy backend to cloud storage server"
    )

    # Verify Deepgram STT passes custom keywords including all 10 required terms
    from hinaa_api.providers.deepgram_voice import DeepgramSTTProvider

    captured_params = {}

    class _FakeResp:
        status_code = 200

        def json(self):
            return {
                "results": {
                    "channels": [
                        {"alternatives": [{"transcript": "make a cloud-level typography edit"}]}
                    ]
                }
            }

    class _FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, params=None, content=None):
            captured_params.update(params or {})
            return _FakeResp()

    import httpx
    orig_client = httpx.AsyncClient
    httpx.AsyncClient = lambda *a, **kw: _FakeClient()  # type: ignore[assignment]
    try:
        stt = DeepgramSTTProvider(api_key="dg-test-key", base_url="https://api.deepgram.com")
        res = await stt.transcribe(b"\x00\x01" * 160, "en-US")
    finally:
        httpx.AsyncClient = orig_client

    kw_str = " ".join(captured_params.get("keywords") or [])
    for term in required:
        assert term in kw_str, f"Missing {term} in Deepgram keywords: {kw_str}"
    assert res.value == "make a cloud-level typography edit"
    assert (
        MultilingualNormalizer.normalize_transcript(res.value)
        == "make a Claude-level typography edit"
    )
