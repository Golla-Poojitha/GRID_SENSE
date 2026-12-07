# Runbook entry

**Service:** Operations Agent (`services/agent`, container `agent`, port 8000 inside, 8004 on a laptop)
**Owner:** Operations Agent squad

## How to tell it is unhealthy
- `/health` fails -> process down. `/ready` returns 503 with `problems` (data not loaded, JWT_SECRET missing).
- `/metrics`: `agent_runs_total{status="escalated"}` rising fast compared with `pending_approval`.
- JSON logs: many `triage_finished` with `escalation_reason` "extraction failed (llm_unavailable: LLM HTTP 4xx/5xx)",
  or `degraded` listing the same tool on every run.
- Console: "Operations service unavailable", or degraded badges on every run.

## First checks
1. `curl http://localhost:8004/ready` and read `problems`.
2. `/model-info`: is `llm.mode` what you expect (`groq` vs `offline_stub`)?
3. Logs: filter by `request_id` from the error the user saw.
4. Dependencies: `/health` of anomaly, forecast and knowledge services.

## Recovery
- LLM 401/403: check `AGENT_LLM_API_KEY` in `.env`; 403 can also mean a blocked client (User-Agent) or network.
  Temporary fallback: remove the key -> offline stub (extraction by keywords, template plans).
- LLM 429: wait; lower traffic; retries already back off.
- Dependency down: no action needed for the agent - runs continue degraded and say so; fix the dependency.
- Feeder data missing: check `DATA_RAW` mount (`/app/data/raw`), restart.
- Store problems (`database is locked`, corrupted file): stop the container, back up `/app/state/agent.db`, restart;
  only one agent replica may write to SQLite.
- Bad release: redeploy the previous image tag (`IMAGE_TAG`), it uses the same store schema.

## Escalation
Agent squad first. Hazard complaints stuck in `running`/`failed`: tell the shift supervisor immediately (SOP-03 §4.2:
hazards are never closed automatically). Auth problems: Platform squad (JWT secret / login service).
