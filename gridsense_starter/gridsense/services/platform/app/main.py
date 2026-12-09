"""Contract-compatible Platform API stubs with JWT role authorization."""

from __future__ import annotations

import os
import json
import logging
import time
import uuid
import hashlib
import csv
import gzip
import io
import math
from datetime import datetime
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

from app.schemas import (
    DriftResponse,
    LoginRequest,
    ModelItem,
    ModelListResponse,
    PipelineRun,
    PipelineStatusResponse,
    RegistrationRequest,
    RoleCreateRequest,
    RoleDeleteResponse,
    RoleListResponse,
    RoleResponse,
    TokenResponse,
    UserCreateRequest,
    UserListResponse,
    UserResponse,
)
from app.identity import bootstrap_identity, create_role, create_user, delete_role, list_roles, list_users
from app.security import (
    ALLOWED_PERMISSIONS,
    TOKEN_TTL_SECONDS,
    authorize_path,
    current_user,
    issue_downstream_token,
    issue_token,
    require_admin,
    require_permission,
)

API_VERSION = "1.0.0"
MODEL_DIR = Path(os.getenv("MODEL_DIR", "/models"))
FORECAST_MODEL_DIR = Path(os.getenv("FORECAST_MODEL_DIR", "/forecast-models"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    bootstrap_identity()
    yield


app = FastAPI(title="GridSense Platform API", version=API_VERSION, lifespan=lifespan)
logger = logging.getLogger("gridsense.platform")
REQUESTS = Counter(
    "gridsense_http_requests_total", "HTTP requests served by GridSense Platform API",
    ("method", "route", "status"),
)
REQUEST_DURATION = Histogram(
    "gridsense_http_request_duration_seconds", "Platform API request duration",
    ("method", "route"),
)
FEATURE_PSI = Gauge(
    "gridsense_feature_psi", "Latest Population Stability Index (PSI) per model feature",
    ("model", "feature"),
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
    return pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else os.getenv("ANOMALY_MODEL_VERSION") or None


def forecast_model_versions() -> tuple[str | None, str | None, float | None]:
    """Read the Forecast champion and newest valid non-test bundle as challenger."""
    pointer = FORECAST_MODEL_DIR / "champion.txt"
    champion = pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else None
    candidates = []
    if not FORECAST_MODEL_DIR.is_dir():
        return champion, None, None

    for folder in FORECAST_MODEL_DIR.iterdir():
        if (not folder.is_dir() or folder.name == champion or folder.name.lower().startswith("test")):
            continue
        info_path = folder / "model_info.json"
        has_model_artifact = any((folder / artifact).is_file() for artifact in ("weights.pt", "model.joblib"))
        if not info_path.is_file() or not has_model_artifact:
            continue
        try:
            info = json.loads(info_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if info.get("model_version") != folder.name:
            continue
        saved_at = info.get("saved_at")
        try:
            saved_order = datetime.fromisoformat(str(saved_at).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError, OverflowError):
            saved_order = info_path.stat().st_mtime
        metrics = info.get("metrics") or {}
        metric = metrics.get("wape_mean") if isinstance(metrics, dict) else None
        if not isinstance(metric, (int, float)) or isinstance(metric, bool) or not math.isfinite(metric):
            metric = None
        candidates.append((saved_order, folder.name, metric))

    if not candidates:
        return champion, None, None
    _, challenger, metric = max(candidates, key=lambda item: item[0])
    return champion, challenger, metric


@app.post("/api/v1/platform/datasets", status_code=202)
async def upload_dataset(file: UploadFile = File(...), user: dict[str, object] = Depends(require_permission("rawdata:manage"))):
    """Queue an immutable, hash-addressed meter-reading dataset in Bronze."""
    from azure.core.exceptions import ResourceExistsError
    from azure.storage.blob import BlobServiceClient

    name = Path(file.filename or "").name
    if not name.lower().startswith("meter_readings_raw_") or not name.lower().endswith((".csv", ".csv.gz")):
        raise HTTPException(422, detail={"code": "unsupported_dataset", "message": "Upload a meter_readings_raw_*.csv or .csv.gz file"})
    content = await file.read(50 * 1024 * 1024 + 1)
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(413, detail={"code": "dataset_too_large", "message": "Dataset uploads are limited to 50 MiB"})
    if not content:
        raise HTTPException(422, detail={"code": "empty_dataset", "message": "The uploaded dataset is empty"})
    digest = hashlib.sha256(content).hexdigest()
    source_path = f"meter_readings/{name}"
    run_id = f"dataset-{digest[:20]}"
    try:
        with database_connection() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (source_path,))
            existing_path = connection.execute("SELECT sha256 FROM bronze.files WHERE source_path=%s", (source_path,)).fetchone()
            if existing_path and existing_path[0] != digest:
                raise HTTPException(409, detail={"code": "filename_conflict", "message": "This filename already identifies different uploaded content"})
            existing = connection.execute("SELECT run_id,status FROM platform.dataset_jobs WHERE file_sha256=%s", (digest,)).fetchone()
            if existing:
                if existing[1] == "failed":
                    connection.execute("""UPDATE platform.dataset_jobs SET status='queued',error=NULL,drift=NULL,
                      drift_features='[]'::jsonb,candidate_version=NULL,champion_before=NULL,champion_after=NULL,
                      started_at=NULL,finished_at=NULL WHERE run_id=%s""", (existing[0],))
                    return {"run_id": existing[0], "status": "queued", "duplicate": True, "retry": True}
                return {"run_id": existing[0], "status": existing[1], "duplicate": True}
            connection_string = os.getenv("AZURE_STORAGE_CONNECTION_STRING", "")
            if not connection_string:
                raise HTTPException(503, detail={"code": "blob_not_configured", "message": "Bronze Blob storage is not configured"})
            service = BlobServiceClient.from_connection_string(connection_string)
            container = service.get_container_client(os.getenv("BLOB_CONTAINER", "gridsense-bronze"))
            try:
                container.create_container()
            except ResourceExistsError:
                pass
            blob_name = f"{digest[:2]}/{digest}/{source_path}"
            try:
                container.get_blob_client(blob_name).upload_blob(content, overwrite=False, metadata={"sha256": digest})
            except ResourceExistsError:
                # Content-addressed objects are safe to reuse after a partial database failure.
                pass
            raw_bytes = gzip.decompress(content) if name.lower().endswith(".gz") else content
            rows = list(csv.reader(io.StringIO(raw_bytes.decode("utf-8-sig"), newline="")))
            if not rows or not rows[0]:
                raise HTTPException(422, detail={"code": "invalid_csv", "message": "CSV must contain a header row"})
            connection.execute("INSERT INTO bronze.files(sha256,source_path,blob_name,size_bytes,raw_rows) VALUES(%s,%s,%s,%s,%s)",
                               (digest, source_path, blob_name, len(content), max(0, len(rows)-1)))
            values = [(digest, index, json.dumps({"header": rows[0], "values": row}, separators=(",", ":")))
                      for index, row in enumerate(rows[1:], start=2)]
            if values:
                connection.cursor().executemany("INSERT INTO bronze.raw_rows(file_sha256,row_number,payload) VALUES(%s,%s,%s::jsonb)", values)
            connection.execute("INSERT INTO platform.dataset_jobs(run_id,file_sha256,filename,status,rows_in) VALUES(%s,%s,%s,'queued',%s)",
                               (run_id, digest, name, len(values)))
        return {"run_id": run_id, "status": "queued", "duplicate": False, "rows_in": len(values)}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Dataset upload failed")
        raise HTTPException(503, detail={"code": "dataset_upload_failed", "message": "Dataset could not be stored or queued"}) from exc


@app.get("/api/v1/platform/datasets/{run_id}")
def dataset_status(run_id: str, _user: dict[str, object] = Depends(require_permission("rawdata:manage"))):
    with database_connection() as connection:
        row = connection.execute("""SELECT run_id,filename,status,rows_in,drift,drift_features,candidate_version,
            champion_before,champion_after,error,created_at,started_at,finished_at
            FROM platform.dataset_jobs WHERE run_id=%s""", (run_id,)).fetchone()
    if not row:
        raise HTTPException(404, detail={"code": "dataset_not_found", "message": "Dataset run was not found"})
    return {"run_id": row[0], "filename": row[1], "status": row[2], "rows_in": row[3], "drift": row[4],
            "drift_features": row[5], "candidate_version": row[6], "champion_before": row[7],
            "champion_after": row[8], "error": row[9], "created_at": row[10], "started_at": row[11], "finished_at": row[12]}


@app.post("/api/v1/auth/login", response_model=TokenResponse)
def login(body: LoginRequest):
    token, role, role_name = issue_token(body.username, body.password)
    return TokenResponse(access_token=token, expires_in=TOKEN_TTL_SECONDS, role=role, role_name=role_name)


@app.post("/api/v1/auth/register", response_model=TokenResponse, status_code=201)
def register(body: RegistrationRequest):
    create_user(body.username, body.password, "operator")
    token, role, role_name = issue_token(body.username, body.password)
    return TokenResponse(access_token=token, expires_in=TOKEN_TTL_SECONDS, role=role, role_name=role_name)


@app.get("/api/v1/auth/me", response_model=UserResponse)
def me(user: dict[str, str] = Depends(current_user)):
    return user


@app.get("/api/v1/auth/verify")
def verify_token(user: dict[str, object] = Depends(current_user)):
    """Verify a Bearer JWT and return normalized identity claims."""
    return {"valid": True, **user}


@app.get("/internal/authorize", status_code=204, include_in_schema=False)
def gateway_authorize(
    original_uri: str = Header(alias="X-Original-URI"),
    original_method: str = Header(default="GET", alias="X-Original-Method"),
    user: dict[str, object] = Depends(current_user),
):
    service_role = authorize_path(original_uri, user, original_method)
    headers = {}
    if service_role:
        headers["X-GridSense-Service-Token"] = issue_downstream_token(user, service_role)
    return Response(status_code=204, headers=headers)


@app.get("/api/v1/platform/roles", response_model=RoleListResponse)
def get_roles(_admin: dict[str, object] = Depends(require_permission("roles:manage"))):
    return RoleListResponse(roles=list_roles(), available_permissions=sorted(ALLOWED_PERMISSIONS))


@app.post("/api/v1/platform/roles", response_model=RoleResponse, status_code=201)
def post_role(body: RoleCreateRequest, _admin: dict[str, object] = Depends(require_permission("roles:manage"))):
    return create_role(body.name, body.base_role, body.permissions)


@app.delete("/api/v1/platform/roles/{role_name}", response_model=RoleDeleteResponse)
def remove_role(role_name: str, _admin: dict[str, object] = Depends(require_permission("roles:manage"))):
    return delete_role(role_name)


@app.get("/api/v1/platform/users", response_model=UserListResponse)
def get_users(_admin: dict[str, object] = Depends(require_permission("users:manage"))):
    return UserListResponse(users=list_users())


@app.post("/api/v1/platform/users", response_model=UserResponse, status_code=201)
def post_user(body: UserCreateRequest, _admin: dict[str, object] = Depends(require_permission("users:manage"))):
    return create_user(body.username, body.password, body.role_name)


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
    with database_connection() as connection:
        latest = connection.execute("SELECT drift_features FROM platform.dataset_jobs WHERE status='succeeded' ORDER BY finished_at DESC LIMIT 1").fetchone()
    items = []
    for item in (latest[0] if latest else []):
        psi_val = float(item["psi"])
        FEATURE_PSI.labels("anomaly", str(item["feature"])).set(psi_val)
        items.append({"model": "anomaly", "feature": item["feature"], "psi": psi_val,
                      "status": "drifted" if psi_val > 0.05 else "within_threshold"})
    return DriftResponse(items=items)


@app.get("/api/v1/platform/models", response_model=ModelListResponse)
def models(_admin: dict[str, str] = Depends(require_admin)):
    with database_connection() as connection:
        latest = connection.execute(
            "SELECT c.model_version,j.drift FROM silver.model_candidates c LEFT JOIN platform.dataset_jobs j ON j.candidate_version=c.model_version ORDER BY c.created_at DESC LIMIT 1"
        ).fetchone()
    challenger = latest[0] if latest else None
    champion = champion_version()
    items = []
    if challenger or champion:
        items.append(ModelItem(name="anomaly", champion=champion, challenger=challenger, metric=latest[1] if latest else None))
    forecast_champion, forecast_challenger, forecast_metric = forecast_model_versions()
    if forecast_champion or forecast_challenger:
        items.append(
            ModelItem(name="forecast", champion=forecast_champion,
                      challenger=forecast_challenger, metric=forecast_metric)
        )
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
