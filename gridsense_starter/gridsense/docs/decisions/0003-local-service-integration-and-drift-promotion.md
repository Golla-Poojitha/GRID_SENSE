# Decision 0003: Local service integration and dataset challenger promotion

- **Status:** Accepted for local development; affected service owners review before merge
- **Date:** 2026-12-08
- **Owners:** Platform/MLOps; Platform, Anomaly, Forecast, Agent, and Knowledge consumers

## Decision

- The console shell links Forecast, Anomaly, Operations Agent, Knowledge, and admin data/model lifecycle screens. Platform remains the authentication and gateway authorization authority.
- Compose builds Knowledge and Agent as separate local images. Their APIs remain separately addressable for local Swagger at ports 8003 and 8004; platform, forecast, and anomaly Swagger are at 8001, 8002, and 8005. Gateway routes continue under port 8080.
- An admin may upload a meter readings CSV/CSV.GZ with the `meter_readings_raw_` prefix. Content is hashed, stored in the Bronze Blob container, materialized into Bronze Postgres, and queued once per hash. `data/raw/` remains read-only.
- The Silver candidate worker writes a new immutable challenger version. It calculates PSI on common numeric feature columns using decile boundaries from the previous active snapshot. The maximum PSI is the drift value. A missing or too-small baseline is reported as unavailable.
- **No automatic promotion:** even when PSI > 0.05, the worker never overwrites `champion.txt` and always restores the previous active score/feature snapshots. Drift flags the challenger for review; actual promotion must go through `services/platform/app/model_gate.py` with explicit holdout metrics and named human approval (`--approved-by`), preserving 1-step rollback via `champion.previous.txt`. No container image is published and no cloud deployment occurs.

## Affected consumers for review

- Anomaly: champion pointer and score snapshot reload after a promoted model.
- Forecast: shares the console shell and may consume Bronze/Silver data only through the existing tables/contracts.
- Agent: gateway proxy paths and operator JWT forwarding.
- Knowledge: gateway proxy paths, role mappings, and local persistent index container.
- Platform: new `dataset_jobs` migration, upload API contract, roles, and route authorization.
