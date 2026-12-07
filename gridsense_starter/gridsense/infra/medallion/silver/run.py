"""Materialize cleaned data in Postgres and train a versioned candidate model."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import psycopg
import pyarrow.parquet as parquet
from azure.storage.blob import BlobServiceClient


APP_ROOT = Path("/app")
RAW_DIR = Path(os.getenv("DATA_RAW", "/app/data/raw")).resolve()
CLEAN_DIR = Path(os.getenv("CLEAN_DIR", "/app/clean")).resolve()
MODEL_DIR = Path(os.getenv("MODEL_DIR", "/app/services/anomaly/models")).resolve()
GENERATED_MODEL_TABLES = {"anomaly_features", "anomaly_scores", "forecasts"}


def wait_for_database(dsn: str) -> None:
    for attempt in range(60):
        try:
            with psycopg.connect(dsn, connect_timeout=3):
                return
        except psycopg.OperationalError:
            if attempt == 59:
                raise
            time.sleep(2)


def download_bronze_files(dsn: str) -> None:
    service = BlobServiceClient.from_connection_string(os.environ["AZURE_STORAGE_CONNECTION_STRING"])
    container = service.get_container_client(os.getenv("BLOB_CONTAINER", "gridsense-bronze"))
    with psycopg.connect(dsn) as connection:
        files = connection.execute("SELECT source_path, blob_name FROM bronze.files ORDER BY source_path").fetchall()
    for source_path, blob_name in files:
        destination = (RAW_DIR / source_path).resolve()
        if not destination.is_relative_to(RAW_DIR):
            raise ValueError(f"Unsafe source path in bronze manifest: {source_path}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = container.get_blob_client(blob_name).download_blob()
        with destination.open("wb") as stream:
            data.readinto(stream)


def json_value(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    return str(value)


def invalid_inspection_rows(raw: pd.DataFrame, known_meter_ids: set[str]) -> pd.DataFrame:
    """Retain inspection rows the existing cleaner filters, with stable provenance."""
    meter_ids = raw.get("meter_id", pd.Series(index=raw.index, dtype="string")).astype("string").str.strip().str.upper()
    outcomes = raw.get("outcome", pd.Series(index=raw.index, dtype="string")).astype("string").str.strip().str.lower()
    inspected = pd.to_datetime(raw.get("inspected_on"), errors="coerce")
    reasons = pd.Series("", index=raw.index, dtype="string")
    reasons.loc[~meter_ids.isin(known_meter_ids)] = "UNKNOWN_METER"
    reasons.loc[(reasons == "") & ~outcomes.isin({"confirmed", "false_positive", "no_issue", "access_denied"})] = "UNKNOWN_OUTCOME"
    reasons.loc[(reasons == "") & inspected.isna()] = "BAD_TIMESTAMP"
    invalid = reasons != ""
    if not invalid.any():
        return pd.DataFrame(columns=["source_file", "row_number", "reason", "raw_row"])

    original_rows = raw.loc[invalid].astype(object).where(pd.notna(raw.loc[invalid]), None).to_dict("records")
    return pd.DataFrame({
        "source_file": "inspections.csv",
        "row_number": raw.index[invalid] + 2,
        "reason": reasons.loc[invalid].to_numpy(),
        "raw_row": [json.dumps(row, default=json_value, separators=(",", ":")) for row in original_rows],
    })


def append_inspection_quarantine() -> int:
    """Audit invalid inspections filtered by the Anomaly squad's cleaner."""
    source = RAW_DIR / "inspections.csv"
    if not source.is_file():
        return 0
    sys.path.insert(0, str(APP_ROOT))
    from app.repositories.data_loader import load_meters

    raw = pd.read_csv(source, dtype=str)
    known_meter_ids = set(load_meters()["meter_id"].dropna().astype(str).str.upper())
    rejected = invalid_inspection_rows(raw, known_meter_ids)
    if rejected.empty:
        return 0
    quarantine_path = CLEAN_DIR / "quarantine_rows.parquet"
    existing = pd.read_parquet(quarantine_path) if quarantine_path.is_file() else pd.DataFrame()
    combined = pd.concat([existing, rejected], ignore_index=True).drop_duplicates(
        subset=["source_file", "row_number"], keep="last"
    )
    combined.to_parquet(quarantine_path, index=False)
    return len(rejected)


def copy_bronze_rows_to_silver(dsn: str) -> int:
    """Normalize Bronze header/value pairs into Silver records, idempotently."""
    source = psycopg.connect(dsn)
    target = psycopg.connect(dsn)
    inserted = 0
    try:
        with source.cursor(name="bronze_to_silver") as reader:
            reader.execute(
                """SELECT f.source_path, r.file_sha256, r.row_number, r.payload
                   FROM bronze.raw_rows r JOIN bronze.files f ON f.sha256 = r.file_sha256
                   ORDER BY f.source_path, r.row_number"""
            )
            while True:
                rows = reader.fetchmany(1000)
                if not rows:
                    break
                values = []
                for source_path, file_sha, row_number, raw in rows:
                    fields = [str(name).strip() for name in raw.get("header", [])]
                    cells = raw.get("values", [])
                    record = {"source_path": source_path, "source_row": row_number}
                    for index, name in enumerate(fields):
                        record[name] = cells[index] if index < len(cells) else None
                    payload = json.dumps(record, default=json_value, allow_nan=False, separators=(",", ":"))
                    row_hash = hashlib.sha256(f"{file_sha}:{row_number}".encode("utf-8")).hexdigest()
                    values.append((source_path, row_hash, payload))
                with target.cursor() as writer:
                    writer.executemany(
                        """INSERT INTO silver.records (table_name, row_hash, payload)
                           VALUES (%s, %s, %s::jsonb) ON CONFLICT DO NOTHING""",
                        values,
                    )
                target.commit()
                inserted += len(values)
    finally:
        source.close()
        target.close()
    return inserted


