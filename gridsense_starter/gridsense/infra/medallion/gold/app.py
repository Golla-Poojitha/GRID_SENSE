"""Publish Silver's model scores to the versioned Gold output table."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import psycopg
import pyarrow.parquet as parquet


def wait_for_database(dsn: str) -> None:
    for attempt in range(60):
        try:
            with psycopg.connect(dsn, connect_timeout=3):
                return
        except psycopg.OperationalError:
            if attempt == 59:
                raise
            time.sleep(2)


def main() -> None:
    path = Path(os.getenv("CLEAN_DIR", "/app/clean")) / "anomaly_scores.parquet"
    if not path.is_file():
        raise FileNotFoundError(f"Silver scoring output is missing: {path}")
    dsn = os.environ["DATABASE_URL"]
    wait_for_database(dsn)

    with psycopg.connect(dsn) as connection:
        parquet_file = parquet.ParquetFile(path)
        for batch in parquet_file.iter_batches(batch_size=1000):
            records = batch.to_pylist()
            values = []
            for output in records:
                run_id = str(output["run_id"])
                meter_id = str(output["meter_id"])
                model_version = str(output["model_version"])
                values.append((run_id, meter_id, model_version,
                               json.dumps(output, default=str, allow_nan=False, separators=(",", ":"))))
            with connection.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO gold.model_outputs (run_id, item_id, model_version, output)
                       VALUES (%s, %s, %s, %s::jsonb)
                       ON CONFLICT (run_id, item_id) DO UPDATE SET
                         model_version = EXCLUDED.model_version, output = EXCLUDED.output""",
                    values,
                )
            connection.commit()
        total = connection.execute("SELECT count(*) FROM gold.model_outputs").fetchone()[0]
    print(json.dumps({"gold_outputs": total}))


if __name__ == "__main__":
    main()
