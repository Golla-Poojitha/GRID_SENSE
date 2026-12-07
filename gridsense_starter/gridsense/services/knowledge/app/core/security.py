"""Bearer JWT authentication and role-based access control."""
from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core import config

VALID_ROLES = {"operator", "engineer", "planner", "admin"}
bearer = HTTPBearer(auto_error=False)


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
