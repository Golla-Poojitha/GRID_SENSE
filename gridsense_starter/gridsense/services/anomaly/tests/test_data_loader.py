import gzip

import pandas as pd
import numpy as np

from app.core import config
from app.repositories import data_loader as dl


def test_parse_timestamps_converts_utc_and_ist_and_marks_snaps():
    values = pd.Series([
        "2024-01-01T00:00:00+05:30",
        "2023-12-31T18:30:00Z",
        "01/01/2024 00:00",
        "2024-01-01 00:00",
    ])
    parsed, snapped = dl.parse_timestamps(values)
    expected = pd.Timestamp("2023-12-31 18:30:00Z")
    assert parsed.tolist() == [expected] * 4
    assert snapped.tolist() == [False] * 4

    parsed, snapped = dl.parse_timestamps(pd.Series(["02/03/2024 10:00"]))
    assert parsed.iloc[0] == pd.Timestamp("2024-03-02 04:30:00Z")
    assert bool(snapped.iloc[0]) is False

    parsed, snapped = dl.parse_timestamps(pd.Series(["2024-01-01T05:45:00+05:30", "rubbish"]))
    assert parsed.iloc[0] == pd.Timestamp("2023-12-31 23:30:00Z")
    assert bool(snapped.iloc[0]) is True
    assert pd.isna(parsed.iloc[1])


def test_normalise_id():
    assert dl.normalise_id(pd.Series([" m000123 "])).iloc[0] == "M000123"


def test_validate_readings_quarantines_each_rule_and_keeps_raw_values():
    meters = pd.DataFrame({
        "meter_id": ["M000001"],
        "sanctioned_kw": [1.0],
        "install_date": [pd.Timestamp("2020-01-01")],
    })
    rows = [
        ("M000001", "2024-01-01 01:00", "-0.1", "kWh", "", "negative-source", 2),
        ("M000001", "2024-01-01 02:00", "not-a-number", "kWh", "", "missing-source", 3),
        ("M000001", "2024-01-01 03:00", "3.1", "kWh", "", "limit-source", 4),
        ("M000001", "2024-01-01 04:00", "1", "MJ", "", "unit-source", 5),
        ("M999999", "2024-01-01 05:00", "1", "kWh", "", "meter-source", 6),
        ("M000001", "rubbish", "1", "kWh", "", "timestamp-source", 7),
        ("M000001", "2019-12-31 23:00", "1", "kWh", "", "install-source", 8),
        ("M000001", "2024-01-01 06:00", "0.5", "kWh", "", "good-source", 9),
        (" m000001", "2024-01-01 07:00", "600", "Wh", "", "wh-source", 10),
        ("M000001", "2024-01-01 08:00", "0.4", "kWh", "E", "estimated-source", 11),
    ]
    raw = pd.DataFrame(rows, columns=["meter_id", "reading_ts", "value", "unit", "quality", "source_file", "row_number"])
    good, bad = dl.validate_readings(raw, meters)

    assert bad.set_index("source_file")["reason"].to_dict() == {
        "negative-source": "NEGATIVE", "missing-source": "MISSING_VALUE",
        "limit-source": "ABOVE_LIMIT", "unit-source": "UNKNOWN_UNIT",
        "meter-source": "UNKNOWN_METER", "timestamp-source": "BAD_TIMESTAMP",
        "install-source": "BEFORE_INSTALL",
    }
    assert good["kwh"].tolist() == [0.5, 0.6, 0.4]
    assert good["meter_id"].tolist() == ["M000001"] * 3
    assert good["is_estimated"].tolist() == [False, False, True]
    assert bad.loc[bad["source_file"] == "negative-source", "value"].iloc[0] == "-0.1"
    assert bad.loc[bad["source_file"] == "timestamp-source", "reading_ts"].iloc[0] == "rubbish"


def test_remove_duplicates_keeps_last_copy_and_counts_disagreement():
    time = pd.Timestamp("2024-01-01T00:00:00Z")
    rows = pd.DataFrame([
        {"meter_id": "M000001", "ts_start": time, "kwh": 0.2, "source": "first"},
        {"meter_id": "M000001", "ts_start": time, "kwh": 0.3, "source": "last"},
    ])
    result, stats = dl.remove_duplicates(rows)
    assert result.iloc[0]["source"] == "last"
    assert stats == {"duplicates_removed": 1, "duplicates_disagreeing": 1}


