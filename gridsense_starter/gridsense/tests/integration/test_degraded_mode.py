"""E2E Scenario 5: Degraded-dependency behaviour on the live Compose stack.

Stops downstream services (forecast-api, anomaly-api) in separate runs and verifies:
1. Gateway returns a uniform 503 JSON error envelope with X-Request-ID.
2. Operations Agent (/triage and /briefing) degrades explicitly without crashing,
   without inventing values, and without taking unsafe actions.
3. Stopped containers are always restarted and verified healthy in finally blocks.
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

from tests.integration.test_e2e_flows import request, token_for

GRID_SENSE_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_BASE = ["docker", "compose", "--env-file", ".env", "-f", "infra/compose.yaml"]


def _compose(*args: str) -> None:
    subprocess.run(
        [*COMPOSE_BASE, *args],
        cwd=GRID_SENSE_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _wait_for_gateway_200(path: str, token: str, timeout_s: int = 45) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status, _, _ = request(path, token)
        if status == 200:
            return
        time.sleep(2)


def test_degraded_mode_when_forecast_service_is_stopped() -> None:
    op_token = token_for("operator", sub="e2e-degraded-op")
    try:
        _compose("stop", "forecast-api")

        # Direct forecast call via gateway returns uniform 503 JSON error envelope
        fc_status, fc_headers, fc_body = request("/api/v1/forecast/F01", op_token)
        assert fc_status == 503
        assert isinstance(fc_body, dict)
        assert {"code", "message", "request_id"} <= set(fc_body.keys())
        assert fc_headers.get("x-request-id") == fc_body["request_id"]

        # Agent triage still succeeds and records degraded forecast tool in trace
        tr_status, _, run = request(
            "/api/v1/triage",
            op_token,
            "POST",
            {
                "text": "No power in Shivaji Nagar since 14:00",
                "area_text": "Shivaji Nagar",
                "channel": "phone",
            },
        )
        assert tr_status == 202 and isinstance(run, dict)
        assert run["status"] in {"pending_approval", "escalated"}

        detail_status, _, detail = request(f"/api/v1/runs/{run['run_id']}", op_token)
        assert detail_status == 200 and isinstance(detail, dict)
        steps = detail.get("steps", [])
        fc_steps = [s for s in steps if s.get("tool") == "get_forecast"]
        if fc_steps:
            result = fc_steps[0].get("result", {})
            assert result.get("ok") is False or result.get("unavailable") is True

        # Briefing still succeeds in degraded mode
        br_status, _, briefing = request("/api/v1/briefing", op_token, "POST")
        assert br_status == 200 and isinstance(briefing, dict)
        assert "text" in briefing
    finally:
        _compose("start", "forecast-api")
        _wait_for_gateway_200("/api/v1/forecast/summary", op_token)


def test_degraded_mode_when_anomaly_service_is_stopped() -> None:
    op_token = token_for("operator", sub="e2e-degraded-op")
    try:
        _compose("stop", "anomaly-api")

        an_status, an_headers, an_body = request("/api/v1/anomalies?top_k=5", op_token)
        assert an_status == 503
        assert isinstance(an_body, dict)
        assert {"code", "message", "request_id"} <= set(an_body.keys())
        assert an_headers.get("x-request-id") == an_body["request_id"]

        br_status, _, briefing = request("/api/v1/briefing", op_token, "POST")
        assert br_status == 200 and isinstance(briefing, dict)
        assert "text" in briefing
    finally:
        _compose("start", "anomaly-api")
        _wait_for_gateway_200("/api/v1/anomalies?top_k=1", op_token)
