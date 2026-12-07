"""Upload immutable raw files to Azure Blob and record a hash manifest in Postgres."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

import psycopg
from azure.core.exceptions import AzureError, ResourceExistsError
from azure.storage.blob import BlobServiceClient


def wait_for_database(dsn: str) -> None:
    for attempt in range(60):
        try:
            with psycopg.connect(dsn, connect_timeout=3):
                return
        except psycopg.OperationalError:
            if attempt == 59:
                raise
            time.sleep(2)


def checksum(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def iter_csv_rows(path: Path):
    opener = gzip.open if path.name.lower().endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8-sig", errors="replace", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        if not header:
            return
        for row_number, values in enumerate(reader, start=2):
            # Store raw cells as arrays so irregular rows are preserved for Silver validation.
            yield row_number, json.dumps({"header": header, "values": values}, separators=(",", ":"))


def main() -> None:
    root = Path(os.getenv("RAW_DATA_DIR", "/data/raw")).resolve()
    dsn = os.environ["DATABASE_URL"]
    connection_string = os.environ["AZURE_STORAGE_CONNECTION_STRING"]
    container_name = os.getenv("BLOB_CONTAINER", "gridsense-bronze")
    if not root.is_dir():
        raise FileNotFoundError(f"Raw data directory does not exist: {root}")

    wait_for_database(dsn)
    blob_service = BlobServiceClient.from_connection_string(connection_string)
    container = blob_service.get_container_client(container_name)
    for attempt in range(60):
        try:
            container.create_container()
            break
        except ResourceExistsError:
            break
        except AzureError:
            if attempt == 59:
                raise
            time.sleep(2)

    with psycopg.connect(dsn) as connection:
        for path in sorted(item for item in root.rglob("*") if item.is_file()):
            relative = path.relative_to(root).as_posix()
            digest, size = checksum(path)
            blob_name = f"{digest[:2]}/{digest}/{relative}"
            blob = container.get_blob_client(blob_name)
            try:
                with path.open("rb") as content:
                    blob.upload_blob(content, overwrite=False, metadata={"sha256": digest})
            except ResourceExistsError:
                # A retry reuses the existing content-addressed blob.
                pass
            connection.execute(
                """INSERT INTO bronze.files (sha256, source_path, blob_name, size_bytes)
                   VALUES (%s, %s, %s, %s) ON CONFLICT (sha256) DO NOTHING""",
                (digest, relative, blob_name, size),
            )
            connection.commit()

            # Read back from Blob before materializing raw rows in the Bronze database.
            with tempfile.NamedTemporaryFile(prefix="gridsense-blob-", suffix=path.suffix, delete=False) as temporary_file:
                blob_copy = Path(temporary_file.name)
                blob.download_blob().readinto(temporary_file)
            raw_row_count = 0
            if path.name.lower().endswith((".csv", ".csv.gz")):
                with connection.cursor() as cursor:
                    batch = []
                    for row_number, payload in iter_csv_rows(blob_copy):
                        batch.append((digest, row_number, payload))
                        if len(batch) == 1000:
                            cursor.executemany(
                                """INSERT INTO bronze.raw_rows (file_sha256, row_number, payload)
                                   VALUES (%s, %s, %s::jsonb) ON CONFLICT DO NOTHING""",
                                batch,
                            )
                            raw_row_count += len(batch)
                            batch.clear()
                            connection.commit()
                    if batch:
                        cursor.executemany(
                            """INSERT INTO bronze.raw_rows (file_sha256, row_number, payload)
                               VALUES (%s, %s, %s::jsonb) ON CONFLICT DO NOTHING""",
                            batch,
                        )
                        raw_row_count += len(batch)
                        connection.commit()
            connection.execute(
                "UPDATE bronze.files SET raw_rows = %s WHERE sha256 = %s",
                (raw_row_count, digest),
            )
            connection.commit()
            blob_copy.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
