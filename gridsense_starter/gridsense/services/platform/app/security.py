"""JWT identity, permission checks, and gateway authorization."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import jwt
from argon2 import PasswordHasher
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

ROLES = {"operator", "engineer", "planner", "admin"}
BASE_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {
        "platform:admin", "users:manage", "roles:manage", "forecast:read", "anomaly:read",
        "anomaly:feedback", "operations:use", "operations:approve", "knowledge:ask",
        "knowledge:read", "knowledge:manage", "rawdata:manage",
    },
    "operator": {
        "forecast:read", "anomaly:read", "anomaly:feedback", "operations:use", "operations:approve",
        "knowledge:ask",
    },
    "planner": {"forecast:read", "knowledge:ask"},
    "engineer": {"knowledge:ask", "knowledge:read"},
}
ALLOWED_PERMISSIONS = set().union(*BASE_ROLE_PERMISSIONS.values())
TOKEN_TTL_SECONDS = 3600
DOWNSTREAM_TTL_SECONDS = 300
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


def issue_token(username: str, password: str, account_lookup=None) -> tuple[str, str, str]:
    """Verify a persistent account and issue a JWT carrying its role permissions."""
    if account_lookup is None:
        from app.identity import login_record, verify_password
        account = login_record(username)
        verified = bool(account and verify_password(account[0], password))
    else:
        account = account_lookup(username)
        try:
            verified = bool(account and password_hasher.verify(account[0], password))
        except Exception:
            verified = False
    if not verified or account is None:
        raise _http_error(401, "invalid_credentials", "Username or password is incorrect")
    _password_hash, role_name, base_role, permissions = account
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        raise _http_error(503, "auth_not_configured", "JWT signing secret is not configured")
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=TOKEN_TTL_SECONDS)
    claims = {
        "sub": username,
        "role": base_role,
        "role_name": role_name,
        "permissions": sorted(permissions),
        "exp": expires_at,
    }
    return jwt.encode(claims, secret, algorithm="HS256"), base_role, role_name


def issue_downstream_token(user: dict[str, Any], service_role: str) -> str:
    """Mint a short-lived service-compatible token after gateway permission checks."""
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        raise _http_error(503, "auth_not_configured", "JWT signing secret is not configured")
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=DOWNSTREAM_TTL_SECONDS)
    claims = {
        "sub": user["username"],
        "role": service_role,
        "role_name": user.get("role_name", service_role),
        "permissions": user.get("permissions", sorted(BASE_ROLE_PERMISSIONS.get(service_role, set()))),
        "exp": expires_at,
        "gateway": True,
    }
    return jwt.encode(claims, secret, algorithm="HS256")


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict[str, Any]:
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
    role_name = claims.get("role_name", role)
    permissions = claims.get("permissions", sorted(BASE_ROLE_PERMISSIONS.get(role, set())))
    if (not isinstance(username, str) or role not in ROLES or not isinstance(role_name, str)
            or not isinstance(permissions, list) or any(p not in ALLOWED_PERMISSIONS for p in permissions)):
        raise _http_error(401, "unauthorized", "Bearer token has invalid claims")
    return {"username": username, "role": role, "role_name": role_name, "permissions": permissions}


def require_permission(*required: str) -> Callable:
    def dependency(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
        if not set(required).issubset(set(user["permissions"])):
            raise _http_error(403, "forbidden", "Your role cannot access this resource")
        return user
    return dependency


def require_role(*allowed: str) -> Callable:
    def dependency(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
        if user["role"] not in allowed:
            raise _http_error(403, "forbidden", "Your role cannot access this resource")
        return user
    return dependency


require_admin = require_permission("platform:admin")


def authorize_path(path: str, user: dict[str, Any], method: str = "GET") -> str | None:
    """Check caller permissions and return the downstream-compatible service role."""
    route = path.split("?", 1)[0]
    service_role = None
    if route in {"/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/auth/me"}:
        return None
    if route.startswith("/api/v1/platform/roles"):
        required = "roles:manage"
    elif route.startswith("/api/v1/platform/users"):
        required = "users:manage"
    elif route.startswith("/api/v1/platform/datasets"):
        required = "rawdata:manage"
    elif route.startswith("/api/v1/platform/"):
        required = "platform:admin"
    elif route.startswith("/api/v1/forecast/"):
        required = "forecast:read"
        service_role = "operator"
    elif route.startswith("/api/v1/anomalies"):
        required = "anomaly:feedback" if method.upper() == "POST" and route.endswith("/feedback") else "anomaly:read"
        service_role = "operator"
    elif route in {"/api/v1/triage", "/api/v1/briefing", "/api/v1/tickets"} or route.startswith(("/api/v1/runs", "/api/v1/complaints")):
        required = "operations:approve" if route.endswith("/approve") else "operations:use"
        service_role = "operator"
    elif route == "/api/v1/chat":
        permissions = set(user.get("permissions", BASE_ROLE_PERMISSIONS.get(user.get("role"), set())))
        chat_permissions = {"knowledge:ask", "knowledge:read", "forecast:read", "anomaly:read", "operations:use", "rawdata:manage"}
        if not permissions.intersection(chat_permissions):
            raise _http_error(403, "forbidden", "Your role has no Agentic chat access")
        return user["role"]
    elif route == "/api/v1/chat/events" or route.startswith("/api/v1/chat/history"):
        permissions = set(user.get("permissions", BASE_ROLE_PERMISSIONS.get(user.get("role"), set())))
        chat_permissions = {"knowledge:ask", "knowledge:read", "forecast:read", "anomaly:read", "operations:use", "rawdata:manage"}
        if not permissions.intersection(chat_permissions):
            raise _http_error(403, "forbidden", "Your role has no assistant chat history")
        return user["role"]
    elif route == "/api/v1/skills":
        permissions = set(user.get("permissions", BASE_ROLE_PERMISSIONS.get(user.get("role"), set())))
        skill_permissions = {"knowledge:ask", "knowledge:read", "forecast:read", "anomaly:read", "operations:use", "rawdata:manage"}
        if not permissions.intersection(skill_permissions):
            raise _http_error(403, "forbidden", "Your role has no assistant skills")
        return user["role"]
    elif route == "/api/v1/reports/models":
        required = {"forecast:read", "anomaly:read"}
        service_role = "operator"
    elif route.startswith("/api/v1/ask"):
        required = "knowledge:ask"
        service_role = user["role"]
    elif route.startswith("/api/v1/documents"):
        if method.upper() == "POST":
            required, service_role = "knowledge:manage", "admin"
        else:
            required = "knowledge:read"
            service_role = "admin" if user.get("role") == "admin" else "engineer"
    else:
        raise _http_error(403, "forbidden", "This API route is not available through the gateway")
    permissions = set(user.get("permissions", BASE_ROLE_PERMISSIONS.get(user.get("role"), set())))
    missing_permission = (
        not required.issubset(permissions)
        if isinstance(required, set)
        else required not in permissions
    )
    if missing_permission:
        raise _http_error(403, "forbidden", "Your role cannot access this resource")
    return service_role
