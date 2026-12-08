"""The triage agent: a BOUNDED Reason-Act-Observe loop that ends in pending_approval or escalated.

Who decides what (handoff golden rule):
  LLM   : extracts facts from the complaint (step 4) and drafts ticket text / crew suggestion / message
  CODE  : resolves the feeder, chooses which allow-listed tools to call, computes priority, checks the plan
  HUMAN : approves or rejects (POST /approve). Nothing here creates tickets or dispatches crews.

Which tool comes next is decided by code from what has been observed so far - the complaint text can never
add tools, change their arguments or change permissions.
"""
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core import config
from app.repositories.reference_data import ReferenceData
from app.repositories.run_store import RunStore
from app.services import llm
from app.services.extraction import extract
from app.services.feeder_resolution import FeederResolver
from app.services.priority import PriorityInputs, compute_priority
from app.services.tools import ToolContext, ToolResult, call_tool

# Fixed questions per category: the complaint text is never sent to the Knowledge service.
KNOWLEDGE_QUESTIONS = {
    "hazard": "What are the immediate steps for a fallen or damaged conductor safety hazard?",
    "outage_feeder": "What should the control room do after a feeder trips, and what is the restoration target?",
    "no_power_single": "How should a single-premise no supply complaint be handled?",
    "voltage": "How should a voltage problem complaint be handled?",
    "meter": "What is the procedure for inspecting a meter suspected of tampering or a fault?",
}
CREW_SKILL = {"hazard": "line", "outage_feeder": "line", "no_power_single": "line",
              "voltage": "transformer", "meter": "meter"}
SUPPLY_CATEGORIES = {"hazard", "outage_feeder", "no_power_single", "voltage"}
NO_CREW = "none - supervisor to assign"

PLAN_PROMPT = """You draft a work plan for an electricity control-room operator to review.
Use ONLY the facts inside <facts>. They come from verified tools. Never invent numbers, times, crews or causes.
Do not promise a restoration time to the customer. A human will approve or reject your draft.
Reply with ONE JSON object only, with exactly these keys:
  "ticket_text": 1-3 sentences for the field ticket
  "crew_recommendation": one crew_id from facts.available_crews, or "none - supervisor to assign"
  "customer_message": a short, polite message to the customer (no restoration time)
"""


class PlanDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ticket_text: str = Field(min_length=5, max_length=600)
    crew_recommendation: str = Field(max_length=100)
    customer_message: str = Field(min_length=5, max_length=500)


@dataclass
class _Run:
    """Working state of one run (what has been observed so far)."""
    run_id: str
    step_no: int = 0
    tool_calls: int = 0
    results: dict[str, ToolResult] = field(default_factory=dict)
    degraded: list[str] = field(default_factory=list)


