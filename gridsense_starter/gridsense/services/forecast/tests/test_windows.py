"""Leakage, boundary, IST alignment, baseline, and drift unit tests."""
import numpy as np
import pandas as pd

from app.services.baselines import (
    RidgeForecaster,
    predict_same_hour_last_week,
    predict_same_hour_yesterday,
)
from app.services.drift import check_drift_and_retrain, population_stability_index
from app.services.evaluation import compute_metrics, skill_score
from app.services.features import build_hourly_panel
from app.services.windows import FeederScaler, build_supervised_windows


def test_scaler_is_strictly_train_only(synthetic_tables):
    panel = build_hourly_panel(**synthetic_tables)
    split_ts = panel["ts_start"].min() + pd.Timedelta(hours=200)

    train_slice = panel[panel["ts_start"] < split_ts].copy()
    s1 = FeederScaler.fit(train_slice)

    # Corrupt future/test rows dramatically and verify train-only scaler is identical
    corrupted = panel.copy()
    corrupted.loc[corrupted["ts_start"] >= split_ts, "load_kw"] = 99999.0
    corrupted.loc[corrupted["ts_start"] >= split_ts, "load_ctx"] = 99999.0
    corrupted.loc[corrupted["ts_start"] >= split_ts, "temp_ctx"] = 50.0
    s2 = FeederScaler.fit(corrupted[corrupted["ts_start"] < split_ts])

    assert s1.to_dict() == s2.to_dict()


def test_windows_never_cross_feeders_and_exclude_long_gaps(synthetic_tables):
    tables = {k: v.copy() for k, v in synthetic_tables.items()}
    # Drop a 6-hour contiguous block on F01 (> MAX_FILL_HOURS=2)
    f01_mask = tables["clean_load"]["feeder_id"] == "F01"
    drop_ts = sorted(tables["clean_load"].loc[f01_mask, "ts_start"].unique())[210:216]
    tables["clean_load"] = tables["clean_load"][
        ~(f01_mask & tables["clean_load"]["ts_start"].isin(drop_ts))
    ]

    panel = build_hourly_panel(**tables)
    scaler = FeederScaler.fit(panel)
    scaled = scaler.transform_panel(panel)
    ds = build_supervised_windows(scaled, scaler, weather_mode="none")

    meta = ds["meta"]
    assert len(meta) > 0
    # Every F01 window must never contain any dropped timestamp in its 24h target
    f01_meta = meta[meta["feeder_id"] == "F01"]
    drop_set = set(drop_ts)
    for _, row in f01_meta.iterrows():
        t0 = row["first_target_ts"]
        target_range = {t0 + pd.Timedelta(hours=h) for h in range(24)}
        assert target_range.isdisjoint(drop_set)


def test_ist_calendar_hour_alignment(synthetic_tables):
    panel = build_hourly_panel(**synthetic_tables)
    # 18:30 UTC is 00:00 IST next day
    row = panel[panel["ts_start"] == pd.Timestamp("2024-08-01 18:30:00+00:00")].iloc[0]
    assert int(row["hour_ist"]) == 0
    assert row["date_ist"] == "2024-08-02"


def test_naive_baseline_exact_lag_alignment(synthetic_tables):
    panel = build_hourly_panel(**synthetic_tables)
    scaler = FeederScaler.fit(panel)
    scaled = scaler.transform_panel(panel)
    ds = build_supervised_windows(scaled, scaler, weather_mode="none")

    fids = ds["meta"]["feeder_id"].to_numpy()
    yest = predict_same_hour_yesterday(ds["X_past"], scaler, fids)
    week = predict_same_hour_last_week(ds["X_past"], scaler, fids)

    # Synthetic data has exact 24h period -> both baselines should match y_raw closely
    m_y = compute_metrics(ds["y_raw"], yest, ds["y_mask"])
    m_w = compute_metrics(ds["y_raw"], week, ds["y_mask"])
    assert m_y["wape"] < 1e-4
    assert m_w["wape"] < 1e-4


def test_ridge_and_metrics_and_drift(synthetic_tables):
    panel = build_hourly_panel(**synthetic_tables)
    scaler = FeederScaler.fit(panel)
    scaled = scaler.transform_panel(panel)
    ds = build_supervised_windows(scaled, scaler, weather_mode="none")

    ridge = RidgeForecaster(alpha=1.0, num_feeders=2).fit(
        ds["X_past"], ds["X_future"], ds["feeder_idx"], ds["static_feats"], ds["y_norm"]
    )
    preds = ridge.predict_kw(
        ds["X_past"], ds["X_future"], ds["feeder_idx"], ds["static_feats"],
        scaler, ds["meta"]["feeder_id"].to_numpy(),
    )
    m = compute_metrics(ds["y_raw"], preds, ds["y_mask"])
    assert m["wape"] < 0.05
    assert skill_score(0.5, 1.0) == 0.5

    rng = np.random.default_rng(42)
    ref = rng.normal(0.0, 1.0, size=500)
    shifted = rng.normal(2.5, 1.0, size=500)
    assert population_stability_index(ref, shifted) > 0.25
    drift_res = check_drift_and_retrain(
        {"temp_c": ref}, {"temp_c": shifted}, recent_daily_wapes=[0.12, 0.13, 0.14], baseline_val_wape=0.05
    )
    assert drift_res["retrain_recommended"] is True
