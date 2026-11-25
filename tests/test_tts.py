from unittest.mock import patch
from app import config


def test_get_voices_endpoint(client):
    """Test /api/voices returns configured voice packs."""
    res = client.get("/api/voices")
    assert res.status_code == 200
    data = res.json()
    assert "voices" in data
    assert len(data["voices"]) >= 5
    assert any(v["name"] == "Dr. Sarah" for v in data["voices"])
    assert any(v["name"] == "Dr. Brian" for v in data["voices"])


def test_tts_without_text(client):
    """Test /api/tts fails if text is empty."""
    res = client.post("/api/tts", json={"text": ""})
    assert res.status_code == 422


def test_tts_with_mock_elevenlabs(client):
    """Test /api/tts returns mpeg audio when ElevenLabs responds successfully."""
    mock_audio_content = b"ID3\x03\x00\x00\x00\x00\x00\x00MPEG_AUDIO_STREAM_TEST"

    class MockResponse:
        status_code = 200
        content = mock_audio_content
        text = ""

    with patch("httpx.post", return_value=MockResponse()):
        with patch.object(config, "ELEVENLABS_API_KEY", "mock_key_123"):
            res = client.post("/api/tts", json={"text": "Hello, how can I help you?", "voice_id": "EXAVITQu4vr4xnSDxMaL"})
            assert res.status_code == 200
            assert res.headers["content-type"] == "audio/mpeg"
            assert res.content == mock_audio_content
