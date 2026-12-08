# AGENTS.md — Platform and MLOps

Read this file before changing anything under `services/platform/`. It adds Platform squad guidance to the repository-level `../../AGENTS.md`; it does not override shared contracts or another squad's ownership.

## Ownership boundaries

- Platform owns `services/platform/` except `services/platform/pipeline/`, which the repository-level Anomaly Intelligence guide assigns to that squad.
- Platform also owns `infra/`, GitHub Actions workflows, and `console/src/features/platform/`.
- Do not edit `services/anomaly/`, `services/forecast/`, `services/knowledge/`, `services/agent/`, other console features, or shared `contracts/` without the affected owners' review.
- Read the relevant API and table contracts before changing integrations. Additive contract changes still need approval from consumers.

## Data and pipeline rules

- Treat `data/raw/` as immutable input. Never commit secrets, generated clean data, MLflow runs, or model binaries.
- Preserve source filename, row number and original row when quarantining. Record a stable reason code; missing values remain missing, not zero.
- Make retries safe through stable run IDs, primary keys/upserts, and content hashes. Reprocessing identical bytes must not create duplicate rows or a duplicate pipeline run result.
- Store timestamps in UTC and follow the shared units and ID conventions.

## Model operations

- Platform may provide monitoring, CI orchestration and registry integrations, but model training code and metric definitions belong to each model squad.
- Never use classification accuracy to gate anomaly ranking; the anomaly squad specifies Recall@k, Precision@k, Lift@k and PR-AUC and documents label bias. For the admin-triggered local raw-data challenger workflow only, the project owner has approved maximum numeric-feature PSI > 0.05 as the promotion gate. This is distribution-shift monitoring, not an accuracy claim; baseline-unavailable must remain unknown and cannot promote.
- The local dataset worker writes immutable challenger versions. It may atomically change `champion.txt` only after measured PSI exceeds 0.05. Preserve active scored data when not promoted, retain the prior pointer for rollback, and do not deploy or publish images.
- Track dataset hashes, code/config versions, candidate model version, validation and test metrics, and promotion decision. Keep secrets in GitHub secrets or `.env`.

## Change discipline

- Keep implementation and docs scoped to Platform-owned paths. Do not modify raw data.
- Add or update a decision record for platform choices and a runbook for operational behavior.
- Preserve endpoint behavior in `contracts/api/platform.yaml`; every response follows the shared error envelope and request-ID conventions.
- Do not claim a workflow is operational if it invokes a missing command, relies on an unapproved metric, or cannot preserve/restore the current champion.

## Platform API implementation notes

The current `services/platform/app/` is a FastAPI starter implementation of `contracts/api/platform.yaml`. Keep the contract authoritative and retain the shared `{code, message, request_id}` error envelope and `X-Request-ID` response header.

- Login accounts are configured through `PLATFORM_USERS_JSON` in the ignored local `.env` or deployment secret store. The JSON object maps usernames to `{ "password": "...", "role": "..." }`; allowed roles are `operator`, `engineer`, `planner` and `admin`. Local demo accounts are for development only. Do not put credentials in `.env.example`, docs, source, or workflow logs.
- Authentication issues HS256 JWTs with `sub`, `role` and `exp` claims. `JWT_SECRET` must be at least 32 characters. Missing or invalid auth configuration fails closed; do not add anonymous fallback access to protected routes.
- `/api/v1/auth/me` accepts any valid configured role. `/api/v1/platform/pipeline-status`, `/api/v1/platform/drift` and `/api/v1/platform/models` require `admin`, as specified by the API contract. Preserve 401 for missing/invalid credentials and 403 for a valid token with an insufficient role.
- `/health`, `/ready` and `/model-info` are public. Readiness checks PostgreSQL; database-backed endpoints should report service-unavailable errors when PostgreSQL is unavailable, not fabricate successful data.
- Pipeline status reads the shared PostgreSQL medallion tables. Candidate training runs in the Silver worker container; Platform exposes job and promotion status and must not train models in the web process.
- `/api/v1/platform/drift` reports measured numeric-feature PSI from the latest completed admin dataset job. It uses decile boundaries from the previous active feature snapshot and reports maximum feature PSI; no comparable baseline means null drift and no promotion.
- Dataset uploads accept `meter_readings_raw_*.csv[.gz]`, write content-addressed Azure Blob/Bronze records and create an idempotent job. They do not mutate `data/raw/`. Platform/Anomaly, Forecast, Agent, and Knowledge consumers must review integration changes before merge.
- `infra/compose.yaml` builds `platform-api` from this directory, exposes port 8000, waits for healthy PostgreSQL and mounts model artifacts read-only. For local development, from `gridsense_starter/gridsense`, use `docker compose --env-file .env -f infra/compose.yaml up --build -d platform-api`. The service belongs to the `apps` profile, but targeting it explicitly starts it without starting the other application images.
- Keep the API image non-root with a health check. When changing auth or role dependencies, verify public health/readiness, 401 without a token, 403 for a non-admin on an admin route, and successful access for an admin; these checks do not replace contract-level integration tests.
