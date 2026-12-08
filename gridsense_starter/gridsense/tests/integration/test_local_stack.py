"""Black-box smoke checks for the local gateway and non-RAG service APIs."""

from __future__ import annotations

import json
import os
import subprocess
from urllib.parse import quote
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import jwt
import psycopg
import pytest
from dotenv import dotenv_values

GRID_SENSE_ROOT = Path(__file__).resolve().parents[2]
LOCAL_ENV = dotenv_values(GRID_SENSE_ROOT / ".env")
BASE_URL = os.getenv("GRIDSENSE_GATEWAY_URL", "http://127.0.0.1:8080")
JWT_SECRET = os.getenv("JWT_SECRET") or LOCAL_ENV.get("JWT_SECRET") or ""


def token_for(role: str) -> str:
    if len(JWT_SECRET) < 32:
        pytest.fail("Set JWT_SECRET in gridsense/.env before running local stack integration checks")
    return jwt.encode({"sub": f"integration-{role}", "role": role, "exp": 4_102_444_800}, JWT_SECRET, algorithm="HS256")


def request(path: str, token: str | None = None, method: str = "GET", body: object | None = None) -> tuple[int, dict[str, str], object]:
    headers = {"Accept": "application/json", "X-Request-ID": "integration-request-01"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = Request(f"{BASE_URL}{path}", headers=headers, data=data, method=method)
    try:
        response = urlopen(req, timeout=10)
        status = response.status
    except HTTPError as exc:
        response = exc
        status = exc.code
    except URLError as exc:
        pytest.fail(f"GridSense gateway is unavailable at {BASE_URL}: {exc}")
    payload = response.read()
    content_type = response.headers.get("Content-Type", "")
    parsed: object = json.loads(payload) if "json" in content_type else payload.decode("utf-8")
    response_headers = {key.lower(): value for key, value in response.headers.items()}
    return status, response_headers, parsed


def test_gateway_errors_and_request_ids() -> None:
    status, headers, body = request("/api/v1/platform/pipeline-status")
    assert status == 401
    assert headers.get("x-request-id") == "integration-request-01"
    assert isinstance(body, dict)
    assert set(body) >= {"code", "message", "request_id"}
    assert body["request_id"] == "integration-request-01"

    status, _, body = request("/api/v1/platform/pipeline-status", token_for("operator"))
    assert status == 403
    assert isinstance(body, dict) and body["code"] == "forbidden"

    status, _, body = request("/api/v1/auth/login", method="POST",
                              body={"username": "__invalid_login_probe__", "password": "invalid"})
    assert status == 401 and isinstance(body, dict) and body["code"] == "invalid_credentials"


def test_admin_platform_endpoints_and_metrics() -> None:
    status, _, body = request("/api/v1/auth/me", token_for("engineer"))
    assert status == 200 and isinstance(body, dict) and body["role"] == "engineer"

    status, _, body = request("/api/v1/platform/pipeline-status", token_for("admin"))
    assert status == 200 and isinstance(body, dict) and isinstance(body["runs"], list)

    for route in ("drift", "models"):
        status, _, body = request(f"/api/v1/platform/{route}", token_for("engineer"))
        assert status == 403 and isinstance(body, dict) and body["code"] == "forbidden"
        status, _, body = request(f"/api/v1/platform/{route}", token_for("admin"))
        assert status == 200 and isinstance(body, dict)

    status, _, metrics = request("/metrics")
    assert status == 200 and isinstance(metrics, str)
    assert "gridsense_http_requests_total" in metrics


def test_forecast_and_anomaly_routes() -> None:
    status, _, body = request("/api/v1/anomalies?top_k=5")
    assert status == 401 and isinstance(body, dict) and body["code"] == "unauthorized"
    status, _, body = request("/api/v1/anomalies?top_k=5", token_for("engineer"))
    assert status == 403 and isinstance(body, dict) and body["code"] == "forbidden"

    operator = token_for("operator")
    status, _, forecast = request("/api/v1/forecast/F01?horizon=24", operator)
    assert status in {200, 503} and isinstance(forecast, dict)
    if status == 200:
        assert forecast["feeder_id"] == "F01"
        assert len(forecast["points"]) == 24
    else:
        assert set(forecast) >= {"code", "message", "request_id"}

    status, _, anomalies = request("/api/v1/anomalies?top_k=5", operator)
    assert status in {200, 503} and isinstance(anomalies, dict)
    if status == 200:
        assert isinstance(anomalies["items"], list)
    else:
        assert set(anomalies) >= {"code", "message", "request_id"}

    administrator = token_for("admin")
    status, _, forecast = request("/api/v1/forecast/F01?horizon=24", administrator)
    assert status == 200 and isinstance(forecast, dict) and len(forecast["points"]) == 24
    status, _, anomalies = request("/api/v1/anomalies?top_k=5", administrator)
    assert status in {200, 503} and isinstance(anomalies, dict)
    if status == 503:
        status, _, readiness = request("/anomaly-ready")
        assert status == 503 and isinstance(readiness, dict)
        assert "Missing dependency: champion model" in readiness["message"]


def test_agent_briefing_connects_to_forecast_and_anomaly() -> None:
    status, _, body = request("/api/v1/briefing", token_for("operator"), method="POST", body={})
    assert status == 200 and isinstance(body, dict)
    assert "forecast unavailable" not in " ".join(body["degraded"])
    assert "anomaly unavailable" not in " ".join(body["degraded"])
    assert any(source.startswith("forecast/summary") for source in body["sources"])
    assert any(source.startswith("anomalies") for source in body["sources"])


def test_signup_admin_user_and_custom_role_flows() -> None:
    suffix = uuid4().hex[:8]
    username = f"integration.{suffix}"
    role_name = f"testrole_{suffix}"
    signed_up = f"signup.{suffix}"
    db_password = LOCAL_ENV.get("DB_PASSWORD") or ""
    assert db_password, "DB_PASSWORD must be configured for integration test cleanup"
    database_url = f"postgresql://gridsense:{quote(db_password, safe='')}@127.0.0.1:5432/gridsense"
    created_role = False
    try:
        status, _, role = request(
            "/api/v1/platform/roles",
            token_for("admin"),
            method="POST",
            body={"name": role_name, "base_role": "planner", "permissions": ["forecast:read"]},
        )
        assert status == 201 and isinstance(role, dict) and role["name"] == role_name
        created_role = True

        status, _, account = request(
            "/api/v1/platform/users",
            token_for("admin"),
            method="POST",
            body={"username": username, "password": "integration-password-123", "role_name": role_name},
        )
        assert status == 201 and isinstance(account, dict) and account["role_name"] == role_name

        status, _, login = request(
            "/api/v1/auth/login", method="POST",
            body={"username": username, "password": "integration-password-123"},
        )
        assert status == 200 and isinstance(login, dict)
        custom_token = login["access_token"]
        status, _, current = request("/api/v1/auth/me", custom_token)
        assert status == 200 and isinstance(current, dict)
        assert current["role"] == "planner" and current["role_name"] == role_name
        assert current["permissions"] == ["forecast:read"]

        status, _, signup = request(
            "/api/v1/auth/register", method="POST",
            body={"username": signed_up, "password": "signup-password-123"},
        )
        assert status == 201 and isinstance(signup, dict) and signup["role"] == "operator"
        status, _, denied = request("/api/v1/platform/users", signup["access_token"])
        assert status == 403 and isinstance(denied, dict) and denied["code"] == "forbidden"
    finally:
        with psycopg.connect(database_url) as connection:
            connection.execute("DELETE FROM platform.users WHERE username IN (%s, %s)", (username, signed_up))
            if created_role:
                connection.execute("DELETE FROM platform.roles WHERE name = %s", (role_name,))


def test_platform_swagger_is_available_on_loopback_port() -> None:
    with urlopen("http://127.0.0.1:8001/docs", timeout=10) as response:
        assert response.status == 200
        assert "swagger-ui" in response.read().decode("utf-8").lower()


def test_separate_service_swagger_and_gateway_auth() -> None:
    for port in (8002, 8003, 8004, 8005):
        with urlopen(f"http://127.0.0.1:{port}/docs", timeout=10) as response:
            assert response.status == 200
            assert "swagger-ui" in response.read().decode("utf-8").lower()

    for path in ("/api/v1/ask", "/api/v1/triage"):
        status, _, body = request(path, method="POST", body={})
        assert status == 401 and isinstance(body, dict)
        assert body["code"] == "unauthorized"


def test_dataset_admin_permission_is_enforced() -> None:
    status, _, denied = request("/api/v1/platform/datasets/not-a-run", token_for("operator"))
    assert status == 403 and isinstance(denied, dict) and denied["code"] == "forbidden"

    status, _, missing = request("/api/v1/platform/datasets/not-a-real-run", token_for("admin"))
    assert status == 404 and isinstance(missing, dict) and missing["code"] == "dataset_not_found"

    boundary = "gridsense-test-boundary"
    multipart = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"notes.txt\"\r\n"
        "Content-Type: text/plain\r\n\r\nnot a dataset\r\n"
        f"--{boundary}--\r\n"
    ).encode()
    req = Request(f"{BASE_URL}/api/v1/platform/datasets", data=multipart, method="POST", headers={
        "Authorization": f"Bearer {token_for('admin')}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Accept": "application/json",
    })
    try:
        urlopen(req, timeout=10)
        pytest.fail("Unsupported file type unexpectedly accepted")
    except HTTPError as exc:
        assert exc.code == 422
        body = json.loads(exc.read())
        assert body["code"] == "unsupported_dataset"


