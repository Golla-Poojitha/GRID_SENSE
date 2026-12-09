from __future__ import annotations

from types import SimpleNamespace

from fastapi import HTTPException

from app.services import skill_runtime
from app.api.v1.chat import _plain_text_reply, _redact_secret_like_output


def test_feeder_filter_accepts_feeder_number_and_id() -> None:
    assert skill_runtime._feeder_filter("show feeder 06") == "F06"
    assert skill_runtime._feeder_filter("what is F6 load") == "F06"
    assert skill_runtime._feeder_filter("show every feeder") is None


def test_operations_runbook_verification_does_not_depend_on_llm() -> None:
    guide = "operations:use pending_approval confirm decisions through the gateway"
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        index_store=SimpleNamespace(
            is_ready=True,
            documents=[{"doc_id": "AGENTIC-OPS-01", "title": "Ops Runbook", "status": "current"}],
            chunks=[SimpleNamespace(doc_id="AGENTIC-OPS-01", status="current", text=guide)],
        ),
        llm_client=None,
    )))

    result = skill_runtime._operation_runbook(request)

    assert result["available"] is True
    assert result["citations"] == [{"document": "Ops Runbook", "page": 1}]


def test_operations_runbook_verification_fails_closed_if_guide_is_missing() -> None:
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        index_store=SimpleNamespace(is_ready=True, documents=[], chunks=[]),
        llm_client=None,
    )))

    result = skill_runtime._operation_runbook(request)

    assert result["available"] is False
    assert result["citations"] == []


def test_anomaly_skill_can_fetch_all_rows_filtered_to_feeder(monkeypatch) -> None:
    calls = []

    def fake_gateway(_request, method, path, body=None):
        calls.append((method, path))
        return {"items": [], "model_version": "test-model"}

    monkeypatch.setattr(skill_runtime, "_gateway_call", fake_gateway)
    results, sources = skill_runtime.execute_active_skills(
        request=object(), query="Show all anomaly flags for feeder 06",
        active=["anomaly_assessment"],
        user={"permissions": ["anomaly:read"]},
    )
    assert calls == [("GET", "/api/v1/anomalies?top_k=600&feeder_id=F06")]
    assert results["anomalies"]["model_version"] == "test-model"
    assert sources == ["anomalies"]


def test_inactive_permission_cannot_run_skill() -> None:
    try:
        skill_runtime.execute_active_skills(
            request=object(), query="List forecasts", active=["forecast_assessment"],
            user={"permissions": ["knowledge:ask"]},
        )
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("a skill outside the user's RBAC permissions must be rejected")


