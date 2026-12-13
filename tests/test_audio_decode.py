import shutil

import pytest

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")

GARBAGE = b"this is not audio at all " * 20


@pytest.mark.parametrize("path", ["/api/transcribe", "/api/voice-chat"])
def test_corrupt_audio_is_a_400_not_a_500(authed_client, path):
    r = authed_client.post(path, files={"file": ("bad.m4a", GARBAGE, "audio/mp4")})
    assert r.status_code == 400
    body = r.text.lower()
    assert "could not read that audio file" in body
    assert "ffmpeg" not in body
    assert "/var/" not in body and "tmp" not in body  # no temp path leaked
