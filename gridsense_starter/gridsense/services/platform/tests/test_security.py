from __future__ import annotations

import json

import jwt
import pytest
from argon2 import PasswordHasher
from fastapi import HTTPException

from app.password_hash import hash_user_config
from app.security import authorize_path, configured_users, issue_token


def test_hash_migration_removes_plaintext_and_login_uses_argon2(monkeypatch: pytest.MonkeyPatch) -> None:
    plaintext_config = json.dumps({"operator": {"password": "test-password", "role": "operator"}})
    hashed_config = hash_user_config(plaintext_config)
    user = json.loads(hashed_config)["operator"]
    assert "password" not in user
    assert PasswordHasher().verify(user["password_hash"], "test-password")

    monkeypatch.setenv("PLATFORM_USERS_JSON", hashed_config)
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    token, role = issue_token("operator", "test-password")
    claims = jwt.decode(token, "x" * 40, algorithms=["HS256"])
    assert role == "operator"
    assert claims["sub"] == "operator"
    assert claims["role"] == "operator"


def test_plaintext_user_config_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLATFORM_USERS_JSON", '{"admin":{"password":"plain","role":"admin"}}')
    with pytest.raises(HTTPException) as exc:
        configured_users()
    assert exc.value.status_code == 503


@pytest.mark.parametrize(
    ("path", "role", "allowed"),
    [
        ("/api/v1/auth/me", "operator", True),
        ("/api/v1/forecast/F01", "planner", True),
        ("/api/v1/forecast/F01", "engineer", False),
        ("/api/v1/anomalies", "operator", True),
        ("/api/v1/anomalies", "planner", False),
        ("/api/v1/platform/models", "admin", True),
        ("/api/v1/platform/models", "operator", False),
    ],
)
def test_gateway_role_matrix(path: str, role: str, allowed: bool) -> None:
    user = {"username": "test-user", "role": role}
    if allowed:
        authorize_path(path, user)
    else:
        with pytest.raises(HTTPException) as exc:
            authorize_path(path, user)
        assert exc.value.status_code == 403
