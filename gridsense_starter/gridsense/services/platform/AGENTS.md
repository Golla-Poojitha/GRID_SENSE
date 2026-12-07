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
- Never use classification accuracy to gate anomaly ranking; the anomaly squad specifies Recall@k, Precision@k, Lift@k and PR-AUC and documents label bias. Ask each model owner to approve its own drift thresholds and validation/test metric gate.
- Drift may trigger candidate evaluation/retraining only through an owner-approved command. Do not automatically change a champion pointer or deploy a candidate unless an approved model gate, artifact store and rollback path exist.
- Track dataset hashes, code/config versions, candidate model version, validation and test metrics, and promotion decision. Keep secrets in GitHub secrets or `.env`.

## Change discipline

- Keep implementation and docs scoped to Platform-owned paths. Do not modify raw data.
- Add or update a decision record for platform choices and a runbook for operational behavior.
- Preserve endpoint behavior in `contracts/api/platform.yaml`; every response follows the shared error envelope and request-ID conventions.
- Do not claim a workflow is operational if it invokes a missing command, relies on an unapproved metric, or cannot preserve/restore the current champion.
