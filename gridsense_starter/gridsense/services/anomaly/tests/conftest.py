import json
from datetime import datetime, timezone, timedelta
import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.dummy import DummyClassifier
from app.core import config

from app.main import create_app

TEST_SECRET = "test-secret-for-gridsense-anomaly-tests-only-32+"


@pytest.fixture
def client(tmp_path, monkeypatch):
    clean, models = tmp_path/"clean", tmp_path/"models"
    clean.mkdir(); models.mkdir()
    monkeypatch.setattr(config, "CLEAN_DIR", clean)
    monkeypatch.setattr(config, "MODEL_DIR", models)
    monkeypatch.setattr(config, "JWT_SECRET", TEST_SECRET)
    score_time=pd.Timestamp("2024-09-01T00:00:00Z")
    scores=pd.DataFrame([
        {"run_id":"run-1","meter_id":f"M00000{i}","feeder_id":"F01","category":"home","score":0.9-i*.1,"rank":i,"reasons":["Unusual use"],"model_version":"v1","scored_at":score_time,"flagged":i==1}
        for i in range(1,4)])
    scores.to_parquet(clean/"anomaly_scores.parquet",index=False)
    pd.DataFrame([{"meter_id":f"M00000{i}","feeder_id":"F01","category":"home","as_of":score_time,"mean_kwh":2.0,"load_factor":.5,"coverage":.8} for i in range(1,4)]).to_parquet(clean/"anomaly_features.parquet",index=False)
    pd.DataFrame([{"meter_id":f"M00000{i}","feeder_id":"F01","category":"home","sanctioned_kw":2,"install_date":None,"locality":"x"} for i in range(1,4)]).to_parquet(clean/"meters.parquet",index=False)
    dates=pd.date_range("2024-08-01",periods=28*24,freq="h",tz="UTC")
    pd.DataFrame([{"meter_id":f"M00000{i}","ts_start":t,"kwh":1.0+i,"is_estimated":False} for i in range(1,4) for t in dates]).to_parquet(clean/"meter_readings.parquet",index=False)
    pd.DataFrame(columns=["inspection_id","meter_id","inspected_on","outcome","inspector"]).to_parquet(clean/"inspection_labels.parquet",index=False)
    folder=models/"v1"; folder.mkdir()
    model=DummyClassifier(strategy="constant",constant=0).fit([[0],[1]],[0,0])
    joblib.dump(model,folder/"supervised.joblib")
    (folder/"model_info.json").write_text(json.dumps({"model_version":"v1","as_of":"2024-09-01T00:00:00Z","features":["load_factor"],"blend_weights":{},"training_inspections":0}))
    (models/"champion.txt").write_text("v1")
    app=create_app()
    with TestClient(app) as c: yield c

def token(role="operator"):
    import jwt
    return jwt.encode({"sub":"test-user","role":role,"exp":datetime.now(timezone.utc)+timedelta(hours=1)}, TEST_SECRET, algorithm="HS256")

@pytest.fixture
def auth_headers(): return {"Authorization":"Bearer "+token()}
