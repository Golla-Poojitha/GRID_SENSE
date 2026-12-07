"""Deterministic synthetic fixtures for fast unit, leakage, API, and contract tests."""
from datetime import datetime, timedelta, timezone

import jwt
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.core import config
from app.main import create_app
from app.repositories.forecast_repo import ForecastRepository
from app.repositories.model_store import save_bundle
from app.services.baselines import RidgeForecaster
from app.services.features import build_hourly_panel
from app.services.windows import FeederScaler, build_supervised_windows

TEST_SECRET = "test-secret-for-gridsense-forecast-tests-32+"


def make_token(role: str = "operator", sub: str = "test-user") -> str:
    return jwt.encode(
        {"sub": sub, "role": role, "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        TEST_SECRET,
        algorithm="HS256",
    )


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token('operator')}"}


@pytest.fixture
def planner_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token('planner')}"}


@pytest.fixture
def synthetic_tables() -> dict[str, pd.DataFrame]:
    """Create 14 days (336h) of synthetic hourly data for F01 and F02."""
    ts = pd.date_range("2024-08-01 00:30:00+00:00", periods=336, freq="h", tz="UTC")
    feeders = pd.DataFrame(
        [
            {"feeder_id": "F01", "zone": "Z1", "rated_kw": 100.0, "area_type": "urban", "areas": "A"},
            {"feeder_id": "F02", "zone": "Z1", "rated_kw": 200.0, "area_type": "rural", "areas": "B"},
        ]
    )
    hours = np.arange(len(ts), dtype=np.float32)
    load_rows = []
    for fid, base in [("F01", 40.0), ("F02", 90.0)]:
        vals = base + 15.0 * np.sin(2.0 * np.pi * hours / 24.0)
        for t, v in zip(ts, vals):
            load_rows.append({"feeder_id": fid, "ts_start": t, "load_kw": float(v), "is_estimated": False})
    clean_load = pd.DataFrame(load_rows)
    weather = pd.DataFrame(
        {
            "zone": "Z1",
            "ts_start": ts,
            "temp_c": 26.0 + 5.0 * np.sin(2.0 * np.pi * hours / 24.0),
            "humidity_pct": 65.0 - 10.0 * np.sin(2.0 * np.pi * hours / 24.0),
        }
    )
    outages = pd.DataFrame(
        columns=["event_id", "feeder_id", "start_ts", "end_ts", "cause", "planned"]
    )
    holidays = pd.DataFrame([{"date": "2024-08-15", "name": "Independence Day", "note": "test"}])
    return {
        "feeders": feeders,
        "clean_load": clean_load,
        "weather": weather,
        "outage_events": outages,
        "holidays": holidays,
    }


@pytest.fixture
def client(tmp_path, monkeypatch, synthetic_tables):
    clean_dir = tmp_path / "clean"
    model_dir = tmp_path / "models"
    clean_dir.mkdir()
    model_dir.mkdir()

    monkeypatch.setattr(config, "CLEAN_DIR", clean_dir)
    monkeypatch.setattr(config, "MODEL_DIR", model_dir)
    monkeypatch.setattr(config, "JWT_SECRET", TEST_SECRET)
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "DEMO_AS_OF", "")

    for name, df in synthetic_tables.items():
        df.to_parquet(clean_dir / f"{name}.parquet", index=False)

    panel = build_hourly_panel(
        feeders=synthetic_tables["feeders"],
        clean_load=synthetic_tables["clean_load"],
        weather=synthetic_tables["weather"],
        outage_events=synthetic_tables["outage_events"],
        holidays=synthetic_tables["holidays"],
    )
    scaler = FeederScaler.fit(panel)
    scaled = scaler.transform_panel(panel)
    ds = build_supervised_windows(scaled, scaler, weather_mode="none")
    ridge = RidgeForecaster(alpha=10.0, num_feeders=2).fit(
        ds["X_past"], ds["X_future"], ds["feeder_idx"], ds["static_feats"], ds["y_norm"]
    )
    save_bundle(
        version="forecast-test-v1",
        model=ridge,
        architecture="ridge",
        scaler_state=scaler.to_dict(),
        info={
            "architecture": "ridge",
            "data_cutoff": "2024-08-15T00:30:00+00:00",
            "context_hours": 168,
            "horizon_hours": 24,
            "weather_mode": "none",
            "metrics": {"wape_mean": 0.05, "mae_mean": 2.5, "rmse_mean": 3.1},
        },
        eval_report={
            "summary": {
                "naive_yesterday": {"wape_mean": 0.09, "mae_mean": 4.2, "rmse_mean": 5.0},
                "naive_last_week": {"wape_mean": 0.08, "mae_mean": 3.8, "rmse_mean": 4.7},
                "ridge": {"wape_mean": 0.05, "mae_mean": 2.5, "rmse_mean": 3.1},
            },
            "last_fold_slices": {
                "ridge": {
                    "by_feeder": {
                        "F01": {"wape": 0.04, "mae": 1.8, "rmse": 2.2},
                        "F02": {"wape": 0.055, "mae": 3.2, "rmse": 3.9},
                    },
                    "by_day_type": {
                        "weekday": {"wape": 0.048, "mae": 2.4},
                        "weekend": {"wape": 0.056, "mae": 2.7},
                    },
                }
            },
        },
        make_champion=True,
    )

    as_of = synthetic_tables["clean_load"]["ts_start"].max() + pd.Timedelta(hours=1)
    future_ts = pd.date_range(as_of, periods=24, freq="h", tz="UTC")
    f_rows = [
        {
            "feeder_id": fid,
            "target_ts": t,
            "predicted_kw": 45.0 if fid == "F01" else 95.0,
            "model_version": "forecast-test-v1",
        }
        for fid in ("F01", "F02")
        for t in future_ts
    ]
    ForecastRepository().upsert_forecasts(pd.DataFrame(f_rows))
    ForecastRepository().upsert_forecast_errors(
        pd.DataFrame(
            [
                {"feeder_id": "F01", "day": "2024-08-13", "wape": 0.042, "rmse": 2.1, "model_version": "forecast-test-v1"},
                {"feeder_id": "F02", "day": "2024-08-13", "wape": 0.058, "rmse": 3.8, "model_version": "forecast-test-v1"},
            ]
        )
    )

    with TestClient(create_app()) as c:
        yield c
