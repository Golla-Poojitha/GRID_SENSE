"""Permission-checked runtime for chat skills. All live reads/writes go through the RBAC gateway."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from fastapi import HTTPException, Request

from app.core import config
from app.services.rag_pipeline import answer_question

SKILL_PERMISSION = {
    "knowledge_qa": {"knowledge:ask"},
    "knowledge_documents": {"knowledge:read"},
    "forecast_assessment": {"forecast:read"},
    "anomaly_assessment": {"anomaly:read"},
    "model_report": {"forecast:read", "anomaly:read"},
    "operations_triage": {"operations:use"},
    "operations_approve": {"operations:use", "operations:approve"},
    "csv_ingestion": {"rawdata:manage"},
}


def _gateway_call(request: Request, method: str, path: str, body: dict | None = None) -> dict[str, Any]:
    """Call a fixed gateway API with the caller's token so RBAC is rechecked downstream."""
    auth = request.headers.get("Authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": auth, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(config.GATEWAY_API_URL.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            payload = response.read().decode("utf-8")
            return json.loads(payload) if payload else {}
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
            detail = payload.get("message") or payload.get("detail") or "GridSense service rejected the request"
        except Exception:
            detail = "GridSense service rejected the request"
        raise HTTPException(status_code=exc.code, detail=str(detail)) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HTTPException(status_code=503, detail="A required GridSense service is unavailable") from exc


def _feeder_filter(query: str) -> str | None:
    match = re.search(r"\bF\s*[-_ ]?\s*(\d{1,2})\b|\bfeeder\s+(\d{1,2})\b", query, re.I)
    return f"F{int(match.group(1) or match.group(2)):02d}" if match else None


def execute_active_skills(request: Request, query: str, active: list[str], user: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Run every selected read skill and only execute explicit, authorized operation intents."""
    permissions = set(user.get("permissions", []))
    if any(skill not in SKILL_PERMISSION or not SKILL_PERMISSION[skill].issubset(permissions) for skill in active):
        raise HTTPException(status_code=403, detail="One or more active skills are not available to your role")

    results: dict[str, Any] = {}
    sources: list[str] = []
    feeder = _feeder_filter(query)
    if "knowledge_qa" in active or "knowledge_documents" in active:
        index, llm = getattr(request.app.state, "index_store", None), getattr(request.app.state, "llm_client", None)
        if index is None or not index.is_ready or llm is None:
            raise HTTPException(status_code=503, detail="GridSense knowledge index is not ready")
        rag = answer_question(store=index, llm=llm, question=query, reranker=getattr(request.app.state, "reranker", None))
        refs = [f"{c.get('document', 'GridSense source')} p. {c.get('page', '?')}" for c in rag.get("citations", [])]
        results["knowledge"] = {"answer": rag.get("answer"), "refused": rag.get("refused"), "sources": refs}
        sources.append("knowledge")

    if "knowledge_documents" in active:
        results["documents"] = _gateway_call(request, "GET", "/api/v1/documents")
        sources.append("documents")

    if "forecast_assessment" in active:
        path = f"/api/v1/forecast/{feeder}?horizon=24" if feeder else "/api/v1/forecast/summary"
        results["forecast"] = _gateway_call(request, "GET", path)
        sources.append("forecast")

    if "anomaly_assessment" in active:
        meter = re.search(r"\bM\d{6}\b", query, re.I)
        if meter:
            results["anomalies"] = _gateway_call(request, "GET", f"/api/v1/anomalies/{meter.group(0).upper()}")
        else:
            wants_all = bool(re.search(r"\b(all|every|entire|complete list)\b", query, re.I))
            count = re.search(r"\b(top|first)\s+(\d{1,3})\b", query, re.I)
            params: dict[str, Any] = {"top_k": 600 if wants_all else min(600, int(count.group(2))) if count else 10}
            if feeder:
                params["feeder_id"] = feeder
            since = re.search(r"\bsince\s+(\d{4}-\d{2}-\d{2})\b", query, re.I)
            if since:
                params["since"] = since.group(1)
            results["anomalies"] = _gateway_call(request, "GET", "/api/v1/anomalies?" + urllib.parse.urlencode(params))
        sources.append("anomalies")

    if "model_report" in active:
        results["model_report"] = _gateway_call(request, "GET", "/api/v1/reports/models")
        sources.append("model_report")

    if "operations_triage" in active and re.search(
        r"\b(prepare|start|create|open|submit)\s+(?:a\s+|an\s+|this\s+|new\s+)?(?:operations?\s+)?triage\b|^\s*triage\s+(?:this|the|complaint)\b",
        query, re.I,
    ):
        results["operations_triage"] = _gateway_call(request, "POST", "/api/v1/triage", {
            "text": query, "area_text": None, "channel": "assistant",
        })
        sources.append("operations_triage")

    if "operations_approve" in active:
        decision = re.search(r"\b(approve|reject)\b", query, re.I)
        run_id = re.search(r"\b([0-9a-f]{8}-[0-9a-f-]{27,})\b", query, re.I)
        if decision and run_id:
            results["operation_decision"] = _gateway_call(request, "POST", f"/api/v1/runs/{run_id.group(1)}/approve", {
                "decision": decision.group(1).lower(), "approved_by": str(user["username"]),
                "notes": "Decision explicitly requested in Agentic chat",
            })
        else:
            results["pending_operations"] = _gateway_call(request, "GET", "/api/v1/runs?status=pending_approval")
        sources.append("operations_approve")

    return results, sources
