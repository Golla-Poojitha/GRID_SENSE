"""JWT check (HS256, shared JWT_SECRET) + role check. Claims used: sub, role, exp."""
from dataclasses import dataclass

import jwt
from fastapi import Depends, Request

from app.core import config
from app.core.errors import ApiError


@dataclass
class User:
    sub: str
    role: str
    token: str            # the raw token, forwarded to other services by the tools


def current_user(request: Request) -> User:
    if not config.JWT_SECRET:
        raise ApiError(503, "auth_not_configured", "JWT_SECRET is not set")
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        raise ApiError(401, "unauthorized", "missing bearer token")
    token = header[7:].strip()
    try:
        claims = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"], options={"require": ["sub", "exp"]})
    except jwt.ExpiredSignatureError:
        raise ApiError(401, "token_expired", "token has expired")
    except jwt.PyJWTError:
        raise ApiError(401, "unauthorized", "invalid token")
    return User(sub=str(claims["sub"]), role=str(claims.get("role", "")), token=token)


def require_role(*roles: str):
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "forbidden", f"role '{user.role}' is not allowed here")
        return user
    return checker
