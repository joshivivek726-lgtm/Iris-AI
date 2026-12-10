import time

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.guards import GuardMiddleware

GOOD = "http://localhost:8000"


def make(limit=3, window=60.0):
    app = FastAPI()
    app.add_middleware(GuardMiddleware, allowed_origins=[GOOD], limit_per_minute=limit, window_seconds=window)

    @app.post("/api/chat")
    def chat():
        return {"ok": True}

    @app.post("/api/other")
    def other():
        return {"ok": True}

    @app.get("/api/chat")
    def read():
        return {"ok": True}

    return TestClient(app)


def test_foreign_origin_blocked_on_post():
    assert make().post("/api/other", headers={"Origin": "https://evil.example"}).status_code == 403


def test_null_origin_blocked():
    assert make().post("/api/other", headers={"Origin": "null"}).status_code == 403


def test_allowed_origin_and_no_origin_pass():
    c = make()
    assert c.post("/api/other", headers={"Origin": GOOD}).status_code == 200
    assert c.post("/api/other").status_code == 200


def test_get_not_blocked_by_origin_check():
    assert make().get("/api/chat", headers={"Origin": "https://evil.example"}).status_code == 200


def test_rate_limit_returns_429_with_retry_after():
    c = make(limit=3)
    assert [c.post("/api/chat").status_code for _ in range(3)] == [200, 200, 200]
    r = c.post("/api/chat")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1


def test_unlimited_paths_are_not_counted():
    c = make(limit=2)
    for _ in range(5):
        assert c.post("/api/other").status_code == 200


def test_limit_resets_after_window():
    c = make(limit=1, window=0.2)
    assert c.post("/api/chat").status_code == 200
    assert c.post("/api/chat").status_code == 429
    time.sleep(0.3)
    assert c.post("/api/chat").status_code == 200


def test_limit_zero_disables():
    c = make(limit=0)
    for _ in range(10):
        assert c.post("/api/chat").status_code == 200
