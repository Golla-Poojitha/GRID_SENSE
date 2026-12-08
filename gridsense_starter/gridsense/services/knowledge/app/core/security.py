"""Bearer JWT authentication and role-based access control."""
from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core import config

VALID_ROLES = {"operator", "engineer", "planner", "admin"}
DEFAULT_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "engineer": {"knowledge:ask", "knowledge:read"},
    "operator": {"knowledge:ask", "forecast:read", "anomaly:read", "operations:use", "operations:approve"},
    "planner": {"knowledge:ask", "forecast:read"},
    "admin": {
        "knowledge:ask",
        "knowledge:read",
        "forecast:read",
        "anomaly:read",
        "operations:use",
        "operations:approve",
        "rawdata:manage",
    },
}
bearer = HTTPBearer(auto_error=False)


def effective_permissions(claims: dict) -> set[str]:
    """Return explicit JWT permissions when present, or role defaults for standard {sub, role, exp} JWTs."""
    explicit = claims.get("permissions")
    if isinstance(explicit, list):
        return {str(p) for p in explicit}
    return set(DEFAULT_ROLE_PERMISSIONS.get(str(claims.get("role", "")), set()))


def require_role(*allowed_roles: str):
    """Return a FastAPI dependency enforcing HS256 JWT and one of allowed_roles."""
    allowed = set(allowed_roles)

    def check(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
        if not config.JWT_SECRET:
            raise HTTPException(status_code=503, detail="auth not configured")
        if credentials is None:
            raise HTTPException(status_code=401, detail="Missing or invalid bearer token")
        try:
            claims = jwt.decode(
                credentials.credentials,
                config.JWT_SECRET,
                algorithms=["HS256"],
            )
            if (
                not claims.get("sub")
                or claims.get("role") not in VALID_ROLES
                or "exp" not in claims
            ):
                raise ValueError("invalid claims")
        except Exception:
            raise HTTPException(status_code=401, detail="Missing or invalid bearer token")

        if allowed and claims["role"] not in allowed:
            raise HTTPException(status_code=403, detail="Role not allowed")
        return claims

    return check
