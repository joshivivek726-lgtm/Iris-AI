from fastapi.testclient import TestClient

from backend.app.main import app

Q = {"message": "what is todays date"}


def _user(client):
    return {"Authorization": "Bearer " + client.post("/api/register").json()["token"]}


def test_stale_conversation_is_404_then_fresh_chat_works():
    client = TestClient(app, raise_server_exceptions=False)
    a, b = _user(client), _user(client)

    first = client.post("/api/chat", headers=a, json=Q)
    assert first.status_code == 200
    conv = first.json()["conversation_id"]

    # B reusing A's conversation id is rejected (what the UI hit after re-registering)
    stale = client.post("/api/chat", headers=b, json={**Q, "conversation_id": conv})
    assert stale.status_code == 404

    # the UI's recovery path: retry without the id
    fresh = client.post("/api/chat", headers=b, json=Q)
    assert fresh.status_code == 200
    assert fresh.json()["conversation_id"] != conv
