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

_TRIAGE_INTENT = re.compile(
    r"\b(?:prepare|start|create|open|submit|begin|raise|log|file|make)\b.{0,60}\b(?:triage|ticket)\b"
    r"|\b(?:please\s+)?triage\s+(?:this|the|a|an|complaint|issue|outage|power|meter|feeder|M\d{6}|F\d{1,2})\b",
    re.I,
)
_METER_ID = re.compile(r"\bM\d{6}\b", re.I)
_AREA_FIELD = re.compile(r"\b(?:area|location)\s*(?:is|:)\s*([^\n,;]+)", re.I)
_AREA_PHRASE = re.compile(
    r"\b(?:at|in|near)\s+([A-Za-z][A-Za-z .'-]{1,50}?)(?=\s+(?:since|for|from|because|with|meter|feeder|consumer|M\d{6}|F\d{1,2})\b|[,.;\n]|$)",
    re.I,
)
_GENERIC_PLACES = {"home", "my home", "my house", "our house", "the house", "house", "my shop", "the building", "my area", "the area"}
_RUN_ID = re.compile(r"\bRUN-[0-9a-f]{12}\b", re.I)
_OPERATIONAL_ISSUE_SIGNAL = re.compile(
    r"\b(?:power|electric(?:ity|al)?|outage|supply|voltage|meter|feeder|transformer|pole|wire|line|"
    r"sparks?|sparking|fire|smoke|shock|damag\w*|broken|fault|billing|bill|connection|service|"
    r"flicker\w*|blackout|tamper\w*|leak\w*)\b",
    re.I,
)
_DECIDABLE_STATUSES = {"pending_approval", "escalated"}
_TRIAGE_FORMAT_GUIDE = (
    "Please provide the details in this format:\n"
    "- Issue / symptom: <what happened — e.g., no power, voltage fluctuation, meter physically damaged/tampered, or sparking wire>\n"
    "- Location / ID: <Meter ID (e.g., M000105), Feeder ID (e.g., F03), or exact Area name>\n"
    "- Safety hazard (if any): <yes/no — mention sparking, fire, smoke, fallen wire, or electric shock>\n"
    "Example: \"Meter M000105 is physically damaged and there is no power at the premise (no sparking).\""
)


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


def _operation_runbook(request: Request) -> dict[str, Any]:
    """Verify the maintained, indexed workflow guide without requiring an LLM call."""
    index = getattr(request.app.state, "index_store", None)
    if index is None or not index.is_ready:
        return {"available": False, "answer": "The indexed operations runbook is not ready.", "citations": []}
    records = [
        doc for doc in getattr(index, "documents", [])
        if str(doc.get("doc_id", "")).upper() == "AGENTIC-OPS-01"
        and str(doc.get("status", "")).lower() == "current"
    ]
    chunks = [
        chunk for chunk in getattr(index, "chunks", [])
        if str(getattr(chunk, "doc_id", "")).upper() == "AGENTIC-OPS-01"
        and str(getattr(chunk, "status", "")).lower() == "current"
    ]
    # This check verifies the exact checked-in runbook seeded at service startup. Its
    # permission and confirmation steps are deterministic guidance, not generated text.
    guide_text = " ".join(str(getattr(chunk, "text", "")) for chunk in chunks).lower()
    required_guidance = ("operations:use", "pending_approval", "confirm", "gateway")
    if not records or not chunks or not all(term in guide_text for term in required_guidance):
        return {"available": False, "answer": "The indexed operations runbook could not be verified.", "citations": []}
    record = records[-1]
    return {
        "available": True,
        "answer": "Verified the current indexed operations skills runbook.",
        "citations": [{"document": record.get("title", "GridSense Agentic Operations Skills Runbook"), "page": 1}],
    }


def _clear_workflow(workflow: dict[str, Any]) -> None:
    workflow.clear()


