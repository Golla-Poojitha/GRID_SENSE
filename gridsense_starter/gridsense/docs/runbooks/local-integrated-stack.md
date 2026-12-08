# Local integrated stack runbook

## Start and inspect

From `gridsense_starter/gridsense`, put local secrets in ignored `.env`, then run:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile apps up --build -d
docker compose --env-file .env -f infra/compose.yaml ps
```

Swagger is served by each container: Platform `http://127.0.0.1:8001/docs`, Forecast `:8002/docs`, Knowledge `:8003/docs`, Agent `:8004/docs`, and Anomaly `:8005/docs`. The console is `http://127.0.0.1:5173`; the authenticated gateway is `http://127.0.0.1:8080`.

## Admin data and model flow

Sign in as admin, open **Data & models**, and upload a new `meter_readings_raw_*.csv` or `.csv.gz` file (maximum 50 MiB). Duplicate content returns its existing job; reusing the same filename with different bytes returns 409. Data is added to Azure Blob/Azurite and Bronze Postgres, then the Silver candidate worker trains a versioned challenger. Poll job status in the console or `GET /api/v1/platform/datasets/{run_id}`.

The worker compares common numeric feature columns against the prior active `anomaly_features.parquet` snapshot. Maximum PSI above 0.05 atomically updates `services/anomaly/models/champion.txt`; otherwise the prior active feature and score files remain. Unknown drift does not promote. The Anomaly API reloads model and score state on its next authenticated anomaly request after the pointer changes.

Check `GET /api/v1/platform/drift` and `/api/v1/platform/models` as admin. Inspect `docker compose logs -f candidate-worker platform-api anomaly-api` for local diagnostics. API errors carry `request_id` for correlation.

## Roll back a promoted model

From the repository root, run the existing rollback action against the local artifact directory:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile jobs run --rm --entrypoint python anomaly-model-gate -m app.model_gate rollback --model-dir /models
```

Record the returned rollback version and run `docker compose --env-file .env -f infra/compose.yaml --profile apps restart anomaly-api` to reload it immediately.

## Degraded dependencies

- `gateway` waits on healthy APIs; a stopped upstream returns a uniform 503 envelope.
- Knowledge uses local hash embeddings and stub LLM by default; it requires neither an external API key nor outbound network access.
- Agent reports degraded Forecast/Anomaly/Knowledge context in its plan/briefing while keeping its human approval gate.
- Candidate worker leaves a failed job visible and does not move the champion pointer. Check job error and worker logs before retrying with a new upload.