def test_fill_short_gaps_interpolates_but_keeps_long_gaps_missing():
    start = pd.Timestamp("2024-01-01T00:00:00Z")
    short = pd.DataFrame([
        {"meter_id": "M000001", "ts_start": start + pd.Timedelta(hours=h), "kwh": k, "is_estimated": False, "snapped": False}
        for h, k in [(0, 0.30), (1, 0.30), (4, 0.60)]
    ])
    filled, stats = dl.fill_short_gaps(short)
    np.testing.assert_allclose(filled["kwh"].tolist(), [0.30, 0.30, 0.40, 0.50, 0.60])
    assert filled["is_estimated"].tolist() == [False, False, True, True, False]
    assert stats == {"hours_filled": 2, "long_gaps": 0, "long_gap_hours": 0}

    long = pd.DataFrame([
        {"meter_id": "M000002", "ts_start": start + pd.Timedelta(hours=h), "kwh": k, "is_estimated": False, "snapped": False}
        for h, k in [(0, 0.30), (1, 0.30), (5, 0.60)]
    ])
    retained, stats = dl.fill_short_gaps(long)
    assert retained["ts_start"].tolist() == [start, start + pd.Timedelta(hours=1), start + pd.Timedelta(hours=5)]
    assert not retained["kwh"].eq(0).any()
    assert stats == {"hours_filled": 0, "long_gaps": 1, "long_gap_hours": 3}


def test_load_weather_converts_units_quarantines_ranges_and_assumes_ist(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_RAW", tmp_path)
    source = tmp_path / "weather_raw.csv.gz"
    data = pd.DataFrame([
        {"zone": " Z1 ", "timestamp": "2024-01-01 00:00", "temp": "86", "unit": "F", "humidity_pct": "50"},
        {"zone": "Z1", "timestamp": "2024-01-01 01:00", "temp": "70", "unit": "C", "humidity_pct": "140"},
    ])
    data.to_csv(source, index=False, compression="gzip")
    clean, bad = dl.load_weather()
    assert len(clean) == 1
    assert clean.iloc[0]["temp_c"] == 30
    assert clean.iloc[0]["ts_start"] == pd.Timestamp("2023-12-31 18:30:00Z")
    assert clean.iloc[0]["zone"] == "Z1"
    assert bad.iloc[0]["reason"] == "OUT_OF_RANGE"
    assert bad.iloc[0]["temp"] == "70"


def test_load_feeder_load_interpolates_short_gaps_and_keeps_zero_outages(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_RAW", tmp_path)
    feeders = pd.DataFrame([{"feeder_id": "F01", "zone": "Z1", "rated_kw": 100.0, "area_type": "urban", "areas": "A"}])
    raw = pd.DataFrame([
        {"feeder_id": " f01 ", "timestamp": "2024-01-01 00:00", "load_kw": "10", "unit": "kW"},
        {"feeder_id": "F01", "timestamp": "2024-01-01 02:00", "load_kw": "30", "unit": "kW"},  # 1h gap -> interpolated to 20
        {"feeder_id": "F01", "timestamp": "2024-01-01 03:00", "load_kw": "0", "unit": "kW"},   # real outage kept
        {"feeder_id": "F01", "timestamp": "2024-01-01 04:00", "load_kw": "-5", "unit": "kW"},  # negative -> quarantined
        {"feeder_id": "F01", "timestamp": "2024-01-01 05:00", "load_kw": "250", "unit": "kW"}, # >2x rated -> quarantined
    ])
    raw.to_csv(tmp_path / "feeder_load_raw.csv.gz", index=False, compression="gzip")
    clean, bad = dl.load_feeder_load(feeders)
    assert set(bad["reason"]) == {"NEGATIVE", "ABOVE_LIMIT"}
    assert len(clean) == 4
    assert clean["load_kw"].tolist() == [10.0, 20.0, 30.0, 0.0]
    assert clean["is_estimated"].tolist() == [False, True, False, False]


def test_load_inspections_with_quarantine_and_staleness(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_RAW", tmp_path)
    meters = pd.DataFrame([{"meter_id": "M000001"}])
    pd.DataFrame([
        {"inspection_id": "I1", "meter_id": "M000001", "inspected_on": "2024-05-01", "outcome": "confirmed", "inspector": "A"},
        {"inspection_id": "I2", "meter_id": "M999999", "inspected_on": "2024-05-01", "outcome": "confirmed", "inspector": "A"},
        {"inspection_id": "I3", "meter_id": "M000001", "inspected_on": "2024-05-01", "outcome": "mystery", "inspector": "A"},
    ]).to_csv(tmp_path / "inspections.csv", index=False)
    clean, bad = dl.load_inspections_with_quarantine(meters)
    assert len(clean) == 1 and clean.iloc[0]["inspection_id"] == "I1"
    assert set(bad["reason"]) == {"UNKNOWN_METER", "UNKNOWN_OUTCOME"}

    t0 = pd.Timestamp("2024-09-30T17:30:00Z")
    fl = pd.DataFrame([
        {"feeder_id": "F01", "ts_start": t0, "load_kw": 50.0},
        {"feeder_id": "F02", "ts_start": t0 - pd.Timedelta(hours=48), "load_kw": 40.0},
    ])
    st = dl.check_staleness(fl, pd.DataFrame(columns=["ts_start"]))
    assert st["is_stale"] is True
    assert st["stale_feeders"] == ["F02"]
    assert st["as_of"] == (t0 + pd.Timedelta(hours=1)).isoformat()
