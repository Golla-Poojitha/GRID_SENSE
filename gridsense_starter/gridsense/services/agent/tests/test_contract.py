"""Contract tests verifying Operations Agent API matches contracts/api/agent.yaml."""
from __future__ import annotations

from pathlib import Path

import yaml

from tests.conftest import auth

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACT_PATH = REPO_ROOT / "contracts" / "api" / "agent.yaml"


def test_agent_contract_paths_are_implemented(client) -> None:
    spec = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    live_paths = set(client.get("/openapi.json").json()["paths"].keys())
    for contract_path in spec["paths"]:
        assert contract_path in live_paths, f"Missing contract path in Agent app: {contract_path}"


def test_agent_triage_runs_and_briefing_match_contract_fields(client) -> None:
    r_triage = client.post(
        "/api/v1/triage",
        json={
            "text": "No power in Shivaji Nagar since 14:00",
            "area_text": "Shivaji Nagar",
            "channel": "phone",
        },
        headers=auth(),
    )
    assert r_triage.status_code == 202
    run = r_triage.json()
    for required in ("run_id", "status", "priority_score"):
        assert required in run
    assert run["status"] in {"running", "pending_approval", "approved", "rejected", "escalated", "failed"}

    r_detail = client.get(f"/api/v1/runs/{run['run_id']}", headers=auth())
    assert r_detail.status_code == 200
    detail = r_detail.json()
    for required in ("run_id", "status", "steps", "plan", "priority_breakdown"):
        assert required in detail

    r_briefing = client.post("/api/v1/briefing", headers=auth())
    assert r_briefing.status_code == 200
    briefing = r_briefing.json()
    assert {"text", "sources"} <= set(briefing.keys())
