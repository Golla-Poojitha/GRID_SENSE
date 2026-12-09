import pandas as pd
from app.core import config
from tests.conftest import token

def assert_error(response, status):
    assert response.status_code == status
    body=response.json()
    assert set(body) == {"code","message","request_id"}
    assert body["code"] and body["message"] and body["request_id"]

def test_health_ready_model(client):
    assert client.get("/health").json()=={"status":"ok"}
    assert client.get("/ready").status_code==200
    assert client.get("/model-info").json()["run_id"]=="run-1"

def test_list_auth_filter_validation_and_request_id(client, auth_headers):
    r=client.get("/api/v1/anomalies?top_k=2",headers={**auth_headers,"X-Request-ID":"trace-123"})
    assert r.status_code==200 and len(r.json()["items"])==2
    assert r.headers["X-Request-ID"]=="trace-123"
    assert client.get("/api/v1/anomalies?top_k=0",headers=auth_headers).status_code==422
    assert client.get("/api/v1/anomalies?top_k=601",headers=auth_headers).status_code==422
    assert_error(client.get("/api/v1/anomalies"),401)
    assert_error(client.get("/api/v1/anomalies",headers={"Authorization":"Bearer "+token("planner")}),403)

def test_detail(client, auth_headers):
    r=client.get("/api/v1/anomalies/%20m000001%20",headers=auth_headers)
    assert r.status_code==200
    assert len(r.json()["history_kwh"])==28 and r.json()["meter_id"]=="M000001"
    assert isinstance(r.json()["reasons"], list) and len(r.json()["reasons"]) > 0
    assert_error(client.get("/api/v1/anomalies/M999999",headers=auth_headers),404)
    assert client.get("/api/v1/anomalies/bad",headers=auth_headers).status_code==422
    assert_error(client.get("/api/v1/anomalies/M000001"),401)
    assert_error(client.get("/api/v1/anomalies/M000001",headers={"Authorization":"Bearer "+token("planner")}),403)

def test_feedback_is_idempotent(client, auth_headers):
    body={"outcome":"confirmed","inspector":"A Person","notes":"Check seal"}
    a=client.post("/api/v1/anomalies/M000001/feedback",json=body,headers={**auth_headers,"Idempotency-Key":"same"})
    b=client.post("/api/v1/anomalies/M000001/feedback",json=body,headers={**auth_headers,"Idempotency-Key":"same"})
    assert a.status_code==b.status_code==201 and b.json()["status"]=="already_recorded"
    assert len(pd.read_parquet(config.CLEAN_DIR/"feedback_labels.parquet"))==1
    detail = client.get("/api/v1/anomalies/M000001", headers=auth_headers)
    assert detail.status_code == 200
    history = detail.json()["feedback_history"]
    assert len(history) == 1
    assert history[0]["outcome"] == "confirmed"
    assert history[0]["inspector"] == "A Person"
    assert history[0]["notes"] == "Check seal"
    assert_error(client.post("/api/v1/anomalies/M999999/feedback",json=body,headers=auth_headers),404)
    assert client.post("/api/v1/anomalies/M000001/feedback",json={**body,"outcome":"bad"},headers=auth_headers).status_code==422
    assert_error(client.post("/api/v1/anomalies/M000001/feedback",json=body),401)
    assert_error(client.post("/api/v1/anomalies/M000001/feedback",json=body,headers={"Authorization":"Bearer "+token("planner")}),403)

def test_ready_when_scores_missing(client, monkeypatch):
    (config.CLEAN_DIR/"anomaly_scores.parquet").unlink()
    app=client.app
    with __import__("fastapi").testclient.TestClient(app) as c:
        assert_error(c.get("/ready"),503)

def test_configured_model_bundle_loads_without_champion_pointer(client, monkeypatch):
    (config.MODEL_DIR/"champion.txt").unlink()
    monkeypatch.setattr(config, "ANOMALY_MODEL_VERSION", "v1")
    with __import__("fastapi").testclient.TestClient(client.app) as c:
        assert c.get("/ready").status_code == 200
        assert c.get("/model-info").json()["model_version"] == "v1"
