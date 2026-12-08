"""Local Bronze upload worker: train an immutable challenger and compute feature PSI drift.

Never auto-promotes to champion.txt; promotion must pass the explicit model gate
(services/platform/app/model_gate.py) with named human approval.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg

DSN = os.environ["DATABASE_URL"]
MODEL_DIR = Path(os.getenv("MODEL_DIR", "/models"))
CLEAN_DIR = Path(os.getenv("CLEAN_DIR", "/app/clean"))
THRESHOLD = 0.05


def drift_exceeds_threshold(drift: float | None) -> bool:
    """Return True when feature PSI warrants a human-reviewed gate check (never auto-promotes)."""
    return drift is not None and drift > THRESHOLD


def should_promote(drift: float | None) -> bool:
    """Auto-promotion is forbidden by the GridSense model-release policy."""
    return False


def _psi(reference: pd.Series, candidate: pd.Series) -> float | None:
    ref = pd.to_numeric(reference, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna().to_numpy()
    cur = pd.to_numeric(candidate, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna().to_numpy()
    if len(ref) < 20 or len(cur) < 20:
        return None
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, 11)))
    if len(edges) < 3:
        return 0.0 if np.allclose(ref.mean(), cur.mean()) else None
    edges[0], edges[-1] = -np.inf, np.inf
    expected = np.histogram(ref, bins=edges)[0] / len(ref)
    actual = np.histogram(cur, bins=edges)[0] / len(cur)
    expected = np.clip(expected, 1e-6, None)
    actual = np.clip(actual, 1e-6, None)
    return float(np.sum((actual - expected) * np.log(actual / expected)))


def calculate_drift(reference_path: Path, candidate_path: Path) -> tuple[float | None, list[dict]]:
    if not reference_path.is_file() or not candidate_path.is_file():
        return None, []
    reference, candidate = pd.read_parquet(reference_path), pd.read_parquet(candidate_path)
    metrics = []
    for column in sorted(set(reference.columns) & set(candidate.columns)):
        value = _psi(reference[column], candidate[column])
        if value is not None:
            metrics.append({"feature": column, "psi": value})
    return (max((item["psi"] for item in metrics), default=None), metrics)


def claim_job():
    with psycopg.connect(DSN) as connection:
        row = connection.execute("""WITH next AS (
          SELECT run_id FROM platform.dataset_jobs WHERE status='queued' ORDER BY created_at
          FOR UPDATE SKIP LOCKED LIMIT 1)
          UPDATE platform.dataset_jobs j SET status='running',started_at=now()
          FROM next WHERE j.run_id=next.run_id
          RETURNING j.run_id,j.file_sha256,j.filename,j.champion_before""").fetchone()
        if row:
            return row
    return None


def process(job) -> None:
    run_id, digest, filename, _champion = job
    candidate_version = f"challenger-{digest[:16]}"
    pointer = MODEL_DIR / "champion.txt"
    configured = os.getenv("ANOMALY_MODEL_VERSION", "candidate-dev")
    before = pointer.read_text().strip() if pointer.exists() else configured
    snapshots = {}
    for name in ("anomaly_features.parquet", "anomaly_scores.parquet"):
        path = CLEAN_DIR / name
        if path.exists():
            backup = CLEAN_DIR / f".{name}.{run_id}.backup"
            shutil.copy2(path, backup)
            snapshots[path] = backup
    env = dict(os.environ, MODEL_VERSION=candidate_version, ANOMALY_MODEL_VERSION=before)
    try:
        subprocess.run([sys.executable, "/opt/medallion/run.py"], check=True, env=env)
        drift, features = calculate_drift(
            snapshots.get(CLEAN_DIR / "anomaly_features.parquet", Path("/missing")),
            CLEAN_DIR / "anomaly_features.parquet",
        )
        drift_flagged = drift_exceeds_threshold(drift)
        # Never auto-promote: keep champion.txt and live score snapshots unchanged.
        # Operators review the immutable challenger and promote explicitly via model_gate.py.
        after = before
        for target, backup in snapshots.items():
            shutil.copy2(backup, target)
        print(json.dumps({
            "event": "challenger_ready_for_gate",
            "run_id": run_id,
            "candidate_version": candidate_version,
            "champion_before": before,
            "champion_after": after,
            "drift": drift,
            "drift_flagged": drift_flagged,
            "auto_promoted": False,
        }), flush=True)
        with psycopg.connect(DSN) as connection:
            connection.execute("""UPDATE platform.dataset_jobs SET status='succeeded',drift=%s,drift_features=%s::jsonb,
              candidate_version=%s,champion_before=%s,champion_after=%s,finished_at=now(),error=NULL WHERE run_id=%s""",
              (drift, json.dumps(features), candidate_version, before, after, run_id))
    except Exception as exc:
        for target, backup in snapshots.items():
            if backup.exists():
                shutil.copy2(backup, target)
        with psycopg.connect(DSN) as connection:
            connection.execute("UPDATE platform.dataset_jobs SET status='failed',candidate_version=%s,champion_before=%s,error=%s,finished_at=now() WHERE run_id=%s",
                               (candidate_version, before, str(exc)[:1000], run_id))
        raise
    finally:
        for backup in snapshots.values():
            backup.unlink(missing_ok=True)


def main():
    while True:
        job = claim_job()
        if not job:
            time.sleep(3)
            continue
        try:
            process(job)
        except Exception as exc:
            print(json.dumps({"event": "dataset_job_failed", "run_id": job[0], "error": str(exc)}), flush=True)


if __name__ == "__main__":
    main()
