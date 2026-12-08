# GridSense — System Architecture

## 1. Overview

GridSense is a single control-room platform for a power distribution utility built as five independently owned FastAPI microservices behind an NGINX auth/routing gateway, served through one React + TypeScript console.

```mermaid
flowchart TB
  UI["React + TypeScript Console (Vite / Nginx)"]
  GW["NGINX Gateway (auth_request, X-Request-ID, /api/v1/*)"]

  subgraph Services["FastAPI Microservices (non-root, /health, /ready, /model-info, /metrics)"]
    PL["Platform API (Auth, RBAC, Pipeline Status, Drift, Models)"]
    AN["Anomaly API (ML: Peer MAD + Isolation Forest + Supervised)"]
    FC["Forecast API (DL: Residual-Skip-GRU vs Ridge/Naive)"]
    KN["Knowledge API (RAG: FAISS + BM25 + Reranker + Verifier)"]
    AG["Operations Agent API (Bounded Loop + Deterministic Priority + Approval)"]
  end

  subgraph Data["Data, Model & Delivery Layer"]
    PG[("PostgreSQL (contracts/tables.sql + platform/medallion)")]
    CL[("Clean Parquet & Model Artifacts (champion.txt)")]
    ML["MLflow Tracking & Model Registry"]
    PR["Prefect Orchestrator + Prometheus + Grafana"]
  end

  UI --> GW
  GW --> PL
  GW --> AN
  GW --> FC
  GW --> KN
  GW --> AG
  AG -. "HTTP + Forwarded Operator JWT" .-> FC
  AG -. "HTTP + Forwarded Operator JWT" .-> AN
  AG -. "HTTP + Forwarded Operator JWT" .-> KN
  PL --> PG
  AN --> CL
  FC --> CL
  FC --> ML
  KN --> CL
  AG --> CL
  PR --> Services
```

## 2. Service Boundaries & Ownership

| Service / Layer | Owner | Responsibility | Key Endpoints |
|---|---|---|---|
| **Platform & Infra** | Member A | Identity/JWT (`Argon2id` + HS256), NGINX `auth_request`, Compose, CI/CD, Model Gate, Drift/Observability, Console Shell | `POST /auth/login`, `GET /auth/me`, `GET /auth/verify`, `GET /platform/{pipeline-status,drift,models}` |
| **Data Pipeline & Anomaly ML** | Member B | Raw validation/quarantine (`services/platform/pipeline/`), 9 domain features, rank-blended anomaly scoring, feedback loop | `GET /anomalies`, `GET /anomalies/{meter_id}`, `POST /anomalies/{meter_id}/feedback` |
| **Forecast DL & MLOps** | Member C | 168h → 24h leakage-free windows, Naive/Ridge baselines, Global Residual-Skip-GRU, rolling-origin eval, MLflow registry | `GET /forecast/{feeder_id}`, `GET /forecast/summary`, `GET /forecast/{feeder_id}/accuracy` |
| **Knowledge RAG** | Member D | PDF parsing + structure-aware chunking, hybrid FAISS+BM25+Cross-Encoder, grounded verification, SSE streaming | `POST /ask`, `GET /ask/stream`, `GET/POST /documents`, `GET /skills`, `GET /reports/models` |
| **Operations Agent** | Members A + D | Schema-bound extraction, pure-code feeder resolution, bounded tool loop, deterministic priority, named human approval, idempotent tickets | `POST /triage`, `GET /runs`, `GET /runs/{id}`, `POST /runs/{id}/approve`, `POST /briefing` |

## 3. Core Architectural Invariants

1. **Contract-First & Loose Coupling:** Services communicate only over versioned `/api/v1/*` HTTP APIs and shared schemas in `contracts/`. No service imports another service's code.
2. **Time & Units:** All storage is UTC ISO-8601 (`ts_start` = IST hour start); conversion to `Asia/Kolkata` happens only at the React presentation boundary (`console/src/shared/format.ts`). Missing data is `NULL`, never `0`.
3. **Human & Gate Boundaries:**
   - **Models:** Drift flags challengers for review; promotion requires `services/platform/app/model_gate.py` with holdout metrics and `--approved-by`. Never auto-promote.
   - **Operations:** The LLM extracts/drafts; deterministic code computes priority; side effects (`tickets`) execute only after named operator approval with `UNIQUE(run_id)` idempotency.
4. **Fail-Soft Degradation:** Outbound calls use strict timeouts and safe GET-only retries. When Forecast, Anomaly, or Knowledge is stopped, the gateway returns uniform `{code, message, request_id}` `503` errors and the Agent/Console degrade visibly without inventing values.

## 4. Documented Trade-Offs (Honest Scope)
- **Storage backends:** `services/platform/pipeline/run.py` supports idempotent PostgreSQL contract-table upserts; `anomaly-api` serves from PyArrow-filtered Parquet (`clean/`) and `agent-api` uses SQLite (`agent.db`) behind repository interfaces so storage can be swapped without touching domain logic (see `docs/decisions/agent-005-store-and-idempotency.md`).
- **Vector index:** `knowledge-api` persists a local FAISS + BM25 hybrid store rather than `pgvector` because Compose runs standard `postgres:16-alpine` (see `docs/decisions/knowledge-001-rag-architecture.md`).
- **Synthetic data caveat:** All metrics reflect the supplied Jan–Sep 2024 synthetic data (`data/DATA_CARD.md`) and do not claim production network performance.
