"""Operations Agent endpoints (contracts/api/agent.yaml). Every route: role operator, uniform errors."""
import logging
import urllib.parse

import pandas as pd
from fastapi import APIRouter, Depends, Query, Request

from app.core import config
from app.core.errors import ApiError
from app.core.logging import log_event
from app.core.middleware import METRICS
from app.core.security import User, require_role
from app.schemas.agent import (Briefing, ComplaintIn, ComplaintItem, ComplaintList, Decision, Run, RunDetail,
                               RunDeleted, RunList, Ticket, TicketList)
from app.services.tools import _http_json

router = APIRouter(prefix="/api/v1")
log = logging.getLogger("agent.runs")
operator = require_role("operator")


def _run_summary(r: dict) -> Run:
    return Run(run_id=r["run_id"], status=r["status"], priority_score=r.get("priority_score"),
               escalation_reason=r.get("escalation_reason"), complaint_id=r.get("complaint_id"),
               created_at=r.get("created_at"),
               ticket_id=r.get("ticket_id") or (r.get("ticket") or {}).get("ticket_id"))


@router.post("/triage", response_model=Run, status_code=202)
def triage(body: ComplaintIn, request: Request, user: User = Depends(operator)) -> Run:
    st = request.app.state
    complaint = body.model_dump()
    if body.complaint_id:                                   # known complaint: use its real received time
        known = st.ref.complaints[st.ref.complaints["complaint_id"] == body.complaint_id.strip().upper()]
        if not known.empty:
            complaint["received_ts"] = known.iloc[0]["received_ts"]
    run = st.agent.triage(complaint, actor=user.sub, token=user.token, request_id=request.state.request_id)
    METRICS[f'agent_runs_total{{status="{run["status"]}"}}'] += 1
    log_event(log, "triage_finished", request_id=request.state.request_id, run_id=run["run_id"], actor=user.sub,
              status=run["status"], priority=run.get("priority_score"), steps=len(run["steps"]),
              escalation_reason=run.get("escalation_reason"),
              degraded=[d["tool"] for d in ((run.get("plan") or {}).get("degraded_tools") or [])])
    return _run_summary(run)


@router.get("/runs", response_model=RunList)
def list_runs(request: Request, status: str | None = Query(default=None, max_length=30),
              user: User = Depends(operator)) -> RunList:
    return RunList(items=[_run_summary(r) for r in request.app.state.store.list_runs(status)])


@router.get("/tickets", response_model=TicketList)
def list_tickets(request: Request, status: str | None = Query(default=None, max_length=30),
                  user: User = Depends(operator)) -> TicketList:
    """List tickets created by approved operation runs, including tickets whose triage was archived."""
    return TicketList(items=[Ticket(**ticket) for ticket in request.app.state.store.list_tickets(status)])


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: str, request: Request, user: User = Depends(operator)) -> RunDetail:
    run = request.app.state.store.get_run(run_id)
    if run is None:
        raise ApiError(404, "not_found", f"run {run_id} not found")
    return RunDetail(**{k: v for k, v in run.items() if k in RunDetail.model_fields})


@router.delete("/runs/{run_id}", response_model=RunDeleted)
def delete_run(run_id: str, request: Request, user: User = Depends(operator)) -> RunDeleted:
    """Soft-delete a triage from active views; retain audit history and any created ticket."""
    if not request.app.state.store.soft_delete_run(run_id, user.sub, request.state.request_id):
        raise ApiError(404, "not_found", f"run {run_id} not found")
    return RunDeleted(run_id=run_id)


@router.post("/runs/{run_id}/approve", response_model=Run)
def approve(run_id: str, body: Decision, request: Request, user: User = Depends(operator)) -> Run:
    """The ONLY place a side effect happens. Named human, valid state, at most one ticket, audited."""
    store, rid = request.app.state.store, request.state.request_id
    if body.approved_by != user.sub:
        raise ApiError(403, "approver_mismatch", "approved_by must be the logged-in user")
    run = store.get_run(run_id)
    if run is None:
        raise ApiError(404, "not_found", f"run {run_id} not found")
    target = "approved" if body.decision == "approve" else "rejected"

    if store.decide_run(run_id, target, user.sub, body.notes):          # pending_approval -> decided, atomically
        if target == "approved":
            ticket, _ = store.create_ticket_once(run_id, run.get("priority_score"), user.sub)
            store.add_audit(user.sub, "approve", run_id, rid, {"ticket_id": ticket["ticket_id"], "notes": body.notes})
        else:
            store.add_audit(user.sub, "reject", run_id, rid, {"notes": body.notes})
        METRICS[f'agent_decisions_total{{decision="{body.decision}"}}'] += 1
        log_event(log, "decision", request_id=rid, run_id=run_id, actor=user.sub, decision=body.decision)
        return _run_summary(store.get_run(run_id))

    current = store.get_run(run_id)
    if current["status"] == target:                                     # same decision again -> same answer
        store.add_audit(user.sub, f"{body.decision}_repeat", run_id, rid, {"idempotent": True})
        return _run_summary(current)
    raise ApiError(409, "conflict", f"run is '{current['status']}' - cannot {body.decision}")


