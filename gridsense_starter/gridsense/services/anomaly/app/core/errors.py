from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

def error_body(request, code, message):
    return {"code": code, "message": message, "request_id": getattr(request.state, "request_id", "")}

async def http_error(request: Request, exc: StarletteHTTPException):
    code = {401:"unauthorized",403:"forbidden",404:"not_found",503:"service_not_ready"}.get(exc.status_code,"http_error")
    msg = exc.detail if isinstance(exc.detail, str) else "Request failed"
    return JSONResponse(error_body(request, code, msg), status_code=exc.status_code, headers=exc.headers)

async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(error_body(request, "validation_error", "Request validation failed"), status_code=422)

async def unexpected_error(request: Request, exc: Exception):
    return JSONResponse(error_body(request, "internal_error", "An unexpected service error occurred"), status_code=500)