class TriageAgent:
    def __init__(self, ref: ReferenceData, store: RunStore, resolver: FeederResolver | None = None,
                 chat=llm.chat, http=None, clock=time.monotonic):
        self.ref, self.store = ref, store
        self.resolver = resolver or FeederResolver(ref)
        self.chat, self.http, self.clock = chat, http, clock

    # ------------------------------------------------------------------ helpers
    def _log(self, run: _Run, tool: str, args: dict, result: dict) -> None:
        run.step_no += 1
        self.store.add_step(run.run_id, run.step_no, tool, args, result)

    def _escalate(self, run: _Run, reason: str, **fields) -> dict:
        self.store.update_run(run.run_id, status="escalated", escalation_reason=reason, **fields)
        return self.store.get_run(run.run_id)

    def _call(self, run: _Run, ctx: ToolContext, name: str, args: dict, started: float) -> ToolResult | None:
        """Run one allow-listed tool if the budget allows. None = budget exhausted."""
        if run.tool_calls >= config.MAX_STEPS or self.clock() - started > config.RUN_TIMEOUT_S:
            return None
        run.tool_calls += 1
        result = call_tool(name, args, ctx)
        run.results[name] = result
        if result.degraded:
            run.degraded.append(name)
        self._log(run, name, args, result.to_dict())
        return result

    # ------------------------------------------------------------------ main entry
    def triage(self, complaint: dict, actor: str, token: str | None = None, request_id: str | None = None) -> dict:
        started = self.clock()
        text = (complaint.get("text") or "").strip()
        run = _Run(self.store.create_run(complaint, complaint_id=complaint.get("complaint_id")))
        self.store.add_audit(actor, "triage_started", run.run_id, request_id, {"channel": complaint.get("channel")})
        try:
            return self._run_triage(run, complaint, text, actor, token, request_id, started)
        except Exception as exc:
            self.store.update_run(run.run_id, status="failed", escalation_reason=f"unexpected error: {type(exc).__name__}")
            self.store.add_audit(actor, "triage_failed", run.run_id, request_id, {"error": type(exc).__name__})
            raise

    def _run_triage(self, run: _Run, complaint: dict, text: str, actor: str,
                    token: str | None, request_id: str | None, started: float) -> dict:

        # 1. extraction (LLM + Pydantic + one retry + safety override)
        ex = extract(text, chat=self.chat)
        self._log(run, "extract_complaint", {"chars": len(text)},
                  {"ok": ex.ok, "attempts": ex.attempts, "error": ex.error, "safety_override": ex.safety_override,
                   "extraction": ex.extraction.model_dump() if ex.extraction else None})
        if not ex.ok:
            return self._escalate(run, f"extraction failed ({ex.error})")
        facts = ex.extraction

        # 2. feeder resolution (pure code, never guessed)
        res = self.resolver.resolve(complaint.get("consumer_ref"), complaint.get("area_text"), text)
        feeder = {"feeder_id": res.feeder_id, "confidence": res.confidence, "method": res.method,
                  "reason": res.reason, "candidates": res.candidates}
        self._log(run, "resolve_feeder", {"consumer_ref": complaint.get("consumer_ref"),
                                          "area_text": complaint.get("area_text")}, feeder)
        if not res.resolved:
            return self._escalate(run, f"feeder not resolved: {res.method} - {res.reason}", feeder=feeder)
        if facts.category == "unclear" and not facts.safety_hazard:
            return self._escalate(run, "complaint is unclear - a human must read it", feeder=feeder)

        # 3. bounded tool loop: code picks the next tool from what it has observed
        at = complaint.get("received_ts") or datetime.now(timezone.utc)
        ctx = ToolContext(self.ref, self.resolver, pd.Timestamp(at).to_pydatetime(), token=token,
                          request_id=request_id, complaint_id=complaint.get("complaint_id"),
                          **({"http": self.http} if self.http else {}))
        status = self._call(run, ctx, "get_feeder_status", {"feeder_id": res.feeder_id}, started)
        if status is None:                                                 # budget gone before the first tool
            self._log(run, "budget_exhausted", {"max_steps": config.MAX_STEPS,
                                                "timeout_s": config.RUN_TIMEOUT_S}, {"skipped": "get_feeder_status"})
            return self._escalate(run, "step or time budget exhausted before all checks finished", feeder=feeder)
        if not status.ok:                                                  # critical tool failed
            return self._escalate(run, "feeder status unavailable - stop and escalate", feeder=feeder)
        fs = status.data

        plan_tools: list[tuple[str, dict]] = []
        if facts.category in SUPPLY_CATEGORIES or facts.safety_hazard:
            plan_tools.append(("get_nearby_complaints", {"feeder_id": res.feeder_id}))
        if facts.category in KNOWLEDGE_QUESTIONS:
            plan_tools.append(("ask_knowledge", {"question": KNOWLEDGE_QUESTIONS[facts.category]}))
        if facts.category in CREW_SKILL or facts.safety_hazard:
            plan_tools.append(("get_crew_availability",
                               {"zone": fs["zone"], "skill": CREW_SKILL.get(facts.category, "line")}))
        if facts.category == "outage_feeder" or fs["in_outage"]:
            plan_tools.append(("get_forecast", {"feeder_id": res.feeder_id}))
        if facts.category in {"meter", "billing"}:
            plan_tools.append(("get_anomaly_flags", {"feeder_id": res.feeder_id}))

        budget_hit = False
        for name, args in plan_tools:
            if self._call(run, ctx, name, args, started) is None:
                budget_hit = True
                self._log(run, "budget_exhausted", {"max_steps": config.MAX_STEPS,
                                                    "timeout_s": config.RUN_TIMEOUT_S}, {"skipped": name})
                break
        if budget_hit:
            return self._escalate(run, "step or time budget exhausted before all checks finished", feeder=feeder)

        # 4. priority (pure code). Place names are removed first, so "Hospital Road" is not read as a hospital.
        priority_text = self.resolver.strip_place_names(text)
        nearby = run.results.get("get_nearby_complaints")
        cluster = bool(nearby and nearby.ok and nearby.data["cluster"])
        outage_hours = (fs["outage"] or {}).get("hours_so_far", 0.0) if fs["in_outage"] else 0.0
        score, breakdown = compute_priority(PriorityInputs(
            safety_hazard=facts.safety_hazard, category=facts.category, complaint_text=priority_text,
            feeder_customers=fs["customers"], feeder_in_outage=fs["in_outage"], cluster=cluster,
            outage_hours=outage_hours))

        # 5. draft plan (LLM, from verified facts only) + code checks
        plan = self._draft_plan(run, facts, fs, feeder, cluster)
        self.store.update_run(run.run_id, status="pending_approval", priority_score=score,
                              priority_breakdown=breakdown, plan=plan, feeder=feeder)
        self.store.add_audit(actor, "triage_finished", run.run_id, request_id,
                             {"status": "pending_approval", "priority": score, "degraded": run.degraded})
        return self.store.get_run(run.run_id)

    # ------------------------------------------------------------------ plan
    def _draft_plan(self, run: _Run, facts, fs: dict, feeder: dict, cluster: bool) -> dict:
        crews = run.results.get("get_crew_availability")
        available = [c["crew_id"] for c in (crews.data["available"] if crews and crews.ok else [])]
        know = run.results.get("ask_knowledge")
        forecast = run.results.get("get_forecast")
        anomaly = run.results.get("get_anomaly_flags")
        verified = {
            "category": facts.category, "symptom": facts.symptom, "safety_hazard": facts.safety_hazard,
            "feeder_id": fs["feeder_id"], "zone": fs["zone"], "area_type": fs["area_type"],
            "feeder_in_outage": fs["in_outage"], "outage": fs["outage"], "cluster": cluster,
            "available_crews": available, "recommended_crew": available[0] if available else None,
            "procedure": know.data if know and know.ok else "unverified - look up the SOP manually",
            "forecast_peak_kw": forecast.data["peak_kw"] if forecast and forecast.ok else None,
            "flagged_meters": [m["meter_id"] for m in anomaly.data["flagged_meters"]] if anomaly and anomaly.ok else None,
        }
        source, notes = "llm", []
        try:
            raw = self.chat("plan", PLAN_PROMPT, f"<facts>{json.dumps(verified, default=str)}</facts>")
            draft = PlanDraft.model_validate(llm.parse_json(raw))
        except (llm.LLMError, ValueError, ValidationError) as exc:          # LLM down or bad output -> template
            source, notes = "template", [f"LLM plan unavailable ({type(exc).__name__}) - template used"]
            draft = PlanDraft(
                ticket_text=f"{facts.category} on {fs['feeder_id']} ({fs['zone']}): {facts.symptom}",
                crew_recommendation=available[0] if available else NO_CREW,
                customer_message="We have received your complaint and our team is reviewing it. "
                                 "We will update you once a crew is assigned.")
        crew = draft.crew_recommendation.strip()
        if crew not in available and crew != NO_CREW:                       # LLM may only pick a listed crew
            notes.append(f"LLM suggested crew {crew!r} is not available - replaced")
            crew = available[0] if available else NO_CREW

        flags = []
        if facts.safety_hazard:
            flags.append("SOP-03: safety hazard - escalate to supervisor immediately, never close automatically")
        if cluster:
            flags.append("SOP-01 §4.1: complaint cluster - probable feeder-level outage, notify shift engineer")
        if feeder["confidence"] < 1.0:
            flags.append(f"feeder resolved by {feeder['method']} (confidence {feeder['confidence']}) - please confirm")
        return {
            "ticket_text": draft.ticket_text, "crew_recommendation": crew, "customer_message": draft.customer_message,
            "plan_source": source, "notes": notes, "flags": flags,
            "degraded_tools": [{"tool": n, "note": run.results[n].note} for n in run.degraded],
            "knowledge": verified["procedure"], "requires_human_approval": True,
        }