def load_clean_rows_to_postgres(dsn: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    with psycopg.connect(dsn) as connection:
        # Remove artifacts written by older runs before these tables were
        # excluded. They are regenerated below and are not canonical inputs.
        connection.execute(
            "DELETE FROM silver.records WHERE table_name = ANY(%s)",
            (list(GENERATED_MODEL_TABLES),),
        )
        for table_path in sorted(CLEAN_DIR.glob("*.parquet")):
            table_name = table_path.stem
            # Model artifacts are regenerated by their owning batch jobs. They
            # are not canonical Silver source tables and may contain run times.
            if table_name in GENERATED_MODEL_TABLES:
                continue
            count = 0
            parquet_file = parquet.ParquetFile(table_path)
            for batch in parquet_file.iter_batches(batch_size=1000):
                records = batch.to_pylist()
                values = []
                for record in records:
                    payload = json.dumps(record, default=json_value, allow_nan=False, separators=(",", ":"))
                    row_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
                    values.append((table_name, row_hash, payload))
                with connection.cursor() as cursor:
                    cursor.executemany(
                        """INSERT INTO silver.records (table_name, row_hash, payload)
                           VALUES (%s, %s, %s::jsonb) ON CONFLICT DO NOTHING""",
                        values,
                    )
                connection.commit()
                count += len(records)
            counts[table_name] = count
    return counts


def train_candidate(dsn: str) -> None:
    sys.path.insert(0, str(APP_ROOT))
    from app.core import config
    from app.repositories.labels_repo import load_all_labels
    from app.repositories.model_store import save_model
    from app.services import models as model_logic
    from app.services.features import build_features, load_feature_data
    from app.services.scoring import BLEND_WEIGHTS, score_meters

    data = load_feature_data()
    as_of = pd.to_datetime(data["meter_readings"]["ts_start"], utc=True).max() + pd.Timedelta(hours=1)
    labels = load_all_labels()
    inspected = pd.to_datetime(labels["inspected_on"].astype(str), format="mixed", errors="coerce")
    if inspected.dt.tz is None:
        inspected = inspected.dt.tz_localize(config.LOCAL_TZ)
    labels = labels[inspected.dt.tz_convert("UTC") < as_of].copy()
    train = model_logic.training_table(data, labels, build_features)
    model = model_logic.fit_supervised(train)

    info = {
        "as_of": as_of,
        "scoring_features": model_logic.SCORING_FEATURES,
        "blend_weights": BLEND_WEIGHTS,
        "inspection_capacity": config.INSPECTION_CAPACITY,
        "training_inspections": len(train),
        "training_confirmed": int(train["label"].sum()) if len(train) else 0,
        "promotion": "candidate_only",
    }
    save_model(model, info, make_champion=False)

    features = build_features(data, as_of)
    scores = score_meters(features, model)
    run_id = f"{config.MODEL_VERSION}-{as_of:%Y%m%dT%H%M}"
    scores.insert(0, "run_id", run_id)
    scores["model_version"] = config.MODEL_VERSION
    scores["scored_at"] = pd.Timestamp.now(tz="UTC")
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    scores.to_parquet(CLEAN_DIR / "anomaly_scores.parquet", index=False)
    features.to_parquet(CLEAN_DIR / "anomaly_features.parquet", index=False)

    model_info = json.loads((MODEL_DIR / config.MODEL_VERSION / "model_info.json").read_text())
    with psycopg.connect(dsn) as connection:
        connection.execute(
            """INSERT INTO silver.model_candidates
               (model_version, run_id, data_as_of, training_rows, training_confirmed, model_info)
               VALUES (%s, %s, %s, %s, %s, %s::jsonb)
               ON CONFLICT (model_version) DO UPDATE SET
                 run_id = EXCLUDED.run_id, data_as_of = EXCLUDED.data_as_of,
                 training_rows = EXCLUDED.training_rows,
                 training_confirmed = EXCLUDED.training_confirmed,
                 model_info = EXCLUDED.model_info""",
            (config.MODEL_VERSION, run_id, as_of.to_pydatetime(), len(train), info["training_confirmed"],
             json.dumps(model_info, default=json_value)),
        )
        connection.commit()


def main() -> None:
    dsn = os.environ["DATABASE_URL"]
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    wait_for_database(dsn)
    download_bronze_files(dsn)
    bronze_row_count = copy_bronze_rows_to_silver(dsn)
    subprocess.run([sys.executable, "-m", "app.repositories.clean_store"], cwd=APP_ROOT, check=True)
    inspection_quarantine_count = append_inspection_quarantine()
    row_counts = load_clean_rows_to_postgres(dsn)
    train_candidate(dsn)
    print(json.dumps({"bronze_rows_materialized_in_silver": bronze_row_count,
                      "silver_clean_rows": row_counts,
                      "inspection_quarantined_rows": inspection_quarantine_count,
                      "candidate_trained": True}))


if __name__ == "__main__":
    main()
