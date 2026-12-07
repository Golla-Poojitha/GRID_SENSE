"""Contract-compatible Platform API stubs with JWT role authorization."""

from __future__ import annotations

import os
import json
import logging
import time
import uuid
from pathlib import Path

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from app.schemas import (
    DriftResponse,
    LoginRequest,
    ModelItem,
    ModelListResponse,
    PipelineRun,
    PipelineStatusResponse,
    TokenResponse,
    UserResponse,
)
from app.security import (
    TOKEN_TTL_SECONDS,
    authorize_path,
    current_user,
    issue_token,
    require_admin,
)

API_VERSION = "0.1.0-stub"
MODEL_DIR = Path(os.getenv("MODEL_DIR", "/models"))
app = FastAPI(title="GridSense Platform API", version=API_VERSION)
logger = logging.getLogger("gridsense.platform")
REQUESTS = Counter(
    "gridsense_http_requests_total", "HTTP requests served by GridSense Platform API",
    ("method", "route", "status"),
)
REQUEST_DURATION = Histogram(
    "gridsense_http_request_duration_seconds", "Platform API request duration",
    ("method", "route"),
)


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request.state.request_id = request_id
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
    finally:
        elapsed = time.perf_counter() - started
        route = getattr(request.scope.get("route"), "path", None) or "__unmatched__"
        if request.url.path != "/metrics":
            REQUESTS.labels(request.method, route, str(status_code)).inc()
            REQUEST_DURATION.labels(request.method, route).observe(elapsed)
        logger.info(json.dumps({
            "event": "http_request", "request_id": request_id, "method": request.method,
            "path": request.url.path, "status": status_code, "duration_ms": round(elapsed * 1000, 3),
        }, separators=(",", ":")))
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(HTTPException)
async def http_error_response(request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "request_error", "message": str(exc.detail)}
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": detail["code"], "message": detail["message"],
                 "request_id": getattr(request.state, "request_id", "")},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_response(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"code": "validation_error", "message": "Request validation failed",
                 "request_id": getattr(request.state, "request_id", "")},
    )


@app.exception_handler(Exception)
async def unhandled_error_response(request: Request, exc: Exception):
    logger.exception("Unhandled Platform API error", extra={"request_id": getattr(request.state, "request_id", "")})
    return JSONResponse(
        status_code=500,
        content={"code": "internal_error", "message": "The request could not be completed",
                 "request_id": getattr(request.state, "request_id", "")},
    )


def database_connection():
    dsn = os.getenv("DATABASE_URL", "")
    if not dsn:
        raise HTTPException(status_code=503, detail={"code": "database_not_configured", "message": "Database is not configured"})
    try:
        return psycopg.connect(dsn, connect_timeout=3)
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail={"code": "database_unavailable", "message": "Database is not ready"}) from exc


def scalar(connection, statement: str, default=0):
    try:
        return connection.execute(statement).fetchone()[0]
    except psycopg.Error:
        return default


def champion_version() -> str | None:
    pointer = MODEL_DIR / "champion.txt"
    return pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else None


@app.post("/api/v1/auth/login", response_model=TokenResponse)
def login(body: LoginRequest):
    token, _role = issue_token(body.username, body.password)
    return TokenResponse(access_token=token, expires_in=TOKEN_TTL_SECONDS)


@app.get("/api/v1/auth/me", response_model=UserResponse)
def me(user: dict[str, str] = Depends(current_user)):
    return user


@app.get("/internal/authorize", status_code=204, include_in_schema=False)
def gateway_authorize(
    original_uri: str = Header(alias="X-Original-URI"),
    user: dict[str, str] = Depends(current_user),
):
    authorize_path(original_uri, user)
    return Response(status_code=204)


@app.get("/api/v1/platform/pipeline-status", response_model=PipelineStatusResponse)
def pipeline_status(_admin: dict[str, str] = Depends(require_admin)):
    with database_connection() as connection:
        bronze_rows = scalar(connection, "SELECT coalesce(sum(raw_rows), 0) FROM bronze.files")
        bronze_started = scalar(connection, "SELECT max(uploaded_at) FROM bronze.files", default=None)
        silver_rows = scalar(connection, "SELECT count(*) FROM silver.records")
        quarantined = scalar(connection, "SELECT count(*) FROM silver.records WHERE table_name = 'quarantine_rows'")
        candidate = connection.execute(
            "SELECT run_id, created_at FROM silver.model_candidates ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        gold = connection.execute(
            "SELECT run_id, count(*), max(created_at) FROM gold.model_outputs GROUP BY run_id ORDER BY max(created_at) DESC LIMIT 1"
        ).fetchone()

    runs = []
    if bronze_rows or bronze_started:
        runs.append(PipelineRun(run_id="bronze-latest", status="succeeded", started=bronze_started,
                                rows_in=bronze_rows, rows_quarantined=0))
    if candidate:
        runs.append(PipelineRun(run_id=candidate[0], status="succeeded", started=candidate[1],
                                rows_in=silver_rows, rows_quarantined=quarantined))
    if gold:
        runs.append(PipelineRun(run_id=gold[0], status="succeeded", started=gold[2],
                                rows_in=gold[1], rows_quarantined=0))
    return PipelineStatusResponse(runs=runs)


@app.get("/api/v1/platform/drift", response_model=DriftResponse)
def drift(_admin: dict[str, str] = Depends(require_admin)):
    # No validated drift detector is wired yet; an empty list avoids fabricating PSI values.
    return DriftResponse(items=[])


@app.get("/api/v1/platform/models", response_model=ModelListResponse)
def models(_admin: dict[str, str] = Depends(require_admin)):
    with database_connection() as connection:
        latest = connection.execute(
            "SELECT model_version FROM silver.model_candidates ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
    challenger = latest[0] if latest else None
    champion = champion_version()
    items = []
    if challenger or champion:
        items.append(ModelItem(name="anomaly", champion=champion, challenger=challenger, metric=None))
    return ModelListResponse(models=items)


@app.get("/health")
def health():
    return {"status": "alive"}


@app.get("/ready")
def ready():
    with database_connection() as connection:
        connection.execute("SELECT 1")
    return {"status": "ready", "database": "available"}


@app.get("/model-info")
def model_info():
    with database_connection() as connection:
        latest = connection.execute(
            "SELECT model_version, created_at FROM silver.model_candidates ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
    return {
        "service_version": API_VERSION,
        "champion_version": champion_version(),
        "candidate_version": latest[0] if latest else None,
        "candidate_created_at": latest[1].isoformat() if latest else None,
    }


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
