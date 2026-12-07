"""Middleware to accept or generate X-Request-ID and echo it on every response."""
from uuid import uuid4
from starlette.middleware.base import BaseHTTPMiddleware


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Propagate incoming X-Request-ID or assign a fresh UUIDv4."""

    async def dispatch(self, request, call_next):
        request.state.request_id = request.headers.get("X-Request-ID") or str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response
