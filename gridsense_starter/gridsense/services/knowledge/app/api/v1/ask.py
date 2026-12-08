"""RAG query endpoints: POST /api/v1/ask and GET /api/v1/ask/stream."""
from __future__ import annotations

import json
import urllib.request
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.core.security import effective_permissions, require_role
from app.core import config
from app.schemas.knowledge import AnswerOut, QuestionIn
from app.services.rag_pipeline import answer_question, stream_answer_sse

router = APIRouter(tags=["knowledge"])


def _service_get(url: str, token: str) -> dict:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


@router.get("/reports/models")
def model_report(request: Request, _user: dict = Depends(require_role("operator", "admin"))):
    """Compose a report from live forecast and anomaly outputs, preserving both model versions."""
    try:
        from app.services.skill_runtime import _gateway_call
        forecast = _gateway_call(request, "GET", "/api/v1/forecast/summary")
        anomalies = _gateway_call(request, "GET", "/api/v1/anomalies?top_k=10")
        forecast_model = _service_get(f"{config.FORECAST_API_URL}/model-info", "")
        anomaly_model = _service_get(f"{config.ANOMALY_API_URL}/model-info", "")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Forecast or anomaly service is unavailable")
    return {
        "report": "Forecast and anomaly assessment",
        "forecast": forecast,
        "forecast_model": forecast_model,
        "anomalies": anomalies,
        "anomaly_model": anomaly_model,
        "caveat": "Forecasts are model estimates; anomaly scores rank unusual meters for inspection and do not prove theft.",
    }


@router.get("/skills")
def available_skills(_user: dict = Depends(require_role("engineer", "operator", "planner", "admin"))):
    """Expose skills from the signed-in account's effective permissions, including custom roles."""
    permissions = effective_permissions(_user)
    candidates = [
        ("knowledge_qa", "GridSense knowledge Q&A", "read", {"knowledge:ask"}),
        ("knowledge_documents", "Browse the document corpus", "read", {"knowledge:read"}),
        ("forecast_assessment", "Assess current forecast", "read", {"forecast:read"}),
        ("anomaly_assessment", "Assess detected anomalies", "read", {"anomaly:read"}),
        ("operations_triage", "Prepare operations triage", "approval_required", {"operations:use"}),
        ("operations_approve", "Review and approve an operations run", "approval_required", {"operations:use", "operations:approve"}),
        ("model_report", "Generate forecast and anomaly model report", "read", {"forecast:read", "anomaly:read"}),
        ("csv_ingestion", "Ingest meter CSV and train a challenger", "write", {"rawdata:manage"}),
    ]
    skills = [
        {"id": skill_id, "label": label, "mode": mode}
        for skill_id, label, mode, required in candidates
        if required.issubset(permissions)
    ]
    return {"role": _user.get("role_name", _user["role"]), "skills": skills}


@router.post("/ask", response_model=AnswerOut)
def ask_question(
    body: QuestionIn,
    request: Request,
    _user: dict = Depends(require_role("engineer", "operator", "planner", "admin")),
):
    """Return a grounded, cited answer from current GridSense documents, or an explicit refusal."""
    store = getattr(request.app.state, "index_store", None)
    llm = getattr(request.app.state, "llm_client", None)
    reranker = getattr(request.app.state, "reranker", None)
    if store is None or not store.is_ready or llm is None:
        raise HTTPException(status_code=503, detail="Knowledge index is not ready")

    return answer_question(
        store=store,
        llm=llm,
        question=body.question,
        filters=body.filters,
        reranker=reranker,
    )


@router.get("/ask/stream")
def ask_stream(
    request: Request,
    question: Annotated[str, Query(min_length=2, max_length=2000)],
    doc_type: Annotated[str | None, Query(max_length=32)] = None,
    _user: dict = Depends(require_role("engineer", "operator", "planner", "admin")),
):
    """Stream a verified answer over Server-Sent Events (never streams unverified claims)."""
    store = getattr(request.app.state, "index_store", None)
    llm = getattr(request.app.state, "llm_client", None)
    reranker = getattr(request.app.state, "reranker", None)
    if store is None or not store.is_ready or llm is None:
        raise HTTPException(status_code=503, detail="Knowledge index is not ready")

    filters = {"doc_type": doc_type} if doc_type else {}
    return StreamingResponse(
        stream_answer_sse(
            store=store,
            llm=llm,
            question=question,
            filters=filters,
            reranker=reranker,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
