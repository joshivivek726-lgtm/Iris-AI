import pytest
from fastapi.testclient import TestClient
from backend.app.main import app


def make_authed_client():
    c = TestClient(app)
    r = c.post("/api/register")
    assert r.status_code == 200, r.text
    c.headers.update({"Authorization": f"Bearer {r.json()['token']}"})
    return c


@pytest.fixture
def authed_client():
    return make_authed_client()
