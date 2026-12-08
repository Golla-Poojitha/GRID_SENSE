"""Uniform error envelope {code, message, request_id} for all HTTP & validation failures."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


def error_body(request: Request, code: str, message: str) -> dict[str, str]:
    """Build the contract-mandated error payload."""
    return {
        "code": code,
        "message": message,
        "request_id": getattr(request.state, "request_id", ""),
    }


async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Format explicit HTTPExceptions into the uniform error envelope."""
    code = {
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        422: "validation_error",
        503: "service_not_ready",
    }.get(exc.status_code, "http_error")
    msg = exc.detail if isinstance(exc.detail, str) else "Request failed"
    return JSONResponse(
        error_body(request, code, msg),
        status_code=exc.status_code,
        headers=exc.headers,
    )


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Format Pydantic/FastAPI request validation failures cleanly without leaking internals."""
    return JSONResponse(
        error_body(request, "validation_error", "Request validation failed"),
        status_code=422,
    )


async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler preventing stack trace leakage."""
    return JSONResponse(
        error_body(request, "internal_error", "An unexpected service error occurred"),
        status_code=500,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Register all exception handlers on the FastAPI app."""
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(Exception, unexpected_error)
