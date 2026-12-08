from __future__ import annotations

from fastapi import HTTPException

from app.services import skill_runtime


def test_feeder_filter_accepts_feeder_number_and_id() -> None:
    assert skill_runtime._feeder_filter("show feeder 06") == "F06"
    assert skill_runtime._feeder_filter("what is F6 load") == "F06"
    assert skill_runtime._feeder_filter("show every feeder") is None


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
