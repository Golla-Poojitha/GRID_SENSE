"""Save the clean tables to disk once, and load them back quickly.

Run once (from services/anomaly):   python -m app.repositories.clean_store
Then in any code:                   readings = load_clean("meter_readings")
"""
import json

import pandas as pd

from app.core import config
from app.repositories import data_loader as dl


def to_quarantine_rows(bad: pd.DataFrame) -> pd.DataFrame:
    """Shape rejected rows like the contract table: source_file, row_number, reason, raw_row."""
    original = bad.drop(columns=["source_file", "row_number", "reason"])
    original = original.astype(object).where(original.notna(), None)   # blank -> null
    return pd.DataFrame({
        "source_file": bad["source_file"],
        "row_number": bad["row_number"],
        "reason": bad["reason"],
        "raw_row": [json.dumps(row) for row in original.to_dict("records")],
    })


def build_clean_data() -> dict:
    """Run every cleaning function and save each clean table as a Parquet file in CLEAN_DIR."""
    config.CLEAN_DIR.mkdir(parents=True, exist_ok=True)

    print("Cleaning meters, feeders, labels, outages ...")
    meters = dl.load_meters()
    feeders = dl.load_feeders()
    labels = dl.load_inspections(meters)
    outages = dl.load_outages()

    print("Cleaning feeder load and weather ...")
    feeder_load, feeder_bad = dl.load_feeder_load(feeders)
    weather, weather_bad = dl.load_weather()

    print("Cleaning meter readings (about 30 seconds) ...")
    raw = dl.read_raw_readings()
    good, readings_bad = dl.validate_readings(raw, meters)
    good, dup_stats = dl.remove_duplicates(good)
    readings, gap_stats = dl.fill_short_gaps(good)
    readings = readings.drop(columns=["snapped"])

    quarantine = pd.concat([to_quarantine_rows(b) for b in [readings_bad, feeder_bad, weather_bad]],
                           ignore_index=True)

    tables = {
        "meters": meters, "feeders": feeders, "inspection_labels": labels, "outage_events": outages,
        "clean_load": feeder_load, "weather": weather, "meter_readings": readings,
        "quarantine_rows": quarantine,
    }
    for name, df in tables.items():
        df.to_parquet(config.CLEAN_DIR / f"{name}.parquet", index=False)
        print(f"  saved {name:<18} {len(df):>10,} rows")

    counts = {
        "rows_read": len(raw), "quarantined": quarantine["reason"].value_counts().to_dict(),
        **dup_stats, **gap_stats, "rows_written": len(readings),
    }
    print("Done. Clean data is in", config.CLEAN_DIR)
    return counts


def load_clean(name: str) -> pd.DataFrame:
    """Read one saved clean table, e.g. load_clean("meter_readings")."""
    path = config.CLEAN_DIR / f"{name}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run first: python -m app.repositories.clean_store")
    return pd.read_parquet(path)


if __name__ == "__main__":
    print(build_clean_data())