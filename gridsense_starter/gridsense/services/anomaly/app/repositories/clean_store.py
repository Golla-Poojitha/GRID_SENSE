"""Save the clean tables to disk once, and load them back quickly.

Run once (from services/anomaly):   python -m app.repositories.clean_store
Then in any code:                   readings = load_clean("meter_readings")
"""
import hashlib
import json

import pandas as pd

from app.core import config
from app.repositories import data_loader as dl


def to_quarantine_rows(bad: pd.DataFrame) -> pd.DataFrame:
    """Shape rejected rows like the contract table: source_file, row_number, reason, raw_row."""
    if bad.empty:
        return pd.DataFrame(columns=["source_file", "row_number", "reason", "raw_row"])
    original = bad.drop(columns=["source_file", "row_number", "reason"])
    original = original.astype(object).where(original.notna(), None)   # blank -> null
    return pd.DataFrame({
        "source_file": bad["source_file"],
        "row_number": bad["row_number"],
        "reason": bad["reason"],
        "raw_row": [json.dumps(row) for row in original.to_dict("records")],
    })


def _input_fingerprint() -> str:
    """Deterministic fingerprint of the raw input files for idempotent run_id tracking."""
    h = hashlib.sha256()
    if config.DATA_RAW.exists():
        for path in sorted(config.DATA_RAW.rglob("*")):
            if path.is_file() and path.suffix in {".csv", ".gz"}:
                stat = path.stat()
                h.update(f"{path.name}:{stat.st_size}:{int(stat.st_mtime)}".encode("utf-8"))
    return h.hexdigest()[:16]


def build_clean_data() -> dict:
    """Run every cleaning function and save each clean table as a Parquet file in CLEAN_DIR."""
    started_at = pd.Timestamp.now(tz="UTC")
    config.CLEAN_DIR.mkdir(parents=True, exist_ok=True)

    print("Cleaning meters, feeders, labels, outages, holidays, complaints, crews ...")
    meters = dl.load_meters()
    feeders = dl.load_feeders()
    labels, inspections_bad = dl.load_inspections_with_quarantine(meters)
    outages = dl.load_outages()
    holidays = dl.load_holidays()
    complaints = dl.load_complaints()
    crews = dl.load_crews()

    print("Cleaning feeder load and weather ...")
    feeder_load, feeder_bad = dl.load_feeder_load(feeders)
    weather, weather_bad = dl.load_weather()

    print("Cleaning meter readings (about 30 seconds) ...")
    raw = dl.read_raw_readings()
    good, readings_bad = dl.validate_readings(raw, meters)
    good, dup_stats = dl.remove_duplicates(good)
    readings, gap_stats = dl.fill_short_gaps(good)
    readings = readings.drop(columns=["snapped"])

    quarantine = pd.concat(
        [to_quarantine_rows(b) for b in [readings_bad, feeder_bad, weather_bad, inspections_bad]],
        ignore_index=True,
    )
    staleness = dl.check_staleness(feeder_load, readings)

    tables = {
        "meters": meters, "feeders": feeders, "inspection_labels": labels, "outage_events": outages,
        "holidays": holidays, "complaints": complaints, "crews": crews,
        "clean_load": feeder_load, "weather": weather, "meter_readings": readings,
        "quarantine_rows": quarantine,
    }
    for name, df in tables.items():
        df.to_parquet(config.CLEAN_DIR / f"{name}.parquet", index=False)
        print(f"  saved {name:<18} {len(df):>10,} rows")

    finished_at = pd.Timestamp.now(tz="UTC")
    run_id = f"clean-{_input_fingerprint()}"
    run_record = pd.DataFrame([{
        "run_id": run_id,
        "status": "succeeded",
        "started_at": started_at,
        "finished_at": finished_at,
        "as_of": staleness["as_of"],
        "rows_in": int(len(raw)),
        "rows_written": int(len(readings)),
        "rows_quarantined": int(len(quarantine)),
        "stale_feeders": json.dumps(staleness["stale_feeders"]),
        "is_stale": bool(staleness["is_stale"]),
    }])
    runs_path = config.CLEAN_DIR / "pipeline_runs.parquet"
    if runs_path.exists():
        prev = pd.read_parquet(runs_path)
        prev = prev[prev["run_id"] != run_id]
        run_record = pd.concat([prev, run_record], ignore_index=True)
    run_record.to_parquet(runs_path, index=False)

    counts = {
        "run_id": run_id,
        "rows_read": len(raw), "quarantined": quarantine["reason"].value_counts().to_dict(),
        **dup_stats, **gap_stats, "rows_written": len(readings),
        "staleness": staleness,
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