def test_triage_is_not_started_for_a_question_about_triage(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(skill_runtime, "_gateway_call", lambda *args, **kwargs: calls.append(args) or {})
    results, _ = skill_runtime.execute_active_skills(
        request=object(), query="What does operations triage mean?", active=["operations_triage"],
        user={"permissions": ["operations:use"]},
    )
    assert calls == []
    assert results == {}


def test_triage_asks_for_missing_issue_and_location_then_uses_user_answer(monkeypatch) -> None:
    calls = []
    workflow = {}
    monkeypatch.setattr(skill_runtime, "_operation_runbook", lambda _request: {"available": True, "citations": []})
    monkeypatch.setattr(skill_runtime, "_gateway_call", lambda *args, **kwargs: calls.append((args, kwargs)) or
                        {"run_id": "RUN-012345abcdef", "status": "pending_approval"})
    user = {"sub": "op-1", "permissions": ["operations:use", "operations:approve"]}

    results, _ = skill_runtime.execute_active_skills(
        request=object(), query="Prepare an operations triage", active=["operations_triage"], user=user, workflow=workflow,
    )
    assert results["operations_triage"]["state"] == "needs_clarification"
    assert "what happened" in results["operations_triage"]["question"]
    assert not calls

    results, _ = skill_runtime.execute_active_skills(
        request=object(), query="No power at Harbour Road", active=["operations_triage"], user=user, workflow=workflow,
    )
    assert results["operations_triage"]["run"]["status"] == "pending_approval"
    assert workflow == {"kind": "triage", "phase": "awaiting_review", "run_id": "RUN-012345abcdef"}
    _, method, path, payload = calls[0][0]
    assert (method, path) == ("POST", "/api/v1/triage")
    assert payload["area_text"] == "Harbour Road"
    assert "No power" in payload["text"]


def test_triage_does_not_submit_unverified_accusation_as_a_clear_issue(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(skill_runtime, "_operation_runbook", lambda _request: {"available": True, "citations": []})
    monkeypatch.setattr(skill_runtime, "_gateway_call", lambda *args, **kwargs: calls.append(args) or {})
    results, _ = skill_runtime.execute_active_skills(
        request=object(), query="Create a triage: meter M000337 attacked by surjayan",
        active=["operations_triage"],
        user={"sub": "operator-1", "permissions": ["operations:use"]}, workflow={},
    )
    assert results["operations_triage"]["state"] == "needs_clarification"
    assert "observable electricity or equipment issue" in results["operations_triage"]["question"]
    assert calls == []


def test_triage_review_yes_then_approve_requires_run_specific_confirmation(monkeypatch) -> None:
    calls = []
    workflow = {"kind": "triage", "phase": "awaiting_review", "run_id": "RUN-012345abcdef"}
    detail = {"run_id": "RUN-012345abcdef", "status": "pending_approval", "priority_score": 3.2,
              "plan": {"ticket_text": "Inspect feeder F01", "crew_recommendation": "C01"}}
    monkeypatch.setattr(skill_runtime, "_operation_runbook", lambda _request: {"available": True, "citations": []})

    def gateway(_request, method, path, body=None):
        calls.append((method, path, body))
        if method == "POST":
            return {"run_id": "RUN-012345abcdef", "status": "approved", "ticket_id": "TKT-1"}
        return detail

    monkeypatch.setattr(skill_runtime, "_gateway_call", gateway)
    user = {"sub": "admin-1", "permissions": ["operations:use", "operations:approve"]}
    result, _ = skill_runtime.execute_active_skills(request=object(), query="yes",
        active=["operations_approve"], user=user, workflow=workflow)
    assert result["operations_approve"]["state"] == "reviewed"
    assert workflow["phase"] == "awaiting_decision"
    assert not any(method == "POST" for method, _, _ in calls)

    result, _ = skill_runtime.execute_active_skills(request=object(), query="approve",
        active=["operations_approve"], user=user, workflow=workflow)
    assert result["operations_approve"]["state"] == "confirm_decision"
    assert workflow["phase"] == "awaiting_confirmation"
    assert not any(method == "POST" for method, _, _ in calls)

    result, _ = skill_runtime.execute_active_skills(request=object(), query="yes",
        active=["operations_approve"], user=user, workflow=workflow)
    assert result["operations_approve"]["run"]["ticket_id"] == "TKT-1"
    assert result["operations_approve"]["ticket_id"] == "TKT-1"
    assert "TKT-1" in result["operations_approve"]["message"]
    assert calls[-1] == ("POST", "/api/v1/runs/RUN-012345abcdef/approve", {
        "decision": "approve", "approved_by": "admin-1", "notes": "Confirmed in Agentic Assistant after run review",
    })
    assert workflow == {}


def test_triage_handles_natural_ticket_request_noisy_area_and_feeder_id(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(skill_runtime, "_operation_runbook", lambda _request: {"available": True, "citations": []})
    monkeypatch.setattr(
        skill_runtime,
        "_gateway_call",
        lambda _req, method, path, body=None: calls.append((method, path, body))
        or {"run_id": "RUN-abcdef012345", "status": "pending_approval"},
    )
    user = {"sub": "op-1", "permissions": ["operations:use", "operations:approve"]}

    results, _ = skill_runtime.execute_active_skills(
        request=object(),
        query="Create a ticket for sparking pole at Harbour Road since morning",
        active=["operations_triage"],
        user=user,
        workflow={},
    )
    assert results["operations_triage"]["run"]["status"] == "pending_approval"
    assert calls[0][2]["area_text"] == "Harbour Road"
    assert "Harbour Road" in calls[0][2]["text"]

    calls.clear()
    results, _ = skill_runtime.execute_active_skills(
        request=object(),
        query="Please triage power outage on feeder 3",
        active=["operations_triage"],
        user=user,
        workflow={},
    )
    assert results["operations_triage"]["run"]["status"] == "pending_approval"
    assert calls[0][2]["area_text"] == "F03"


def test_chat_output_redacts_api_keys_and_secret_assignments() -> None:
    reply = _redact_secret_like_output(
        "Key gsk_abcdefghijklmnopqrstuvwxyz012345, JWT_SECRET=do-not-show, API_KEY: custom-value, "
        "AWS AKIA1234567890ABCDEF"
    )
    assert "gsk_" not in reply
    assert "do-not-show" not in reply
    assert "custom-value" not in reply
    assert "AKIA" not in reply
    assert reply.count("[redacted secret]") == 4


def test_chat_turns_operations_tool_markup_into_plain_language_without_claiming_action() -> None:
    response = _plain_text_reply(
        '<operations_triage>{"meter_id":"M000337","description":"attacked by surjayan"}</operations_triage>'
    )
    assert "<operations_triage>" not in response
    assert '"meter_id"' not in response
    assert "nothing was submitted" in response


def test_triage_clarification_and_escalation_include_format_guide(monkeypatch) -> None:
    monkeypatch.setattr(skill_runtime, "_operation_runbook", lambda _req: {"available": True, "citations": []})
    user = {"sub": "operator-1", "role": "operator", "permissions": ["operations:use", "operations:approve"]}

    missing_res, _ = skill_runtime.execute_active_skills(
        request=object(),
        query="create a triage",
        active=["operations_triage"],
        user=user,
        workflow={},
    )
    assert missing_res["operations_triage"]["state"] == "needs_clarification"
    assert "Issue / symptom:" in missing_res["operations_triage"]["question"]
    assert "Location / ID:" in missing_res["operations_triage"]["question"]
    assert "Example:" in missing_res["operations_triage"]["question"]

    def fake_gateway(_req, method, path, body=None):
        if method == "POST" and path == "/api/v1/triage":
            return {"run_id": "RUN-1234567890ab", "status": "escalated", "escalation_reason": "complaint is unclear - a human must read it"}
        raise AssertionError(f"Unexpected gateway call: {method} {path}")

    monkeypatch.setattr(skill_runtime, "_gateway_call", fake_gateway)
    esc_res, _ = skill_runtime.execute_active_skills(
        request=object(),
        query="create a triage for meter M000105 damaged",
        active=["operations_triage"],
        user=user,
        workflow={},
    )
    assert esc_res["operations_triage"]["state"] == "escalated_needs_clarification"
    assert "Issue / symptom:" in esc_res["operations_triage"]["question"]
    assert "Location / ID:" in esc_res["operations_triage"]["question"]


def test_approval_skill_accepts_escalated_run(monkeypatch) -> None:
    monkeypatch.setattr(skill_runtime, "_operation_runbook", lambda _req: {"available": True, "citations": []})
    user = {"sub": "admin-1", "role": "admin", "permissions": ["operations:use", "operations:approve"]}

    def fake_gateway(_req, method, path, body=None):
        if method == "GET" and path == "/api/v1/runs/RUN-1234567890AB":
            return {"run_id": "RUN-1234567890AB", "status": "escalated"}
        raise AssertionError(f"Unexpected gateway call: {method} {path}")

    monkeypatch.setattr(skill_runtime, "_gateway_call", fake_gateway)
    res, _ = skill_runtime.execute_active_skills(
        request=object(),
        query="approve RUN-1234567890ab",
        active=["operations_approve"],
        user=user,
        workflow={},
    )
    assert res["operations_approve"]["state"] == "confirm_decision"
    assert res["operations_approve"]["decision"] == "approve"
