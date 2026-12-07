# Decision 0001: Local MLOps runtime and model promotion

- **Status:** Accepted for local development
- **Date:** 2026-12-07
- **Owners:** Platform/MLOps; service owners review their integrations

## Context

The capstone needs a repeatable local stack for PostgreSQL, medallion ingestion,
model tracking, API routing, and operations visibility without deploying to a
cloud service or publishing images. Shared API and table contracts remain the
authoritative interfaces.

## Decision

- Compose provides Postgres 16, Azurite, MLflow backed by Postgres, Prefect,
  the service APIs, an Nginx gateway, and optional Prometheus/Grafana services.
- Batch data and report jobs run only with the `jobs` profile. Prefect has a
  process work pool and an on-demand readiness deployment; no schedule is
  activated for static sample data.
- Platform login configuration requires Argon2id hashes and a JWT key with at
  least 32 characters. Nginx asks Platform to authorize protected API paths and
  forwards request IDs.
- Candidate training and tracking do not promote a model. Promotion requires
  validation and test metrics, a model-specific metric, an existing artifact,
  and an explicit `approved_by` value. A previous pointer is retained for one
  step rollback.
- Local images are tagged with `IMAGE_TAG` (default `local`); registry pushes
  and cloud deployment are outside this phase.

## Boundaries and follow-up

No shared contract or raw-data file changes are included. The anomaly and
forecast services remain owned by their squads. Anomaly does not currently
export Prometheus metrics; its owner should add `/metrics` before it is included
in Prometheus scraping. Automatic drift-triggered retraining and cross-service
promotion remain disabled until each model owner supplies an agreed drift
detector, training entry point, and signed-off gate data.

Before deployment, decide hosting, registry, managed PostgreSQL, artifact
object storage, OIDC/secrets, ingress/TLS, migration runner, backups, and alert
routing.
