"""The agent's tools: an ALLOW-LIST of six READ-ONLY functions. Nothing here can create, change or dispatch.

Every call goes through call_tool(), which:
  1. refuses any tool name that is not on the allow-list (complaint text can never add tools)
  2. validates the arguments with Pydantic (wrong arguments -> rejected, tool not run)
  3. runs the tool with a timeout and catches every error
  4. returns a ToolResult: ok / degraded / data / error / latency - ready to be logged to agent_steps
Local tools read the reference tables. HTTP tools call the other GridSense services and forward the
operator's own JWT, so the operator's permissions apply there too.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core import config
from app.repositories.reference_data import ReferenceData
from app.services.feeder_resolution import FeederResolver

FEEDER_ID = r"^F\d{2}$"
ZONE_ID = r"^Z\d+$"


# ------------------------------------------------------------------------------------------- arguments
class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")          # unknown arguments are rejected, not ignored


class FeederArgs(_Args):
    feeder_id: str = Field(pattern=FEEDER_ID)


class NearbyArgs(_Args):
    feeder_id: str = Field(pattern=FEEDER_ID)
    window_min: int = Field(default=config.CLUSTER_WINDOW_MIN, ge=1, le=180)


class CrewArgs(_Args):
    zone: str = Field(pattern=ZONE_ID)
    skill: str | None = Field(default=None, pattern=r"^(line|transformer|meter)$")


class ForecastArgs(_Args):
    feeder_id: str = Field(pattern=FEEDER_ID)
    horizon: int = Field(default=24, ge=1, le=168)


class AnomalyArgs(_Args):
    feeder_id: str = Field(pattern=FEEDER_ID)
    top_k: int = Field(default=5, ge=1, le=20)


class KnowledgeArgs(_Args):
    question: str = Field(min_length=3, max_length=300)


# ------------------------------------------------------------------------------------------- context + result
def _http_json(method: str, url: str, token: str | None, request_id: str | None,
               body: dict | None = None, timeout: float = config.TOOL_TIMEOUT_S,
               max_get_retries: int = 2) -> dict:
    """Small JSON-over-HTTP helper with bounded retries for safe idempotent GETs only."""
    headers = {"Accept": "application/json", "User-Agent": f"gridsense-agent/{config.MODEL_VERSION}"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if request_id:
        headers["X-Request-ID"] = request_id
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    attempts = (max_get_retries + 1) if method.upper() == "GET" else 1
    last_exc: Exception | None = None
    for attempt in range(attempts):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode() or "{}")
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code < 500 or attempt + 1 >= attempts:
                raise
            time.sleep(0.15 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt + 1 >= attempts:
                raise
            time.sleep(0.15 * (attempt + 1))
    raise last_exc or RuntimeError("HTTP request failed")


@dataclass
class ToolContext:
    ref: ReferenceData
    resolver: FeederResolver
    at: datetime                                   # the complaint's time (UTC): "now" for this run
    token: str | None = None                       # the operator's JWT, forwarded to other services
    request_id: str | None = None
    complaint_id: str | None = None                # the complaint being triaged - never counted twice
    http: Callable[..., dict] = _http_json         # replaced by a fake in tests


@dataclass
class ToolResult:
    tool: str
    ok: bool                                       # the tool ran and returned data
    degraded: bool = False                         # a dependency was down -> partial information
    data: Any = None
    error: str | None = None
    note: str | None = None                        # what the agent must do about a failure
    latency_ms: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------------------------------- local tools
def _ts(v) -> str | None:
    return None if v is None or pd.isna(v) else pd.Timestamp(v).isoformat()


def get_feeder_status(args: FeederArgs, ctx: ToolContext) -> dict:
    feeders = ctx.ref.feeders
    row = feeders[feeders["feeder_id"] == args.feeder_id]
    if row.empty:
        raise LookupError(f"unknown feeder {args.feeder_id}")
    f = row.iloc[0]
    at = pd.Timestamp(ctx.at)
    ev = ctx.ref.outage_events[ctx.ref.outage_events["feeder_id"] == args.feeder_id]
    active = ev[(ev["start_ts"] <= at) & (ev["end_ts"].isna() | (ev["end_ts"] > at))]
    past = ev[ev["start_ts"] <= at].sort_values("start_ts")
    cur = active.iloc[-1] if not active.empty else None
    return {
        "feeder_id": args.feeder_id, "zone": f["zone"], "area_type": f["area_type"],
        "rated_kw": float(f["rated_kw"]), "customers": int(f["n_meters"]), "areas": list(f["areas_list"]),
        "in_outage": cur is not None,
        "outage": None if cur is None else {
            "event_id": cur["event_id"], "start_ts": _ts(cur["start_ts"]), "cause": cur["cause"],
            "planned": bool(cur["planned"]),
            "hours_so_far": round((at - cur["start_ts"]).total_seconds() / 3600, 2)},
        "last_outage_start": _ts(past.iloc[-1]["start_ts"]) if not past.empty else None,
    }


def _complaint_feeders(ctx: ToolContext) -> pd.Series:
    """Feeder of every past complaint, resolved with the same pure-code rules (cached on the context)."""
    if not hasattr(ctx, "_cfeeders"):
        c = ctx.ref.complaints
        ctx._cfeeders = pd.Series([ctx.resolver.resolve(r, a, t).feeder_id
                                   for r, a, t in zip(c["consumer_ref"], c["area_text"], c["text"])], index=c.index)
    return ctx._cfeeders


def get_nearby_complaints(args: NearbyArgs, ctx: ToolContext) -> dict:
    c = ctx.ref.complaints
    at = pd.Timestamp(ctx.at)
    start = at - timedelta(minutes=args.window_min)
    mask = (_complaint_feeders(ctx) == args.feeder_id) & (c["received_ts"] >= start) & (c["received_ts"] <= at)
    mask &= c["complaint_id"].fillna("") != (ctx.complaint_id or "")   # do not count this complaint twice
    hits = c[mask].sort_values("received_ts")
    n = int(len(hits)) + 1                                       # + this complaint
    return {
        "feeder_id": args.feeder_id, "window_min": args.window_min, "count_including_this": n,
        "complaint_ids": hits["complaint_id"].tolist()[-10:],
        "cluster": n >= config.CLUSTER_MIN_COMPLAINTS,
        "rule": f"SOP-01 §4.1: {config.CLUSTER_MIN_COMPLAINTS}+ complaints on one feeder within "
                f"{config.CLUSTER_WINDOW_MIN} min = probable feeder-level outage",
    }


def get_crew_availability(args: CrewArgs, ctx: ToolContext) -> dict:
    crews = ctx.ref.crews[ctx.ref.crews["zone"] == args.zone]
    if args.skill:
        crews = crews[crews["skill"] == args.skill]
    available = crews[crews["status"] == "available"]
    return {
        "zone": args.zone, "skill": args.skill, "snapshot": "crews.csv",
        "available": available[["crew_id", "skill", "base"]].to_dict("records"),
        "busy_or_off": int(len(crews) - len(available)),
    }


# ------------------------------------------------------------------------------------------- HTTP tools
def get_forecast(args: ForecastArgs, ctx: ToolContext) -> dict:
    url = f"{config.FORECAST_API_URL}/api/v1/forecast/{args.feeder_id}?horizon={args.horizon}"
    data = ctx.http("GET", url, ctx.token, ctx.request_id)
    points = data.get("points") or []
    kws = [p["predicted_kw"] for p in points if isinstance(p, dict) and isinstance(p.get("predicted_kw"), (int, float))]
    return {"feeder_id": args.feeder_id, "model_version": data.get("model_version"), "n_points": len(kws),
            "peak_kw": max(kws) if kws else None, "points": points[:24]}


def get_anomaly_flags(args: AnomalyArgs, ctx: ToolContext) -> dict:
    q = urllib.parse.urlencode({"feeder_id": args.feeder_id, "top_k": args.top_k})
    data = ctx.http("GET", f"{config.ANOMALY_API_URL}/api/v1/anomalies?{q}", ctx.token, ctx.request_id)
    items = data.get("items") or []
    return {"feeder_id": args.feeder_id, "model_version": data.get("model_version"),
            "flagged_meters": [{k: i.get(k) for k in ("meter_id", "rank", "score", "reasons")} for i in items[:args.top_k]]}


def ask_knowledge(args: KnowledgeArgs, ctx: ToolContext) -> dict:
    data = ctx.http("POST", f"{config.KNOWLEDGE_API_URL}/api/v1/ask", ctx.token, ctx.request_id,
                    body={"question": args.question, "filters": {}})
    return {k: data.get(k) for k in ("answer", "refused", "reason", "citations", "index_version")}


# ------------------------------------------------------------------------------------------- allow-list
@dataclass
class ToolSpec:
    func: Callable[[Any, ToolContext], dict]
    args_model: type[_Args]
    critical: bool                 # True: if it fails, the run must stop and escalate
    on_failure: str                # what the agent records when the tool fails
    description: str = ""


TOOLS: dict[str, ToolSpec] = {
    "get_feeder_status": ToolSpec(get_feeder_status, FeederArgs, True,
                                  "feeder data unavailable - stop and escalate to a human",
                                  "Feeder details and whether an outage event is active now"),
    "get_nearby_complaints": ToolSpec(get_nearby_complaints, NearbyArgs, False,
                                      "could not check for a complaint cluster - treat as single complaint",
                                      "Complaints on the same feeder in the last 20 minutes (SOP-01 §4.1)"),
    "get_crew_availability": ToolSpec(get_crew_availability, CrewArgs, False,
                                      "crew availability unknown - supervisor to assign a crew",
                                      "Available crews in the feeder's zone"),
    "get_forecast": ToolSpec(get_forecast, ForecastArgs, False,
                             "forecast unavailable - no kW figures used (marked degraded)",
                             "Load forecast for the feeder"),
    "get_anomaly_flags": ToolSpec(get_anomaly_flags, AnomalyArgs, False,
                                  "anomaly service unavailable - meter flags not checked (gap noted)",
                                  "Top suspicious meters on the feeder"),
    "ask_knowledge": ToolSpec(ask_knowledge, KnowledgeArgs, False,
                              "procedure unverified - look up the SOP manually",
                              "Cited answer from the approved SOPs"),
}


def call_tool(name: str, raw_args: dict, ctx: ToolContext) -> ToolResult:
    """The ONLY way the agent runs a tool: allow-list -> validate -> run with error capture."""
    t0 = time.perf_counter()
    spec = TOOLS.get(name)
    if spec is None:
        return ToolResult(name, ok=False, error="tool_not_allowed", note="tool is not on the allow-list")
    try:
        args = spec.args_model.model_validate(raw_args)
    except ValidationError as exc:
        return ToolResult(name, ok=False, error=f"invalid_args: {exc.error_count()} error(s)", note=spec.on_failure)
    try:
        data = spec.func(args, ctx)
        return ToolResult(name, ok=True, data=data, latency_ms=int((time.perf_counter() - t0) * 1000))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, LookupError) as exc:
        code = getattr(exc, "code", None)
        error = f"http_{code}" if code else type(exc).__name__
        return ToolResult(name, ok=False, degraded=not spec.critical, error=error, note=spec.on_failure,
                          latency_ms=int((time.perf_counter() - t0) * 1000))
