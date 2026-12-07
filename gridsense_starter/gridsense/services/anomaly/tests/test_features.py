import numpy as np
import pandas as pd

from app.services.features import FEATURE_COLUMNS, build_features, longest_zero_run


def _network_data():
    meter_rows = [
        {"meter_id": "M000001", "feeder_id": "F01", "category": "home", "sanctioned_kw": 2.0},
        {"meter_id": "M000002", "feeder_id": "F01", "category": "home", "sanctioned_kw": 2.0},
        {"meter_id": "M000003", "feeder_id": "F01", "category": "home", "sanctioned_kw": 2.0},
        {"meter_id": "M000004", "feeder_id": "F01", "category": "home", "sanctioned_kw": 2.0},
    ]
    meters = pd.DataFrame(meter_rows)
    feeders = pd.DataFrame([{"feeder_id": "F01", "zone": "Z1"}])
    start = pd.Timestamp("2024-01-01T00:00:00Z")
    hours = pd.date_range(start, periods=40 * 24, freq="h")
    pattern = np.array([0.35 + 0.12 * np.sin(2 * np.pi * (h % 24) / 24) for h in range(len(hours))])
    outage_start = start + pd.Timedelta(days=35, hours=5)
    outage_hours = {outage_start + pd.Timedelta(hours=i) for i in range(4)}
    records = []
    for meter_id in ("M000001", "M000002", "M000003"):
        for i, timestamp in enumerate(hours):
            if meter_id == "M000002":
                value = 0.0
            elif meter_id == "M000003" and timestamp in outage_hours:
                value = 0.0
            else:
                value = float(pattern[i] * (1.0 if meter_id == "M000001" else 0.92))
            records.append({"meter_id": meter_id, "ts_start": timestamp, "kwh": value, "is_estimated": False})
    readings = pd.DataFrame(records)
    clean_load = pd.DataFrame({"feeder_id": "F01", "ts_start": hours, "load_kw": pattern, "is_estimated": False})
    weather = pd.DataFrame({"zone": "Z1", "ts_start": hours, "temp_c": 20 + np.sin(np.arange(len(hours)) / 24), "humidity_pct": 50})
    outages = pd.DataFrame([{"feeder_id": "F01", "start_ts": outage_start, "end_ts": outage_start + pd.Timedelta(hours=4)}])
    return {"meter_readings": readings, "meters": meters, "feeders": feeders,
            "outage_events": outages, "clean_load": clean_load, "weather": weather}, outage_hours


def test_build_features_returns_all_meters_and_expected_columns_and_behaviour():
    data, _ = _network_data()
    as_of = data["meter_readings"]["ts_start"].max() + pd.Timedelta(hours=1)
    result = build_features(data, as_of)
    expected = {"meter_id", "feeder_id", "category", "as_of", "mean_kwh", *FEATURE_COLUMNS}
    assert len(result) == 4
    assert set(result.columns) == expected

    all_zero = result.set_index("meter_id").loc["M000002"]
    assert all_zero["load_factor"] == 0
    assert all_zero["zero_streak_max"] > 500
    assert pd.isna(all_zero["night_day_ratio"])

    empty = result.set_index("meter_id").loc["M000004"]
    assert empty["coverage"] == 0
    normal = result.set_index("meter_id").loc["M000001"]
    assert normal["coverage"] > 0.95
    assert 0.2 < normal["load_factor"] < 0.9
    assert normal["feeder_corr"] > 0.9
    assert normal["zero_streak_max"] == 0

    outage_meter = result.set_index("meter_id").loc["M000003"]
    assert outage_meter["zero_streak_max"] == 0


def test_longest_zero_run_counts_consecutive_zeros_and_missing_hour_breaks_run():
    start = pd.Timestamp("2024-01-01T00:00:00Z")
    continuous = pd.DataFrame({"ts_start": pd.date_range(start, periods=7, freq="h"),
                               "kwh": [0.5, 0, 0, 0, 0.4, 0, 0.3]})
    assert longest_zero_run(continuous) == 3
    gap = continuous.drop(index=3).reset_index(drop=True)
    assert longest_zero_run(gap) == 2
