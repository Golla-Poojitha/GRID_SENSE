"""Environment-backed demo login and role-based JWT authorization."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Callable

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

ROLES = {"operator", "engineer", "planner", "admin"}
TOKEN_TTL_SECONDS = 3600
bearer = HTTPBearer(auto_error=False)
password_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=2)


def _http_error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def configured_users() -> dict[str, dict[str, str]]:
    raw = os.getenv("PLATFORM_USERS_JSON", "")
    if not raw.strip():
        raise _http_error(503, "auth_not_configured", "Platform login is not configured")
    try:
        users = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise _http_error(503, "auth_not_configured", "Platform login configuration is invalid") from exc
    if not isinstance(users, dict) or not users:
        raise _http_error(503, "auth_not_configured", "Platform login configuration is invalid")
    for username, entry in users.items():
        password_hash = entry.get("password_hash") if isinstance(entry, dict) else None
        if (not isinstance(password_hash, str) or not password_hash.startswith("$argon2id$")
                or entry.get("role") not in ROLES):
            raise _http_error(503, "auth_not_configured", f"Invalid login entry for {username}")
    return users


def issue_token(username: str, password: str) -> tuple[str, str]:
    users = configured_users()
    entry = users.get(username)
    valid_password = False
    if entry is not None:
        try:
            valid_password = password_hasher.verify(entry["password_hash"], password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            valid_password = False
    if not valid_password:
        raise _http_error(401, "invalid_credentials", "Username or password is incorrect")
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        raise _http_error(503, "auth_not_configured", "JWT signing secret is not configured")
    role = entry["role"]
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=TOKEN_TTL_SECONDS)
    token = jwt.encode({"sub": username, "role": role, "exp": expires_at}, secret, algorithm="HS256")
    return token, role


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict[str, str]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _http_error(401, "unauthorized", "A Bearer token is required")
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        raise _http_error(503, "auth_not_configured", "JWT signing secret is not configured")
    try:
        claims = jwt.decode(credentials.credentials, secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise _http_error(401, "unauthorized", "Bearer token is invalid or expired") from exc
    username, role = claims.get("sub"), claims.get("role")
    if not isinstance(username, str) or role not in ROLES:
        raise _http_error(401, "unauthorized", "Bearer token has invalid claims")
    return {"username": username, "role": role}


def require_role(*allowed: str) -> Callable:
    def dependency(user: dict[str, str] = Depends(current_user)) -> dict[str, str]:
        if user["role"] not in allowed:
            raise _http_error(403, "forbidden", "Your role cannot access this resource")
        return user
    return dependency


require_admin = require_role("admin")


def authorize_path(path: str, user: dict[str, str]) -> None:
    """Apply the same service roles at the local gateway as at each API."""
    route = path.split("?", 1)[0]
    if route == "/api/v1/auth/login":
        return
    if route == "/api/v1/auth/me":
        return
    if route.startswith("/api/v1/platform/"):
        allowed = {"admin"}
    elif route.startswith("/api/v1/forecast/"):
        allowed = {"operator", "planner"}
    elif route.startswith("/api/v1/anomalies"):
        allowed = {"operator"}
    else:
        raise _http_error(403, "forbidden", "This API route is not available through the gateway")
    if user["role"] not in allowed:
        raise _http_error(403, "forbidden", "Your role cannot access this resource")