def _fetch(url: str, user: User, rid: str) -> tuple[dict | None, str | None]:
    try:
        return _http_json("GET", url, user.token, rid), None
    except Exception as exc:                                            # dependency down -> degraded section
        return None, type(exc).__name__


@router.post("/briefing", response_model=Briefing)
def briefing(request: Request, user: User = Depends(operator)) -> Briefing:
    store, rid = request.app.state.store, request.state.request_id
    degraded, sources, lines = [], [], ["Morning briefing"]

    fc, err = _fetch(f"{config.FORECAST_API_URL}/api/v1/forecast/summary", user, rid)
    if fc is None:
        degraded.append(f"forecast unavailable ({err})")
        lines.append("Forecast: unavailable - no load figures shown.")
    else:
        top = sorted(fc.get("items") or [], key=lambda i: i.get("peak_kw") or 0, reverse=True)[:3]
        lines.append("Forecast peaks: " + ", ".join(f"{i['feeder_id']} {i['peak_kw']:.0f} kW" for i in top
                                                   if isinstance(i.get("peak_kw"), (int, float))))
        sources.append(f"forecast/summary ({fc.get('model_version')})")

    an, err = _fetch(f"{config.ANOMALY_API_URL}/api/v1/anomalies?" + urllib.parse.urlencode({"top_k": 5}), user, rid)
    if an is None:
        degraded.append(f"anomaly unavailable ({err})")
        lines.append("Anomalies: unavailable - meter flags not checked.")
    else:
        items = (an.get("items") or [])[:5]
        lines.append("Top suspicious meters: " + ", ".join(i.get("meter_id", "?") for i in items))
        sources.append(f"anomalies ({an.get('model_version')})")

    pending = store.list_runs("pending_approval")
    escalated = store.list_runs("escalated")
    open_tickets = store.list_tickets("open")
    lines.append(f"Runs waiting for approval: {len(pending)}; escalated to a human: {len(escalated)}; "
                 f"open tickets: {len(open_tickets)}.")
    sources.append("agent store (runs, tickets)")
    return Briefing(text="\n".join(lines), sources=sources, degraded=degraded, sections={
        "pending_runs": [r["run_id"] for r in pending[:10]], "escalated_runs": [r["run_id"] for r in escalated[:10]],
        "open_tickets": [t["ticket_id"] for t in open_tickets[:10]]})


@router.get("/complaints", response_model=ComplaintList)
def complaints(request: Request, limit: int = Query(default=50, ge=1, le=500), offset: int = Query(default=0, ge=0),
               user: User = Depends(operator)) -> ComplaintList:
    """Complaint inbox (additive endpoint): newest first, with the latest run for each complaint if any."""
    c = request.app.state.ref.complaints.sort_values("received_ts", ascending=False)
    runs = {}
    for r in request.app.state.store.list_runs(limit=1000):
        if r.get("complaint_id") and r["complaint_id"] not in runs:
            runs[r["complaint_id"]] = r
    page = c.iloc[offset: offset + limit]
    s = lambda v: None if v is None or pd.isna(v) else str(v)
    items = [ComplaintItem(complaint_id=row.complaint_id, received_ts=s(row.received_ts), channel=s(row.channel),
                           consumer_ref=s(row.consumer_ref), area_text=s(row.area_text), text=str(row.text),
                           run_id=(runs.get(row.complaint_id) or {}).get("run_id"),
                           run_status=(runs.get(row.complaint_id) or {}).get("status"))
             for row in page.itertuples()]
    return ComplaintList(items=items, total=int(len(c)))