def _triage_skill(request: Request, query: str, user: dict[str, Any], workflow: dict[str, Any],
                  guidance: dict[str, Any]) -> dict[str, Any] | None:
    saved = workflow.get("kind") == "triage"
    phase = workflow.get("phase") if saved else None
    collecting = phase == "collecting_details"
    if not _TRIAGE_INTENT.search(query) and not collecting:
        return None
    if not guidance.get("available"):
        return {"state": "guide_unavailable", "message": "The current operations runbook could not be verified; no triage was created."}

    if re.fullmatch(r"\s*cancel\s*", query, re.I):
        _clear_workflow(workflow)
        return {"state": "cancelled", "message": "Triage preparation cancelled. No run was created."}

    initial = re.sub(
        r"^\s*(?:please\s+)?(?:(?:prepare|start|create|open|submit|begin|raise|log|file|make)\s+(?:a\s+|an\s+|new\s+)?(?:operations?\s+)?(?:triage|ticket)|triage)(?:\s+(?:for|about))?\s*[:\-]?\s*",
        "", query, flags=re.I,
    ) if not collecting else query
    previous_text = str(workflow.get("text", "")) if collecting else ""
    complaint_text = "\n".join(part.strip() for part in (previous_text, initial) if part.strip())
    meter = _METER_ID.search(initial) or _METER_ID.search(complaint_text)
    feeder = _feeder_filter(initial) or _feeder_filter(complaint_text)
    area_match = (_AREA_FIELD.search(initial) or _AREA_PHRASE.search(initial)
                  or _AREA_FIELD.search(complaint_text) or _AREA_PHRASE.search(complaint_text))
    area = area_match.group(1).strip().rstrip(" .") if area_match else ""
    area = re.sub(r"\s+(?:meter\s+id|consumer\s+ref)\s*[:=]?.*$", "", area, flags=re.I).strip()
    if area.lower() in _GENERIC_PLACES:
        area = ""

    issue_check = re.sub(r"\b(?:M\d{6}|C\d{5}|F\s*[-_ ]?\s*\d{1,2})\b", " ", complaint_text, flags=re.I)
    issue_check = re.sub(r"\b(?:meter(?:\s+id)?|consumer\s+ref|feeder\s+\d{1,2})\b\s*[:=]?", " ", issue_check, flags=re.I)
    issue_check = re.sub(r"\b(?:area|location)\s*(?:is|:)\s*[^\n,;]+", " ", issue_check, flags=re.I)
    if area:
        issue_check = re.sub(r"\b(?:at|in|near)\s+" + re.escape(area) + r"\b", " ", issue_check, flags=re.I)
    issue_check = re.sub(r"\b(?:prepare|start|create|open|submit|begin|raise|log|file|make|operations?|triage|ticket|please|for|about)\b", " ", issue_check, flags=re.I)
    issue_words = re.findall(r"[A-Za-z]{2,}", issue_check)
    has_issue = len(issue_words) >= 1 and bool(_OPERATIONAL_ISSUE_SIGNAL.search(issue_check))
    missing: list[str] = []
    if not has_issue:
        missing.append("what happened (a clear, observable electricity or equipment issue, without guessing its cause)")
    if not meter and not feeder and not area:
        missing.append("a known meter ID (for example M000105), feeder ID (for example F01), or exact known area")
    if missing:
        workflow.update({"kind": "triage", "phase": "collecting_details", "text": complaint_text})
        return {
            "state": "needs_clarification",
            "question": (
                "Before I create a triage, please provide " + " and ".join(missing) + ".\n\n"
                + _TRIAGE_FORMAT_GUIDE + "\n\nYou can reply with these details in one message, or type cancel."
            ),
            "missing": missing,
        }

    # Preserve full clean complaint text (including location context) so FeederResolver never loses area mentions.
    clean_text = re.sub(r"\s+", " ", complaint_text).strip(" ,.;:-")
    payload: dict[str, Any] = {"text": clean_text, "channel": "assistant"}
    if meter:
        payload["consumer_ref"] = meter.group(0).upper()
    if area:
        payload["area_text"] = area
    elif feeder:
        payload["area_text"] = feeder
    run = _gateway_call(request, "POST", "/api/v1/triage", payload)
    status = run.get("status")
    if status == "pending_approval":
        workflow.clear()
        workflow.update({"kind": "triage", "phase": "awaiting_review", "run_id": run.get("run_id")})
    elif status == "escalated" and re.search(r"(unmatched|ambiguous|conflict|unclear)", str(run.get("escalation_reason", "")), re.I):
        workflow.update({"kind": "triage", "phase": "collecting_details", "text": re.sub(r"\s+", " ", issue_check).strip(" ,.;:-")})
        reason = str(run.get("escalation_reason", ""))
        question = (
            "The Operations Agent escalated that run because the location could not be resolved. "
            "Please provide more details (a valid Meter ID, Feeder ID, or exact known area name) before I prepare a new triage.\n\n"
            + _TRIAGE_FORMAT_GUIDE
        )
        if re.search(r"unclear", reason, re.I):
            question = (
                "The Operations Agent escalated that run because the complaint was unclear. "
                "Please provide more details about what happened and where it occurred before I prepare a new triage.\n\n"
                + _TRIAGE_FORMAT_GUIDE
            )
        return {"state": "escalated_needs_clarification", "run": run, "question": question,
                "runbook": guidance}
    else:
        _clear_workflow(workflow)
    follow_up = ""
    if status == "pending_approval":
        follow_up = (
            "Would you like to review this run now so you can approve it and generate a ticket number? "
            "Activate the Review and approve operation run skill and reply YES. "
            "Reviewing does not approve it; you must separately choose approve or reject and confirm YES."
            if "operations:approve" in set(user.get("permissions", [])) else
            "This run is in the shared Pending approval queue for an authorized Admin or Operator to review and approve in Operations."
        )
    return {"state": "created", "run": run,
            "message": "The Operations Agent created this triage run.",
            "question": follow_up or None,
            "runbook": guidance}


