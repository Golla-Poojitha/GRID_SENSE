"""Write a local data-quality summary after the medallion pipeline completes."""

from __future__ import annotations

import os
import hashlib
from datetime import datetime, timezone
from pathlib import Path

import mlflow
import psycopg


def build_report(database_url: str) -> str:
    with psycopg.connect(database_url, connect_timeout=5) as connection:
        bronze_files, bronze_rows, bronze_duplicate_hashes, source_hashes = connection.execute(
            """SELECT (SELECT count(*) FROM bronze.files),
                      (SELECT count(*) FROM bronze.raw_rows),
                      (SELECT count(*) - count(DISTINCT sha256) FROM bronze.files),
                      coalesce((SELECT string_agg(sha256, '' ORDER BY sha256) FROM bronze.files), '')"""
        ).fetchone()
        silver_rows, silver_duplicates, quarantine_rows = connection.execute(
            """SELECT count(*), count(*) - count(DISTINCT (table_name, row_hash)),
                      count(*) FILTER (WHERE table_name = 'quarantine_rows')
               FROM silver.records"""
        ).fetchone()
        candidates = connection.execute("SELECT count(*) FROM silver.model_candidates").fetchone()[0]
        latest_candidate = connection.execute(
            "SELECT model_version, run_id, training_rows, training_confirmed FROM silver.model_candidates ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        gold_outputs, gold_missing_candidates = connection.execute(
            """SELECT count(*), count(*) FILTER (WHERE c.model_version IS NULL)
               FROM gold.model_outputs g LEFT JOIN silver.model_candidates c USING (model_version)"""
        ).fetchone()

    checks = {
        "Bronze content hashes are unique": bronze_duplicate_hashes == 0,
        "Silver canonical keys are unique": silver_duplicates == 0,
        "Gold output versions resolve to a Silver candidate": gold_missing_candidates == 0,
    }
    status = "PASS" if all(checks.values()) and bronze_files > 0 and silver_rows > 0 else "REVIEW"
    checked_at = datetime.now(timezone.utc).isoformat()
    lines = [
        "# Local GridSense data-quality report",
        "",
        f"- Status: **{status}**",
        f"- Generated (UTC): `{checked_at}`",
        "- Scope: counts and retry-safety checks only; no raw cell values are copied into this report.",
        "",
        "## Layer counts",
        "",
        "| Layer | Measure | Rows |",
        "|---|---|---:|",
        f"| Bronze | registered source files | {bronze_files} |",
        f"| Bronze | content-addressed raw rows | {bronze_rows} |",
        f"| Silver | canonical records | {silver_rows} |",
        f"| Silver | quarantined records | {quarantine_rows} |",
        f"| Silver | candidate model versions | {candidates} |",
        f"| Gold | model outputs | {gold_outputs} |",
        "",
        "## Checks",
        "",
    ]
    lines.extend(f"- [{'x' if passed else ' '}] {label}" for label, passed in checks.items())
    lines.extend([
        "",
        "Quarantine counts are reported as emitted by the Silver loader. Missing data remains missing; this report does not imply that missing hours were imputed.",
        "",
    ])
    report = "\n".join(lines)
    tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "")
    if tracking_uri:
        mlflow_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dataset_hash = hashlib.sha256(source_hashes.encode("ascii")).hexdigest()
        mlflow.set_tracking_uri(tracking_uri)
        mlflow.set_experiment("gridsense-medallion-pipeline")
        with mlflow.start_run(run_name=f"pipeline-{mlflow_stamp}"):
            mlflow.log_params({
                "code_revision": os.getenv("IMAGE_TAG", "local"),
                "dataset_sha256": dataset_hash,
                "source_files": str(bronze_files),
                "candidate_model_version": latest_candidate[0] if latest_candidate else "none",
                "candidate_run_id": latest_candidate[1] if latest_candidate else "none",
            })
            if latest_candidate:
                mlflow.log_params({
                    "training_rows": str(latest_candidate[2]),
                    "training_confirmed": str(latest_candidate[3]),
                })
            mlflow.log_metrics({
                "bronze_raw_rows": int(bronze_rows),
                "silver_records": int(silver_rows),
                "silver_quarantined_rows": int(quarantine_rows),
                "candidate_models": int(candidates),
                "gold_outputs": int(gold_outputs),
                "idempotency_checks_passed": float(all(checks.values())),
            })
            report_path = Path(os.getenv("QUALITY_REPORT_DIR", "docs/reports")) / "_mlflow-quality-report.md"
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(report, encoding="utf-8")
            mlflow.log_artifact(str(report_path), artifact_path="quality-reports")
            report_path.unlink(missing_ok=True)
    return report


def main() -> None:
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be set to generate a report")
    output_dir = Path(os.getenv("QUALITY_REPORT_DIR", "docs/reports"))
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_path = output_dir / f"local-data-quality-{stamp}.md"
    report = build_report(database_url)
    report_path.write_text(report, encoding="utf-8")
    print(f"Quality report written to {report_path}")
    if "Status: **PASS**" not in report:
        raise SystemExit("Data-quality checks require review; see the generated report")


if __name__ == "__main__":
    main()
