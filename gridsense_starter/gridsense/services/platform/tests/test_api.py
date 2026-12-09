"""API tests for GridSense Platform FastAPI routes (health, auth, verify, error envelope)."""
from __future__ import annotations

import time

import jwt
import pytest

TEST_SECRET = "platform-api-test-secret-at-least-32-chars"


def _make_token(role: str = "operator", sub: str = "op-1", expired: bool = False) -> str:
    exp = int(time.time()) + (-60 if expired else 3600)
    return jwt.encode({"sub": sub, "role": role, "role_name": role, "exp": exp}, TEST_SECRET, algorithm="HS256")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    pytest.importorskip("psycopg")
    from fastapi.testclient import TestClient

    import app.main as platform_main

    monkeypatch.setenv("JWT_SECRET", TEST_SECRET)
    monkeypatch.setattr(platform_main, "bootstrap_identity", lambda: None)
    with TestClient(platform_main.app) as c:
        yield c


def test_health_model_info_and_metrics(client) -> None:
    r_health = client.get("/health", headers={"X-Request-ID": "plat-trace-1"})
    assert r_health.status_code == 200
    assert r_health.headers["X-Request-ID"] == "plat-trace-1"

    r_info = client.get("/model-info")
    assert r_info.status_code == 200

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    assert "gridsense_http_requests_total" in r_metrics.text
    assert "gridsense_feature_psi" in r_metrics.text


def test_auth_me_verify_and_error_envelopes(client) -> None:
    # Unauthenticated -> 401 uniform envelope
    r_unauth = client.get("/api/v1/auth/me")
    assert r_unauth.status_code == 401
    assert {"code", "message", "request_id"} <= set(r_unauth.json().keys())

    # Valid token -> /auth/me and /auth/verify succeed
    headers = {"Authorization": f"Bearer {_make_token(role='operator', sub='op-1')}"}
    r_me = client.get("/api/v1/auth/me", headers=headers)
    assert r_me.status_code == 200
    assert r_me.json()["username"] == "op-1"
    assert r_me.json()["role"] == "operator"

    r_verify = client.get("/api/v1/auth/verify", headers=headers)
    assert r_verify.status_code == 200
    assert r_verify.json()["valid"] is True
    assert r_verify.json()["role"] == "operator"

    # Non-admin on admin-only route -> 403 uniform envelope
    r_forbid = client.get("/api/v1/platform/pipeline-status", headers=headers)
    assert r_forbid.status_code == 403
    assert {"code", "message", "request_id"} <= set(r_forbid.json().keys())

    # Validation error -> 422 uniform envelope
    r_422 = client.post("/api/v1/auth/login", json={"username": ""})
    assert r_422.status_code == 422
    assert r_422.json()["code"] == "validation_error"


def test_delete_role_requires_permission_and_deletes_custom_role(client, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.main as platform_main

    op_headers = {"Authorization": f"Bearer {_make_token(role='operator', sub='op-1')}"}
    r_forbid = client.delete("/api/v1/platform/roles/forecast_reader", headers=op_headers)
    assert r_forbid.status_code == 403

    monkeypatch.setattr(platform_main, "delete_role", lambda name: {"name": name, "deleted": True})
    admin_headers = {"Authorization": f"Bearer {_make_token(role='admin', sub='admin-1')}"}
    r_del = client.delete("/api/v1/platform/roles/forecast_reader", headers=admin_headers)
    assert r_del.status_code == 200
    assert r_del.json() == {"name": "forecast_reader", "deleted": True}