def _format_pending(items: list[dict[str, Any]]) -> str:
    if not items:
        return "There are no runs pending approval right now."
    return "Pending operation runs:\n" + "\n".join(
        f"- {item.get('run_id')}: status {item.get('status')}, priority {item.get('priority_score', 'not available')}"
        for item in items
    ) + "\nTo review one, say `Review RUN-...`."


def _approval_skill(request: Request, query: str, user: dict[str, Any], workflow: dict[str, Any],
                    guidance: dict[str, Any]) -> dict[str, Any] | None:
    if not guidance.get("available"):
        return {"state": "guide_unavailable", "message": "The current operations runbook could not be verified; no decision was made."}
    normalized = query.strip()
    lower = normalized.lower()

    if lower in {"no", "cancel"} and workflow.get("kind") == "triage" and workflow.get("phase") in {
        "awaiting_review", "awaiting_decision", "awaiting_confirmation",
    }:
        phase = workflow.get("phase")
        if phase == "awaiting_confirmation":
            workflow.update({"phase": "awaiting_decision", "decision": None})
            return {"state": "kept_pending", "message": f"No decision was submitted. Run {workflow.get('run_id')} remains pending."}
        _clear_workflow(workflow)
        return {"state": "cancelled", "message": "No triage review or decision was submitted."}

    if lower in {"yes", "y"} and workflow.get("kind") == "triage" and workflow.get("phase") == "awaiting_review":
        run_id = str(workflow.get("run_id", ""))
        detail = _gateway_call(request, "GET", f"/api/v1/runs/{urllib.parse.quote(run_id, safe='')}")
        if detail.get("status") not in _DECIDABLE_STATUSES:
            _clear_workflow(workflow)
            return {"state": "not_pending", "run_id": run_id, "status": detail.get("status"),
                    "message": "This run is no longer pending or escalated. No decision was submitted."}
        workflow["phase"] = "awaiting_decision"
        return {"state": "reviewed", "detail": detail,
                "message": "Review this API-backed plan. Reply `approve` or `reject`; I will ask for a final yes/no confirmation before submitting."}

    run_match = _RUN_ID.search(normalized)
    decision_match = re.match(r"\s*(approve|reject)\b", normalized, re.I)
    if decision_match and (run_match or workflow.get("phase") == "awaiting_decision"):
        decision = decision_match.group(1).lower()
        run_id = run_match.group(0).upper() if run_match else str(workflow.get("run_id", ""))
        detail = _gateway_call(request, "GET", f"/api/v1/runs/{urllib.parse.quote(run_id, safe='')}")
        if detail.get("status") not in _DECIDABLE_STATUSES:
            _clear_workflow(workflow)
            return {"state": "not_pending", "run_id": run_id, "status": detail.get("status"),
                    "message": "This run is not pending approval or escalated, so no decision was submitted."}
        workflow.update({"kind": "triage", "phase": "awaiting_confirmation", "run_id": run_id, "decision": decision})
        return {"state": "confirm_decision", "run_id": run_id, "decision": decision,
                "detail": detail,
                "message": f"Confirm {decision} for {run_id}? Reply exactly yes to submit, or no to leave it pending."}

    if lower in {"yes", "y"} and workflow.get("kind") == "triage" and workflow.get("phase") == "awaiting_confirmation":
        run_id = str(workflow.get("run_id", ""))
        decision = workflow.get("decision")
        detail = _gateway_call(request, "GET", f"/api/v1/runs/{urllib.parse.quote(run_id, safe='')}")
        if detail.get("status") not in _DECIDABLE_STATUSES or decision not in {"approve", "reject"}:
            _clear_workflow(workflow)
            return {"state": "not_pending", "run_id": run_id, "status": detail.get("status"),
                    "message": "This run is not pending approval or escalated, so no decision was submitted."}
        outcome = _gateway_call(request, "POST", f"/api/v1/runs/{urllib.parse.quote(run_id, safe='')}/approve", {
            "decision": decision, "approved_by": str(user.get("sub", "")),
            "notes": "Confirmed in Agentic Assistant after run review",
        })
        _clear_workflow(workflow)
        ticket_id = outcome.get("ticket_id")
        if decision == "approve" and ticket_id:
            msg = f"The Operations Agent approved {run_id} and created ticket {ticket_id}."
        else:
            msg = f"The Operations Agent recorded the {decision} decision for {run_id}."
        return {"state": "decision_submitted", "run": outcome, "ticket_id": ticket_id, "message": msg}

    if run_match and re.search(r"\b(review|inspect|show|details?)\b", lower):
        run_id = run_match.group(0).upper()
        detail = _gateway_call(request, "GET", f"/api/v1/runs/{urllib.parse.quote(run_id, safe='')}")
        if detail.get("status") not in _DECIDABLE_STATUSES:
            return {"state": "not_pending", "run_id": run_id, "status": detail.get("status"),
                    "message": "This run is not pending approval or escalated. No decision is available."}
        workflow.update({"kind": "triage", "phase": "awaiting_decision", "run_id": run_id})
        return {"state": "reviewed", "detail": detail,
                "message": "Review this API-backed plan. Reply `approve` or `reject`; I will ask for a final yes/no confirmation before submitting."}

    if re.search(r"\b(review|pending|list)\b", lower):
        pending = _gateway_call(request, "GET", "/api/v1/runs?status=pending_approval")
        return {"state": "pending_list", "items": pending.get("items", []),
                "message": _format_pending(pending.get("items", [])), "runbook": guidance}
    return None


