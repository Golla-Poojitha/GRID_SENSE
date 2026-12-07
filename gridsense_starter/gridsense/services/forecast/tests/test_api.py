"""FastAPI endpoint, auth, error envelope, idempotency, and readiness tests."""
from fastapi.testclient import TestClient

from app.core import config
from app.main import create_app
from app.repositories.forecast_repo import ForecastRepository
from tests.conftest import make_token


def test_health_ready_model_info_and_metrics(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}
    info = client.get("/model-info")
    assert info.status_code == 200
    assert info.json()["model_version"] == "forecast-test-v1"

    m = client.get("/metrics")
    assert m.status_code == 200
    assert "forecast_active_model_info" in m.text


def test_ready_returns_503_when_model_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CLEAN_DIR", tmp_path / "empty_clean")
    monkeypatch.setattr(config, "MODEL_DIR", tmp_path / "empty_models")
    with TestClient(create_app()) as c:
        assert c.get("/health").status_code == 200
        r = c.get("/ready")
        assert r.status_code == 503
        body = r.json()
        assert body["code"] == "service_not_ready"
        assert "request_id" in body


def test_auth_and_role_enforcement(client, auth_headers, planner_headers):
    for path in ["/api/v1/forecast/F01", "/api/v1/forecast/summary", "/api/v1/forecast/F01/accuracy"]:
        r = client.get(path)
        assert r.status_code == 401
        assert r.json()["code"] == "unauthorized"

        bad_role = {"Authorization": f"Bearer {make_token('engineer')}"}
        r_forbid = client.get(path, headers=bad_role)
        assert r_forbid.status_code == 403
        assert r_forbid.json()["code"] == "forbidden"

        assert client.get(path, headers=auth_headers).status_code == 200
        assert client.get(path, headers=planner_headers).status_code == 200


def test_fail_closed_when_jwt_secret_empty(client, monkeypatch, auth_headers):
    monkeypatch.setattr(config, "JWT_SECRET", "")
    r = client.get("/api/v1/forecast/F01", headers=auth_headers)
    assert r.status_code == 503
    assert r.json()["code"] == "service_not_ready"


def test_validation_not_found_and_request_id(client, auth_headers):
    # Invalid feeder pattern -> 422
    r_bad = client.get("/api/v1/forecast/bad-id", headers={**auth_headers, "X-Request-ID": "req-123"})
    assert r_bad.status_code == 422
    assert r_bad.headers["X-Request-ID"] == "req-123"
    assert r_bad.json()["request_id"] == "req-123"

    # Invalid horizon -> 422
    assert client.get("/api/v1/forecast/F01?horizon=0", headers=auth_headers).status_code == 422
    assert client.get("/api/v1/forecast/F01?horizon=169", headers=auth_headers).status_code == 422

    # Invalid window -> 422
    assert client.get("/api/v1/forecast/F01/accuracy?window=999d", headers=auth_headers).status_code == 422

    # Unknown feeder -> 404
    r_404 = client.get("/api/v1/forecast/F99", headers=auth_headers)
    assert r_404.status_code == 404
    assert r_404.json()["code"] == "not_found"


def test_forecast_payload_shapes_and_idempotency(client, auth_headers):
    r_f = client.get("/api/v1/forecast/F01?horizon=12", headers=auth_headers)
    assert r_f.status_code == 200
    body = r_f.json()
    assert body["feeder_id"] == "F01"
    assert body["model_version"] == "forecast-test-v1"
    assert len(body["points"]) == 12
    assert len(body["actuals"]) == 12
    assert all(point["actual_kw"] is not None for point in body["actuals"])
    assert body["actuals"][-1]["target_ts"] < body["points"][0]["target_ts"]

    r_week = client.get("/api/v1/forecast/F01?horizon=12&history_window=7d", headers=auth_headers)
    assert r_week.status_code == 200
    assert len(r_week.json()["actuals"]) == 7 * 24

    r_invalid_window = client.get("/api/v1/forecast/F01?history_window=2d", headers=auth_headers)
    assert r_invalid_window.status_code == 422

    r_sum = client.get("/api/v1/forecast/summary", headers=auth_headers)
    assert r_sum.status_code == 200
    assert len(r_sum.json()["items"]) == 2

    r_acc = client.get("/api/v1/forecast/F01/accuracy?window=30d", headers=auth_headers)
    assert r_acc.status_code == 200
    acc = r_acc.json()
    assert "ridge" in acc["baselines"]
    assert acc["wape"] >= 0

    # Idempotent upsert check
    repo = ForecastRepository()
    existing = repo.load_forecasts(feeder_id="F01")
    before = len(existing)
    repo.upsert_forecasts(existing)
    after = len(repo.load_forecasts(feeder_id="F01"))
    assert before == after
