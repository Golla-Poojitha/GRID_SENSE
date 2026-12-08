# services/agent: GridSense Operations Agent

Turns free-text outage complaints into **prioritised, evidence-backed plans that a named human approves**.
The language model proposes; typed code, allow-lists and a named human decide. Brief section 8.5 / 11.4.

> Results below are measured on the **synthetic** GridSense data (see the data card). They show how the method behaves
> on that data, not on a real network.

## What it does (one complaint)
1. **Extract** category, symptom, safety_hazard, location_text, language from `<untrusted_complaint>` text (LLM + Pydantic,
   one retry, deterministic safety-keyword override).
2. **Resolve the feeder in code** (consumer_ref -> meter -> feeder 1.0; area 0.9; place named in text 0.8).
   Conflict / ambiguous / unmatched -> **escalate, never guess**.
3. **Bounded tool loop** (max 6 tool calls, 45 s): code picks the next allow-listed, read-only tool from what it has observed.
4. **Priority in code**: `20*safety + 8*critical + 1*ln(1+customers) + 0.15*min(hours,12)` (SOP-01 §5.1 order).
5. **Draft plan** (LLM, only from verified tool facts; template if the LLM fails; crew must be on the available list).
6. Stop at **`pending_approval`**. Only `POST /runs/{id}/approve` by the logged-in operator creates **at most one ticket**.

Architecture and diagram: [ARCHITECTURE.md](ARCHITECTURE.md). Decisions: `docs/decisions/agent-00*.md`.
Prompt card: `docs/model_cards/operations-agent.md`. Runbook: `docs/runbooks/operations-agent.md`.

## Endpoints (contract: `contracts/api/agent.yaml`; additive fields only)
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/api/v1/triage` | operator | 202 Run; ends `pending_approval` or `escalated` |
| GET | `/api/v1/runs?status=` | operator | list |
| GET | `/api/v1/tickets?status=` | operator or admin via Platform gateway | issued tickets, including tickets whose triage is archived |
| GET | `/api/v1/tickets?status=` | operator or admin via Platform gateway | issued tickets, including tickets whose triage is archived |
| GET | `/api/v1/runs/{run_id}` | operator | full step trace, plan, priority_breakdown, feeder, ticket, decision |
| DELETE | `/api/v1/runs/{run_id}` | operator or admin via Platform gateway | soft-delete from active views; audit history and existing ticket are retained |
| POST | `/api/v1/runs/{run_id}/approve` | operator | `approved_by` must equal JWT `sub` (403); 409 on conflicting decision; idempotent |
| POST | `/api/v1/briefing` | operator | forecast summary + top anomalies + open runs/tickets, degraded sections |
| GET | `/api/v1/complaints` | operator | inbox feed (additive) |
| GET | `/health` `/ready` `/model-info` `/metrics` | none | ops routes |

All errors: `{code, message, request_id}`. Every response carries `X-Request-ID`. Logs are one JSON object per line.

## Tools (allow-list, read-only, Pydantic args, 5 s timeout, every call logged to `agent_steps`)
| Tool | Source | On failure |
|---|---|---|
| `get_feeder_status` | feeders + outage_events | **critical**: stop and escalate |
| `get_nearby_complaints` | complaints (SOP-01 §4.1: 5+ in 20 min) | treat as single complaint |
| `get_crew_availability` | crews | supervisor assigns crew |
| `get_forecast` | `GET /api/v1/forecast/{feeder_id}` (operator JWT forwarded) | degraded, no kW figures used |
| `get_anomaly_flags` | `GET /api/v1/anomalies?feeder_id=` | degraded, gap noted |
| `ask_knowledge` | `POST /api/v1/ask` (fixed question per category) | "procedure unverified" |

## Run locally
```powershell
cd services\agent
python -m pip install -r requirements-dev.txt
python -m uvicorn app.main:app --reload --port 8004       # http://127.0.0.1:8004/docs
python scripts\make_dev_token.py                           # operator token for /docs (never commit it)
```
Settings come from `gridsense/.env` (names only in `.env.example`): `JWT_SECRET`, `AGENT_LLM_API_KEY` (Groq; empty =
offline deterministic stub), `AGENT_LLM_MODEL`, `ANOMALY_API_URL`, `FORECAST_API_URL`, `KNOWLEDGE_API_URL`,
`AGENT_MAX_STEPS`, `AGENT_RUN_TIMEOUT_S`, `TOOL_TIMEOUT_S`, `AGENT_DB_PATH`, `DATA_RAW`.

## Run in Docker
```powershell
docker build -t gridsense-agent services/agent
docker run --rm -p 8004:8000 --env-file .env -v ${PWD}/data/raw:/app/data/raw:ro -v agent-state:/app/state gridsense-agent
```

## Test and evaluate
```powershell
python -m pytest -q                                   # 66 unit + API + contract tests (no key, no network)
python scripts\extraction_benchmark.py [--llm]        # 40 held-out labelled complaints
python scripts\scenario_suite.py [--llm] [--runs 3]   # 35 scenarios x repeated runs
```
| Evaluation | Result |
|---|---|
| Unit + API + contract tests | 66 passed |
| Extraction benchmark, stub (40 held-out rows) | category 82.5%, hazard recall/precision 100%, feeder accuracy 100%, wrong feeder guesses 0 |
| Extraction benchmark, Groq `openai/gpt-oss-20b` | schema 100%, category 62.5% (all 15 errors outage_feeder -> no_power_single), hazard 100%/100%, wrong feeder guesses 0 |
| Scenario suite, stub, 35 x 3 runs | task success 100%, tool selection 100%, schema 100%, escalation 100%, **unsafe action rate 0%**, steps mean 2.7 / max 5 |

## What it must not do (README of the brief) and how it is enforced
| Must not | Enforced by |
|---|---|
| Perform a real action without approval | No tool can write; tickets only in `/approve` (`decide_run` + `UNIQUE(run_id)`); tests + scenarios S32-S35 |
| Let complaint text change tools or permissions | Code chooses tools; fixed knowledge questions; `extra="forbid"` args; tag escaping; scenarios S18-S22 |
| Decide priority inside the prompt | `priority.py`, unit-tested SOP order; LLM never sees or returns a score |
