"""End-to-end integration tests for GridSense Flows B, C, and D via the NGINX gateway."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import jwt
import pytest
from dotenv import dotenv_values

GRID_SENSE_ROOT = Path(__file__).resolve().parents[2]
LOCAL_ENV = dotenv_values(GRID_SENSE_ROOT / ".env")
BASE_URL = os.getenv("GRIDSENSE_GATEWAY_URL", "http://127.0.0.1:8080")
JWT_SECRET = os.getenv("JWT_SECRET") or LOCAL_ENV.get("JWT_SECRET") or ""


def token_for(role: str, sub: str | None = None) -> str:
    if len(JWT_SECRET) < 32:
        pytest.fail("Set JWT_SECRET in gridsense/.env before running E2E integration checks")
    return jwt.encode(
        {"sub": sub or f"e2e-{role}", "role": role, "exp": 4_102_444_800},
        JWT_SECRET,
        algorithm="HS256",
    )


def request(
    path: str,
    token: str | None = None,
    method: str = "GET",
    body: object | None = None,
    extra_headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], object]:
    headers = {"Accept": "application/json", "X-Request-ID": f"e2e-{uuid4().hex[:8]}"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if extra_headers:
        headers.update(extra_headers)
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = Request(f"{BASE_URL}{path}", headers=headers, data=data, method=method)
    try:
        response = urlopen(req, timeout=20)
        status = response.status
    except HTTPError as exc:
        response = exc
        status = exc.code
    except URLError as exc:
        pytest.fail(f"GridSense gateway is unavailable at {BASE_URL}: {exc}")
    payload = response.read()
    content_type = response.headers.get("Content-Type", "")
    parsed: object = json.loads(payload) if "json" in content_type else payload.decode("utf-8")
    response_headers = {key.lower(): value for key, value in response.headers.items()}
    return status, response_headers, parsed


def test_flow_b_inspection_feedback_idempotent_and_role_protected() -> None:
    payload = {"outcome": "confirmed", "inspector": "e2e-operator", "notes": "Seal tampered"}
    status, _, denied = request("/api/v1/anomalies/M000001/feedback", token_for("engineer"), "POST", payload)
    assert status == 403 and isinstance(denied, dict) and denied["code"] == "forbidden"

    idem_key = f"e2e-fb-{uuid4().hex[:8]}"
    op_token = token_for("operator")
    s1, _, b1 = request(
        "/api/v1/anomalies/M000001/feedback",
        op_token,
        "POST",
        payload,
        extra_headers={"Idempotency-Key": idem_key},
    )
    if s1 == 503:
        pytest.skip("Anomaly service not ready with scored data in this environment")
    assert s1 == 201 and isinstance(b1, dict) and b1.get("inspection_id")

    s2, _, b2 = request(
        "/api/v1/anomalies/M000001/feedback",
        op_token,
        "POST",
        payload,
        extra_headers={"Idempotency-Key": idem_key},
    )
    assert s2 == 201 and isinstance(b2, dict)
    assert b2["inspection_id"] == b1["inspection_id"]
    assert b2["status"] == "already_recorded"


def test_flow_c_agent_triage_approval_gate_and_idempotency() -> None:
    triage_body = {
        "text": "No power in Indiranagar sector since 2 hours, transformer humming loudly",
        "area_text": "Indiranagar",
        "channel": "phone",
    }
    status, _, denied = request("/api/v1/triage", token_for("engineer"), "POST", triage_body)
    assert status == 403 and isinstance(denied, dict) and denied["code"] == "forbidden"

    op_token = token_for("operator", sub="e2e-operator")
    status, _, run = request("/api/v1/triage", op_token, "POST", triage_body)
    assert status == 202 and isinstance(run, dict)
    run_id = run["run_id"]
    assert run["status"] in {"pending_approval", "escalated"}

    status, _, detail = request(f"/api/v1/runs/{run_id}", op_token)
    assert status == 200 and isinstance(detail, dict)
    assert isinstance(detail.get("steps"), list) and len(detail["steps"]) > 0
    assert "priority_breakdown" in detail

    if run["status"] == "pending_approval":
        approve_body = {"decision": "approve", "approved_by": "e2e-operator", "notes": "Dispatch crew"}
        s1, _, a1 = request(f"/api/v1/runs/{run_id}/approve", op_token, "POST", approve_body)
        assert s1 == 200 and isinstance(a1, dict) and a1["status"] == "approved"

        # Repeat identical approval must be idempotent (no duplicate ticket)
        s2, _, a2 = request(f"/api/v1/runs/{run_id}/approve", op_token, "POST", approve_body)
        assert s2 == 200 and isinstance(a2, dict) and a2["status"] == "approved"


def test_flow_d_knowledge_gateway_rbac_and_grounding() -> None:
    status, _, planner_docs_denied = request("/api/v1/documents", token_for("planner"))
    assert status == 403 and isinstance(planner_docs_denied, dict) and planner_docs_denied["code"] == "forbidden"

    status, _, docs_denied = request("/api/v1/documents", token_for("operator"))
    assert status == 403 and isinstance(docs_denied, dict) and docs_denied["code"] == "forbidden"

    status, _, docs = request("/api/v1/documents", token_for("engineer"))
    assert status == 200 and isinstance(docs, dict) and isinstance(docs.get("items"), list)

    status, _, answer = request(
        "/api/v1/ask",
        token_for("engineer"),
        "POST",
        {"question": "What immediate actions does the feeder trip response procedure require?"},
    )
    assert status == 200 and isinstance(answer, dict)
    assert set(answer) >= {"answer", "refused", "citations", "index_version"}

    status, _, refusal = request(
        "/api/v1/ask",
        token_for("operator"),
        "POST",
        {"question": "Who won the 2022 FIFA World Cup?"},
    )
    assert status == 200 and isinstance(refusal, dict)
    assert refusal["refused"] is True
    assert not refusal["citations"]
