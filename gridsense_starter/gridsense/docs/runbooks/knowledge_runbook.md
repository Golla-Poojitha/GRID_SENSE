# Runbook entry

**Service:** `knowledge-api` (`services/knowledge`)  
**Owner:** Member D (Knowledge & Agent)

## How to tell it is unhealthy
- `GET /ready` returns `503` (hybrid index not loaded or empty).
- `GET /metrics` shows a spike in `knowledge_ask_requests_total{outcome="error"}` or `knowledge_refusals_total{reason="llm_provider_unavailable"}`.
- Structured JSON logs show `status: 503` or elevated `duration_ms` (> 10s).

## First checks
1. Check liveness & readiness: `GET /health`, `GET /ready`, `GET /model-info`.
2. Verify `JWT_SECRET` and `LLM_API_KEY` are populated in `.env` (never committed to git).
3. Verify `services/knowledge/index/manifest.json` and `vectors.faiss` exist and match `EMBEDDING_MODEL`.
4. Test GroqCloud connectivity or temporarily set `LLM_PROVIDER=stub` to verify retrieval/index independently of the hosted LLM.

## Recovery
1. **Corrupted or stale index:** Delete `services/knowledge/index/` and run `python scripts/ingest.py` (or restart the container to auto-rebuild from read-only `data/raw/documents/`).
2. **Bad document amendment:** Re-ingest the last known-good version via `POST /api/v1/documents` (admin token) or restore the prior `index/` snapshot and restart.
3. **LLM provider outage:** Service degrades safely by returning `refused: true, reason: "llm_provider_unavailable"` without crashing; Operations Agent marks procedure as unverified per degraded-mode contract.

## Escalation
- Index, retrieval, or guardrail failures → Knowledge owner (Member D).
- Gateway routing, JWT/RBAC, or container orchestration failures → Platform owner (Member A).
