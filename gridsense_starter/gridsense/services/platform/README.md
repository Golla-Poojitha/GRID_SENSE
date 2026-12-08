# Platform and MLOps squad

**Concept:** data engineering, MLOps and DevOps  
**Brief section:** 8.1

## Mission

Provide reliable shared data and delivery infrastructure for the GridSense squads. Validate and load raw data, publish quality and pipeline status, and make model changes reproducible, observable and reversible.

## Scope and ownership

This directory owns the Platform service and its MLOps code. The squad also owns `infra/`, GitHub Actions workflows, and the platform console feature. Raw files under `data/raw/` are input only: never edit them by hand. Keep generated tables and model artefacts out of Git.

The Anomaly Intelligence squad owns `services/anomaly/` and `services/platform/pipeline/`; Forecasting owns `services/forecast/`. Integrate with those squads through documented commands, APIs and shared contracts. Do not modify their implementations or change `contracts/` without approval from every affected squad. Read `AGENTS.md` in this directory before making changes.

## Required platform work

- Validate, quarantine and clean source data with stable run IDs and retry-safe writes.
- Load the shared schema in `contracts/tables.sql` and publish a data-quality report using `docs/templates/data_quality_report.md`.
- Implement the API in `contracts/api/platform.yaml`, plus `/health`, `/ready` and `/model-info`.
- Own authentication, gateway, Compose, migrations, CI/CD, monitoring and the platform console panel.
- Use decision records for platform choices and model lifecycle gates.

The Platform FastAPI service implements HS256 JWT login and publishes Swagger UI at `http://localhost:8001/docs` in the local Compose stack. Seed accounts are supplied as Argon2id `{ "password_hash": "...", "role": "..." }` entries through the ignored `.env` variable `PLATFORM_USERS_JSON`; they are copied to PostgreSQL once and are not overwritten on later starts. Use a unique local `JWT_SECRET` of at least 32 characters. Public signup creates an operator account. Admin-only `GET/POST /api/v1/platform/users` and `/api/v1/platform/roles` manage persistent accounts and permission-limited custom role names. The built-in admin scope retains access to `/api/v1/platform/pipeline-status`, `/drift` and `/models`; `/api/v1/auth/me` accepts any valid token. Health and readiness endpoints are public. Drift reports measured feature PSI for the latest completed dataset job; it is empty when no comparison baseline is available.

The admin Platform Health model registry lists both Anomaly and Forecast. Forecast's active version comes from `services/forecast/models/champion.txt`; its challenger is the newest valid non-test model bundle other than the active champion, and its metric is the bundle's `wape_mean`. Compose mounts these artifacts read-only into Platform. The model table labels the forecast metric as WAPE and anomaly drift as PSI.

## Dataset upload and deduplication

GitHub Actions checks newly added raw-data files by SHA-256 against the other files already in `data/raw/`. A matching digest fails the pull request before ingestion, including when a duplicate is uploaded under a different filename. Hash equality is a byte-for-byte check; semantic duplicates with different encodings or row order require a later canonical-data check.

The check does not edit, delete or rewrite source files. Raw data is delivered through reviewed pull requests; CI does not download or retain user uploads outside the workflow run.

## Drift, retraining and model promotion

Drift is a signal to evaluate a candidate, not permission to replace a production model. Use model-specific metrics and time-based holdouts. For anomaly ranking, use the squad's supported Recall@k, Precision@k, Lift@k and PR-AUC; do not gate on accuracy. These labels are partial and non-random, so include their sample counts and limitations in reports. Forecast models should use the Forecast squad's agreed error metrics.

When drift crosses the documented threshold, CI may request a candidate retraining run only through the owning model squad's supported entry point. Record input-data hashes, code revision, configuration, candidate version, validation and test metrics, and gate outcome. Keep the current champion until the candidate passes the agreed holdout gate and receives the required review. Promotion must preserve a rollback version. Never commit secrets or generated model binaries to the repository; publish approved, versioned artefacts to the configured registry/store.

The starter does not yet specify a cross-squad retraining CLI, drift thresholds, a shared model registry, or an artifact promotion/deployment interface. Define these with model owners before enabling automatic retraining or promotion in CI. Do not call `services/anomaly`'s scoring command as a deployment gate: it writes a champion pointer as part of its current behavior.

## Delivery conventions

- API paths start at `/api/v1`; preserve the platform OpenAPI contract and make changes additive.
- Store timestamps in UTC; expose stable IDs, model versions and run IDs.
- Make jobs idempotent. Quarantine invalid rows with source file, row number, raw value and reason; never silently drop or zero-fill missing data.
- Keep credentials in GitHub secrets or local `.env`; commit only variable names in `.env.example`.
- Tag built images with the commit SHA, never `latest`.
- Keep changes within Platform-owned paths. Shared contracts require affected-squad review.

## Useful references

- `../../AGENTS.md` — monorepo ownership and integration rules.
- `../../contracts/api/platform.yaml` and `../../contracts/tables.sql` — shared interfaces.
- `../../data/README.md` and `../../data/DATA_CARD.md` — source data and limitations.
- `../../infra/README.md` — Compose, gateway and deployment ownership.
- `../../docs/templates/decision_record.md` — decision record format.
