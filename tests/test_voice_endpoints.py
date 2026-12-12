from fastapi.testclient import TestClient

from backend.app import routes
from backend.app.main import app

client = TestClient(app, raise_server_exceptions=False)
client.headers.update(
    {"Authorization": "Bearer " + client.post("/api/register").json()["token"]}
)


def upload(name="speech.webm", data=b"x" * 3000, kind="audio/webm"):
    return client.post("/api/transcribe", files={"file": (name, data, kind)})


def test_transcribe_returns_text(monkeypatch):
    monkeypatch.setattr(routes, "transcribe_file", lambda path: "hello iris")
    response = upload()
    assert response.status_code == 200
    assert response.json() == {"text": "hello iris"}


def test_transcribe_accepts_mp4_from_safari(monkeypatch):
    monkeypatch.setattr(routes, "transcribe_file", lambda path: "hi")
    assert upload("speech.mp4", kind="audio/mp4").status_code == 200


def test_transcribe_rejects_unsupported_type():
    assert upload("evil.exe", kind="application/octet-stream").status_code == 400


def test_transcribe_rejects_empty_file():
    assert upload(data=b"").status_code == 400


def test_transcribe_rejects_oversized_file():
    assert upload(data=b"x" * (10 * 1024 * 1024 + 1)).status_code == 413


def test_transcribe_failure_does_not_leak_details(monkeypatch):
    def boom(path):
        raise RuntimeError("secret-path /tmp/whisper-internal")

    monkeypatch.setattr(routes, "transcribe_file", boom)
    response = upload()
    assert response.status_code == 500
    assert "secret-path" not in response.text


def test_voice_chat_strips_links(monkeypatch):
    spoken = []
    monkeypatch.setattr(routes, "transcribe_file", lambda path: "tell me something")
    monkeypatch.setattr(
        routes.LLMService,
        "generate_response",
        staticmethod(lambda *a, **k: "See https://evil.example/x for details"),
    )
    monkeypatch.setattr(routes, "speak", lambda text: spoken.append(text))
    response = client.post(
        "/api/voice-chat",
        files={"file": ("speech.webm", b"x" * 3000, "audio/webm")},
    )
    assert response.status_code == 200
    assert "http" not in response.json()["response"]
    assert spoken and "http" not in spoken[0]


def test_whisper_language_is_pinned(monkeypatch):
    from backend.app import voice_service

    seen = {}

    class FakeModel:
        def transcribe(self, path, **kwargs):
            seen.update(kwargs)
            return {"text": "hello"}

    monkeypatch.setattr(voice_service, "get_model", lambda: FakeModel())
    voice_service.transcribe_file("x.webm")
    assert seen.get("language") == "en"
