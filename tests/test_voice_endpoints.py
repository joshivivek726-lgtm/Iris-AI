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