def execute_active_skills(request: Request, query: str, active: list[str], user: dict[str, Any],
                          workflow: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[str]]:
    """Run every selected read skill and only execute explicit, authorized operation intents."""
    workflow = workflow if workflow is not None else {}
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

    triage_active = "operations_triage" in active
    approval_active = "operations_approve" in active
    workflow_phase = workflow.get("phase") if workflow.get("kind") == "triage" else None
    triage_requested = triage_active and (
        bool(_TRIAGE_INTENT.search(query)) or workflow_phase == "collecting_details"
        or (workflow_phase == "awaiting_review" and query.strip().lower() in {"yes", "y"})
    )
    approval_requested = approval_active and (
        bool(_RUN_ID.search(query)) or bool(re.search(r"\b(approve|reject|review|pending|list)\b", query, re.I))
        or (workflow_phase in {"awaiting_review", "awaiting_decision", "awaiting_confirmation"}
            and query.strip().lower() in {"yes", "y", "no", "cancel"})
    )
    guidance = _operation_runbook(request) if triage_requested or approval_requested else None

    if triage_requested and guidance is not None:
        if workflow_phase == "awaiting_review" and query.strip().lower() in {"yes", "y"} and not approval_active:
            results["operations_triage"] = {
                "state": "review_skill_required",
                "run_id": workflow.get("run_id"),
                "message": "The run is pending. Activate Review and approve an operation run to load its review details; no decision was made.",
            }
            sources.append("operations_triage")
        elif workflow_phase == "awaiting_review" and query.strip().lower() in {"no", "n", "cancel"}:
            _clear_workflow(workflow)
            results["operations_triage"] = {
                "state": "cancelled", "message": "The review was cancelled. The run remains pending; no decision was made.",
            }
            sources.append("operations_triage")
        else:
            operation = _triage_skill(request, query, user, workflow, guidance)
            if operation is not None:
                results["operations_triage"] = operation
                results["operations_guidance"] = guidance
                sources.append("operations_triage")

    if approval_requested and guidance is not None:
        operation = _approval_skill(request, query, user, workflow, guidance)
        if operation is not None:
            results["operations_approve"] = operation
            results["operations_guidance"] = guidance
            sources.append("operations_approve")

    return results, sources
