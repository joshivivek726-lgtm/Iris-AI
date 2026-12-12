import os
import tempfile

# Must run before anything imports backend.app (config reads this at import time).
# An exported variable wins over .env, so tests never touch the real ./iris.db.
_TMP_DIR = tempfile.mkdtemp(prefix="iris_test_")
os.environ["DATABASE_PATH"] = os.path.join(_TMP_DIR, "test_iris.db")

import pytest
from fastapi.testclient import TestClient
from backend.app import database
from backend.app.main import app


@pytest.fixture(scope="session", autouse=True)
def _temp_db():
    # Safety net: if the app lifespan does not run, get_database() would
    # otherwise fall back to ./iris.db.
    database.init_database(os.environ["DATABASE_PATH"])
    yield


def make_authed_client():
    c = TestClient(app)
    r = c.post("/api/register")
    assert r.status_code == 200, r.text
    c.headers.update({"Authorization": f"Bearer {r.json()['token']}"})
    return c


@pytest.fixture
def authed_client():
    return make_authed_client()
