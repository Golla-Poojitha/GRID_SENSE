"""Contract tests validating Forecast API responses against contracts/api/forecast.yaml."""
from pathlib import Path

from app.core import config


def test_openapi_matches_starter_contract_paths_and_fields(client, auth_headers):
    contract_path = config.REPO_DIR / "contracts" / "api" / "forecast.yaml"
    assert contract_path.exists(), f"Missing starter contract at {contract_path}"

    # Verify live OpenAPI schema contains every path from starter contract
    schema = client.get("/openapi.json").json()
    for required_path in [
        "/api/v1/forecast/{feeder_id}",
        "/api/v1/forecast/summary",
        "/api/v1/forecast/{feeder_id}/accuracy",
        "/health",
        "/ready",
        "/model-info",
    ]:
        assert required_path in schema["paths"]

    # Verify required starter fields are preserved on responses
    f_resp = client.get("/api/v1/forecast/F01", headers=auth_headers).json()
    assert {"feeder_id", "model_version", "points"} <= set(f_resp.keys())
    assert {"target_ts", "predicted_kw"} <= set(f_resp["points"][0].keys())

    s_resp = client.get("/api/v1/forecast/summary", headers=auth_headers).json()
    assert {"items", "model_version"} <= set(s_resp.keys())
    assert {"feeder_id", "peak_kw", "peak_ts", "energy_kwh"} <= set(s_resp["items"][0].keys())

    a_resp = client.get("/api/v1/forecast/F01/accuracy", headers=auth_headers).json()
    assert {"feeder_id", "window", "wape", "rmse", "baselines", "model_version"} <= set(a_resp.keys())
