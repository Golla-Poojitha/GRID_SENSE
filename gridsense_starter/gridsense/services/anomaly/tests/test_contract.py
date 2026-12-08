"""Contract tests verifying Anomaly API responses match contracts/api/anomaly.yaml."""
from pathlib import Path
import yaml

from app.core import config

CONTRACT_PATH = config.REPO_DIR / "contracts" / "api" / "anomaly.yaml"


def test_anomaly_contract_paths_are_implemented(client):
    spec = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    live_paths = set(client.get("/openapi.json").json()["paths"].keys())
    for contract_path in spec["paths"]:
        assert contract_path in live_paths, f"Missing contract path: {contract_path}"


def test_anomaly_list_matches_contract_fields(client, auth_headers):
    r = client.get("/api/v1/anomalies?top_k=5", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["items"], list) and len(body["items"]) > 0
    item = body["items"][0]
    for required in ("meter_id", "score", "rank", "reasons", "model_version", "run_id", "scored_at"):
        assert required in item
    assert 0.0 <= item["score"] <= 1.0
    assert isinstance(item["rank"], int) and item["rank"] >= 1
    assert isinstance(item["reasons"], list)


def test_anomaly_detail_matches_contract_fields(client, auth_headers):
    r = client.get("/api/v1/anomalies/M000001", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    for required in ("feeder_id", "category", "history_kwh", "peer_band_kwh", "features"):
        assert required in body
    assert isinstance(body["history_kwh"], list)
    assert isinstance(body["peer_band_kwh"], list)
    assert isinstance(body["features"], dict)


def test_anomaly_feedback_and_metrics_match_contract(client, auth_headers):
    r = client.post(
        "/api/v1/anomalies/M000001/feedback",
        json={"outcome": "confirmed", "inspector": "Inspector A", "notes": "Contract check"},
        headers={**auth_headers, "Idempotency-Key": "contract-key-1"},
    )
    assert r.status_code == 201
    body = r.json()
    assert set(body) >= {"inspection_id", "status"}

    m = client.get("/metrics")
    assert m.status_code == 200
    assert "anomaly_http_requests_total" in m.text
    assert "anomaly_active_model_info" in m.text