def test_candidate_worker_psi_flags_drift_without_auto_promoting() -> None:
    script = """import sys,tempfile
sys.path.insert(0, '/opt/medallion')
from pathlib import Path
import numpy as np,pandas as pd
from worker import calculate_drift,drift_exceeds_threshold,should_promote
with tempfile.TemporaryDirectory() as d:
 p=Path(d); ref=pd.DataFrame({'load':[float(x) for x in range(100)]}); same=ref.copy(); shifted=pd.DataFrame({'load':[float(x+1000) for x in range(100)]})
 ref.to_parquet(p/'ref.parquet'); same.to_parquet(p/'same.parquet'); shifted.to_parquet(p/'shifted.parquet')
 same_drift,_=calculate_drift(p/'ref.parquet',p/'same.parquet'); shift_drift,_=calculate_drift(p/'ref.parquet',p/'shifted.parquet')
 assert same_drift == 0.0 and not drift_exceeds_threshold(same_drift) and not should_promote(same_drift)
 assert shift_drift is not None and shift_drift > 0.05 and drift_exceeds_threshold(shift_drift) and not should_promote(shift_drift)
 assert not drift_exceeds_threshold(None) and not drift_exceeds_threshold(0.05)
"""
    subprocess.run(
        ["docker", "compose", "--env-file", ".env", "-f", "infra/compose.yaml", "exec", "-T",
         "candidate-worker", "python", "-c", script],
        cwd=GRID_SENSE_ROOT, check=True, capture_output=True, text=True, timeout=60,
    )
