"""Request/response shapes. Fields from contracts/api/agent.yaml are kept; extra fields are additive."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RunStatus = Literal["running", "pending_approval", "approved", "rejected", "escalated", "failed"]


class ComplaintIn(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [
        {"complaint_id": "C00026", "text": "Is there a shutdown at Harbour Road? everything is off",
         "consumer_ref": "M000105", "area_text": "Harbour Road", "channel": "app"},
        {"text": "Pole is leaning dangerously after the rain at Granite Yard.", "area_text": "Granite Yard",
         "channel": "call_center"}]})
    text: str = Field(min_length=1, max_length=2000)
    consumer_ref: str | None = Field(default=None, max_length=20)
    area_text: str | None = Field(default=None, max_length=120)
    channel: str | None = Field(default=None, max_length=30)
    complaint_id: str | None = Field(default=None, max_length=20)          # additive (handoff)


class Run(BaseModel):
    run_id: str
    status: RunStatus
    priority_score: float | None = None
    escalation_reason: str | None = None                                   # additive
    complaint_id: str | None = None                                        # additive
    created_at: str | None = None                                          # additive
    ticket_id: str | None = None                                           # additive


class RunList(BaseModel):
    items: list[Run]


class Ticket(BaseModel):
    ticket_id: str
    run_id: str
    priority: float | None = None
    status: str
    approved_by: str
    created_at: str
    run_available: bool = True


class TicketList(BaseModel):
    items: list[Ticket]


class RunDeleted(BaseModel):
    run_id: str
    deleted: bool = True


class Step(BaseModel):
    step_no: int
    tool: str
    args: dict | None = None
    result: dict | None = None
    ts: str


class RunDetail(BaseModel):
    run_id: str
    status: RunStatus
    steps: list[Step]
    plan: dict | None = None
    priority_breakdown: dict | None = None
    priority_score: float | None = None                                    # additive from here on
    feeder: dict | None = None
    escalation_reason: str | None = None
    complaint: dict | None = None
    ticket: dict | None = None
    decided_by: str | None = None
    decided_at: str | None = None
    decision_notes: str | None = None
    created_at: str | None = None


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [
        {"decision": "approve", "approved_by": "operator1", "notes": "Crew C06 confirmed by radio"},
        {"decision": "reject", "approved_by": "operator1", "notes": "Duplicate of an open ticket"}]})
    decision: Literal["approve", "reject"]
    approved_by: str = Field(min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)


class Briefing(BaseModel):
    text: str
    sources: list[str]
    sections: dict | None = None                                           # additive
    degraded: list[str] = []                                               # additive


class ComplaintItem(BaseModel):
    complaint_id: str
    received_ts: str | None
    channel: str | None
    consumer_ref: str | None
    area_text: str | None
    text: str
    run_id: str | None = None
    run_status: str | None = None


class ComplaintList(BaseModel):
    items: list[ComplaintItem]
    total: int
