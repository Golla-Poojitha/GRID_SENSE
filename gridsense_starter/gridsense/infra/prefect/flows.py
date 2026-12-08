"""Prefect flows for GridSense readiness, data ingestion/validation, and freshness-gated scoring."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

from prefect import flow, task

REPO_ROOT = Path(__file__).resolve().parents[2]


@task(retries=2, retry_delay_seconds=5, timeout_seconds=15)
def check_platform_readiness() -> dict[str, str]:
    url = os.getenv("PLATFORM_READY_URL", "http://platform-api:8000/ready")
    with urlopen(url, timeout=5) as response:
        payload = json.loads(response.read().decode("utf-8"))
        if response.status != 200 or payload.get("status") != "ready":
            raise RuntimeError("Platform API dependencies are not ready")
        return payload


@task(retries=1, retry_delay_seconds=5, timeout_seconds=30)
def check_all_services_ready() -> dict[str, str]:
    """Check /ready across all five GridSense FastAPI services."""
    targets = {
        "platform": os.getenv("PLATFORM_READY_URL", "http://platform-api:8000/ready"),
        "anomaly": os.getenv("ANOMALY_READY_URL", "http://anomaly-api:8000/ready"),
        "forecast": os.getenv("FORECAST_READY_URL", "http://forecast-api:8000/ready"),
        "knowledge": os.getenv("KNOWLEDGE_READY_URL", "http://knowledge-api:8000/ready"),
        "agent": os.getenv("AGENT_READY_URL", "http://agent-api:8000/ready"),
    }
    statuses: dict[str, str] = {}
    for name, url in targets.items():
        try:
            with urlopen(url, timeout=5) as resp:
                statuses[name] = "ready" if resp.status == 200 else f"http_{resp.status}"
        except Exception as exc:
            statuses[name] = f"unavailable:{type(exc).__name__}"
    return statuses


@task(retries=2, retry_delay_seconds=15, timeout_seconds=300)
def run_data_cleaning_task() -> dict:
    """Idempotent raw -> quarantine/clean pipeline with demo-clock staleness check."""
    proc = subprocess.run(
        [sys.executable, "-m", "services.platform.pipeline.run"],
        cwd=str(REPO_ROOT),
        check=True,
        capture_output=True,
        text=True,
    )
    lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    return json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {"raw_output": proc.stdout[-500:]}


@task(retries=1, retry_delay_seconds=10, timeout_seconds=300)
def run_downstream_scoring_task(staleness: dict) -> dict[str, str]:
    """Trigger anomaly scoring (no auto-promotion) and forecast batch only when data is fresh."""
    if staleness.get("is_stale"):
        return {"skipped": "true", "reason": f"Stale feeders detected: {staleness.get('stale_feeders')}"}

    subprocess.run(
        [sys.executable, "-m", "app.services.scoring"],
        cwd=str(REPO_ROOT / "services" / "anomaly"),
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [sys.executable, "scripts/run_batch.py"],
        cwd=str(REPO_ROOT / "services" / "forecast"),
        check=True,
        capture_output=True,
        text=True,
    )
    return {"skipped": "false", "anomaly_scoring": "completed", "forecast_batch": "completed"}


@flow(name="gridsense-platform-readiness", log_prints=True)
def platform_readiness() -> dict[str, str]:
    result = check_platform_readiness()
    print(f"Platform readiness: {result.get('status')}")
    return result


@flow(name="gridsense-operational-pipeline", log_prints=True)
def operational_pipeline() -> dict:
    """End-to-end orchestrated Flow A: clean -> staleness gate -> anomaly scoring + forecast batch."""
    services = check_all_services_ready()
    clean_summary = run_data_cleaning_task()
    staleness = clean_summary.get("staleness", {"is_stale": False})
    downstream = run_downstream_scoring_task(staleness)
    summary = {"services": services, "clean": clean_summary, "downstream": downstream}
    print(json.dumps(summary, default=str))
    return summary
