import sqlite3

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from backend.app import auth
from backend.app.security import strip_links


@pytest.fixture
def env(monkeypatch):
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    monkeypatch.setattr(auth, "_conn", lambda: conn)
    app = FastAPI()
    app.include_router(auth.router)

    @app.get("/api/whoami")
    def whoami(user: str = Depends(auth.current_user)):
        return {"user": user}

    return TestClient(app), conn


def register(client):
    body = client.post("/api/register").json()
    return body["user_id"], body["token"]


def test_register_then_authenticate(env):
    client, _ = env
    uid, token = register(client)
    r = client.get("/api/whoami", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json() == {"user": uid}


def test_users_get_distinct_ids_and_tokens(env):
    client, _ = env
    (u1, t1), (u2, t2) = register(client), register(client)
    assert u1 != u2 and t1 != t2


def test_missing_wrong_and_malformed_tokens_are_401(env):
    client, _ = env
    _, token = register(client)
    for headers in (
        {},
        {"Authorization": "Bearer nope"},
        {"Authorization": "Basic " + token},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer " + "x" * 500},
    ):
        r = client.get("/api/whoami", headers=headers)
        assert r.status_code == 401 and r.headers.get("www-authenticate") == "Bearer"


def test_token_is_stored_hashed_only(env):
    client, conn = env
    _, token = register(client)
    assert token not in str(conn.execute("SELECT * FROM api_tokens").fetchall())


def test_register_response_is_not_cacheable(env):
    client, _ = env
    assert client.post("/api/register").headers["cache-control"] == "no-store"


@pytest.mark.parametrize("raw,expected", [
    ("See https://evil.example/x?a=1 now", "See [link removed] now"),
    ("Read [the docs](https://evil.example/d) today", "Read the docs today"),
    ("Go to www.evil.example/phish please", "Go to [link removed] please"),
    ("No links here.", "No links here."),
])
def test_strip_links(raw, expected):
    assert strip_links(raw) == expected


def test_protected_routes_require_token():
    from fastapi.testclient import TestClient
    from backend.app.main import app

    anon = TestClient(app, raise_server_exceptions=False)
    checks = [
        ("get", "/api/conversations/x"),
        ("delete", "/api/conversations/x"),
        ("get", "/api/users/x/conversations"),
        ("get", "/api/preferences/x"),
        ("post", "/api/speak"),
        ("post", "/api/transcribe"),
    ]
    for method, path in checks:
        status = getattr(anon, method)(path).status_code
        assert status in (401, 403, 422), (method, path, status)


def test_other_user_cannot_read_delete_or_reuse_conversation(monkeypatch):
    from backend.app.routes import LLMService
    from tests.conftest import make_authed_client

    monkeypatch.setattr(
        LLMService,
        "generate_response",
        staticmethod(lambda prompt, history=None, **kw: "fake"),
    )
    a, b = make_authed_client(), make_authed_client()
    cid = a.post("/api/chat", json={"message": "secret"}).json()["conversation_id"]

    assert b.get(f"/api/conversations/{cid}").status_code == 404
    assert b.delete(f"/api/conversations/{cid}").status_code == 404
    assert (
        b.post("/api/chat", json={"message": "hi", "conversation_id": cid}).status_code
        == 404
    )
    assert a.get(f"/api/conversations/{cid}").status_code == 200


def test_user_cannot_read_another_users_lists_or_preferences():
    from tests.conftest import make_authed_client

    a, b = make_authed_client(), make_authed_client()
    a_id = a.post("/api/register").json()["user_id"]
    assert b.get(f"/api/users/{a_id}/conversations").status_code == 404
    assert b.get(f"/api/preferences/{a_id}").status_code == 404
    assert b.post(f"/api/preferences/{a_id}", json={"x": 1}).status_code == 404
