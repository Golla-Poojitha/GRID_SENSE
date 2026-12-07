import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.core import config

bearer = HTTPBearer(auto_error=False)

def require_role(role: str):
    def check(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        if not config.JWT_SECRET:
            raise HTTPException(503, "auth not configured")
        if credentials is None:
            raise HTTPException(401, "Missing or invalid bearer token")
        try:
            claims = jwt.decode(credentials.credentials, config.JWT_SECRET, algorithms=["HS256"])
            if not claims.get("sub") or claims.get("role") not in {"operator","engineer","planner","admin"} or "exp" not in claims:
                raise ValueError("claims")
        except Exception:
            raise HTTPException(401, "Missing or invalid bearer token")
        if claims["role"] != role:
            raise HTTPException(403, "Role not allowed")
        return claims
    return check
