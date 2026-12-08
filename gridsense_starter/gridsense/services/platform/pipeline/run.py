"""Platform data pipeline entrypoint: clean raw files -> Parquet -> optional PostgreSQL contract tables.

Run from repo root:
    python -m services.platform.pipeline.run
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
ANOMALY_DIR = REPO_ROOT / "services" / "anomaly"
if str(ANOMALY_DIR) not in sys.path:
    sys.path.insert(0, str(ANOMALY_DIR))

from app.core import config as anomaly_config  # noqa: E402
from app.repositories.clean_store import build_clean_data  # noqa: E402


def _clean_records(df: pd.DataFrame, cols: list[str]) -> list[tuple]:
    subset = df[cols].copy()
    subset = subset.astype(object).where(subset.notna(), None)
    return [tuple(row) for row in subset.itertuples(index=False, name=None)]


def sync_clean_tables_to_postgres(dsn: str, clean_dir: Path | None = None) -> dict[str, int]:
    """Idempotently upsert cleaned Parquet tables into the typed PostgreSQL contract tables."""
    import psycopg

    src = clean_dir or anomaly_config.CLEAN_DIR
    upserts: list[tuple[str, list[str], str]] = [
        (
            "feeders",
            ["feeder_id", "zone", "rated_kw", "area_type", "areas"],
            "INSERT INTO feeders (feeder_id, zone, rated_kw, area_type, areas) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (feeder_id) DO UPDATE SET zone=EXCLUDED.zone, rated_kw=EXCLUDED.rated_kw, "
            "area_type=EXCLUDED.area_type, areas=EXCLUDED.areas",
        ),
        (
            "meters",
            ["meter_id", "feeder_id", "category", "sanctioned_kw", "install_date", "locality"],
            "INSERT INTO meters (meter_id, feeder_id, category, sanctioned_kw, install_date, locality) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (meter_id) DO UPDATE SET feeder_id=EXCLUDED.feeder_id, category=EXCLUDED.category, "
            "sanctioned_kw=EXCLUDED.sanctioned_kw, install_date=EXCLUDED.install_date, locality=EXCLUDED.locality",
        ),
        (
            "clean_load",
            ["feeder_id", "ts_start", "load_kw", "is_estimated"],
            "INSERT INTO clean_load (feeder_id, ts_start, load_kw, is_estimated) "
            "VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (feeder_id, ts_start) DO UPDATE SET load_kw=EXCLUDED.load_kw, is_estimated=EXCLUDED.is_estimated",
        ),
        (
            "weather",
            ["zone", "ts_start", "temp_c", "humidity_pct"],
            "INSERT INTO weather (zone, ts_start, temp_c, humidity_pct) "
            "VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (zone, ts_start) DO UPDATE SET temp_c=EXCLUDED.temp_c, humidity_pct=EXCLUDED.humidity_pct",
        ),
        (
            "holidays",
            ["day", "name", "note"],
            "INSERT INTO holidays (day, name, note) VALUES (%s, %s, %s) "
            "ON CONFLICT (day) DO UPDATE SET name=EXCLUDED.name, note=EXCLUDED.note",
        ),
        (
            "outage_events",
            ["event_id", "feeder_id", "start_ts", "end_ts", "cause", "planned"],
            "INSERT INTO outage_events (event_id, feeder_id, start_ts, end_ts, cause, planned) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (event_id) DO UPDATE SET end_ts=EXCLUDED.end_ts, cause=EXCLUDED.cause, planned=EXCLUDED.planned",
        ),
        (
            "inspection_labels",
            ["inspection_id", "meter_id", "inspected_on", "outcome", "inspector"],
            "INSERT INTO inspection_labels (inspection_id, meter_id, inspected_on, outcome, inspector) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (inspection_id) DO NOTHING",
        ),
        (
            "complaints",
            ["complaint_id", "received_ts", "channel", "consumer_ref", "area_text", "text"],
            "INSERT INTO complaints (complaint_id, received_ts, channel, consumer_ref, area_text, text) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (complaint_id) DO NOTHING",
        ),
        (
            "crews",
            ["crew_id", "zone", "skill", "status", "base"],
            "INSERT INTO crews (crew_id, zone, skill, status, base) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (crew_id) DO UPDATE SET zone=EXCLUDED.zone, skill=EXCLUDED.skill, status=EXCLUDED.status, base=EXCLUDED.base",
        ),
    ]

    counts: dict[str, int] = {}
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            for name, cols, sql in upserts:
                path = src / f"{name}.parquet"
                if not path.is_file():
                    continue
                df = pd.read_parquet(path)
                if df.empty or not set(cols).issubset(df.columns):
                    counts[name] = 0
                    continue
                rows = _clean_records(df, cols)
                cur.executemany(sql, rows)
                counts[name] = len(rows)
        conn.commit()
    return counts


def run_pipeline(sync_postgres: bool = True) -> dict:
    """Execute cleaning -> Parquet -> optional PostgreSQL contract-table upsert."""
    summary = build_clean_data()
    dsn = os.getenv("DATABASE_URL", "").strip()
    if sync_postgres and dsn:
        summary["postgres_synced"] = sync_clean_tables_to_postgres(dsn)
    return summary


if __name__ == "__main__":
    print(json.dumps(run_pipeline(), indent=2, default=str))
