"""End-to-end assertions for a completed Bronze -> Silver -> Gold Compose run."""

from __future__ import annotations

import os

import psycopg
import pytest
from azure.storage.blob import BlobServiceClient


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.fail("Set DATABASE_URL to the Compose PostgreSQL service before integration tests.")
    return value


def test_bronze_has_content_addressed_blob_manifest(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        total, bad_hashes, bad_paths, files_with_rows = connection.execute(
            """SELECT count(*),
                      count(*) FILTER (WHERE sha256 !~ '^[0-9a-f]{64}$'),
                      count(*) FILTER (WHERE blob_name = '' OR source_path = ''),
                      count(*) FILTER (WHERE raw_rows > 0)
               FROM bronze.files"""
        ).fetchone()
        raw_rows = connection.execute("SELECT count(*) FROM bronze.raw_rows").fetchone()[0]
        sample = connection.execute(
            "SELECT sha256, blob_name, size_bytes FROM bronze.files ORDER BY source_path LIMIT 1"
        ).fetchone()
    assert total > 0, "Bronze did not register any uploaded raw files"
    assert bad_hashes == 0
    assert bad_paths == 0
    assert files_with_rows > 0
    assert raw_rows > 0, "CSV contents were not materialized in the Bronze Postgres schema"
    connection_string = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
    if not connection_string:
        pytest.fail("Set AZURE_STORAGE_CONNECTION_STRING to verify the Bronze Blob object.")
    sha256, blob_name, size_bytes = sample
    container = BlobServiceClient.from_connection_string(connection_string).get_container_client(
        os.getenv("BLOB_CONTAINER", "gridsense-bronze")
    )
    properties = container.get_blob_client(blob_name).get_blob_properties()
    assert properties.size == size_bytes
    assert properties.metadata.get("sha256") == sha256


def test_silver_is_idempotent_and_has_a_candidate(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        row_count, duplicate_keys = connection.execute(
            """SELECT count(*), count(*) - count(DISTINCT (table_name, row_hash))
               FROM silver.records"""
        ).fetchone()
        bronze_sources = connection.execute(
            "SELECT count(*) FROM silver.records WHERE table_name LIKE '%csv%'"
        ).fetchone()[0]
        candidate_count, promoted_count = connection.execute(
            """SELECT count(*), count(*) FILTER (WHERE model_info->>'promotion' <> 'candidate_only')
               FROM silver.model_candidates"""
        ).fetchone()
    assert row_count > 0, "Silver has no normalized rows"
    assert bronze_sources > 0, "Silver did not consume Bronze Postgres rows"
    assert duplicate_keys == 0, "Silver replay created duplicate row keys"
    assert candidate_count > 0, "Silver did not train a versioned model candidate"
    assert promoted_count == 0, "Silver must not auto-promote a model candidate"


def test_gold_outputs_are_versioned_and_have_silver_candidates(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        output_count, missing_candidate_count, missing_version_count = connection.execute(
            """SELECT count(*),
                      count(*) FILTER (WHERE c.model_version IS NULL),
                      count(*) FILTER (WHERE g.model_version = '')
               FROM gold.model_outputs g
               LEFT JOIN silver.model_candidates c USING (model_version)"""
        ).fetchone()
    assert output_count > 0, "Gold has no model outputs"
    assert missing_candidate_count == 0, "Gold output references an unknown candidate"
    assert missing_version_count == 0, "Gold output is missing model provenance"
