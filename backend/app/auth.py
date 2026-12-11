"""Per-user bearer tokens. The server decides who the caller is, never the request body."""
import hashlib
import secrets
import threading
import uuid
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse

from backend.app.database import get_database

router = APIRouter(prefix="/api", tags=["auth"])
_lock = threading.Lock()
MAX_TOKEN_CHARS = 200


def _conn():
    return get_database().connection


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _ensure_table(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS api_tokens ("
        "token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, "
        "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.commit()


def create_user(conn):
    """Return (user_id, token). Only the token's hash is stored."""
    user_id = "user_" + uuid.uuid4().hex[:12]
    token = "iris_" + secrets.token_urlsafe(32)
    with _lock:
        _ensure_table(conn)
        conn.execute("INSERT INTO api_tokens (token_hash, user_id) VALUES (?, ?)", (_hash(token), user_id))
        conn.commit()
    return user_id, token


def lookup_user(conn, token: str) -> Optional[str]:
    with _lock:
        _ensure_table(conn)
        row = conn.execute("SELECT user_id FROM api_tokens WHERE token_hash = ?", (_hash(token),)).fetchone()
    return row[0] if row else None


def current_user(authorization: Optional[str] = Header(default=None)) -> str:
    """FastAPI dependency: the authenticated user_id, or 401."""
    fail = HTTPException(status_code=401, detail="Missing or invalid token", headers={"WWW-Authenticate": "Bearer"})
    if not authorization:
        raise fail
    scheme, _, token = authorization.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token or len(token) > MAX_TOKEN_CHARS:
        raise fail
    user_id = lookup_user(_conn(), token)
    if not user_id:
        raise fail
    return user_id


@router.post("/register")
def register():
    user_id, token = create_user(_conn())
    return JSONResponse({"user_id": user_id, "token": token}, headers={"Cache-Control": "no-store"})
