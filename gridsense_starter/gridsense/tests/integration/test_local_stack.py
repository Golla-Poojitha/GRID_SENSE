"""Black-box smoke checks for the local gateway and non-RAG service APIs."""

from __future__ import annotations

import json
import os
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
