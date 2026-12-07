# Platform infrastructure

## Local services

`compose.yaml` provides PostgreSQL 16, Azurite for local Blob Storage development, MLflow backed by PostgreSQL, Prefect, the APIs, Nginx, and optional Prometheus/Grafana. Three separately built medallion images execute only under the `jobs` profile:

1. **Bronze** hashes raw files, writes them to the configured Azure Blob container, reads CSV/CSV.GZ rows back from Blob, and stores the raw cells plus content-addressed locations in `bronze.raw_rows` and `bronze.files`.
2. **Silver** consumes the Bronze Postgres rows, downloads the registered source objects to run the existing clean-data pipeline, writes canonical records to `silver.records`, and trains a versioned candidate model. Candidate weights are stored in the shared model volume; Silver never changes the champion pointer.
3. **Gold** publishes model outputs to `gold.model_outputs` with run and model-version provenance.

The SQL schemas are initialized from `contracts/tables.sql` and `postgres/002_medallion.sql` when the PostgreSQL volume is first created. The shared contract tables remain in `public`; the three layer schemas hold medallion data and metadata. Raw source bytes remain immutable in Blob; Bronze Postgres stores CSV row values as JSONB and keeps pointers for non-CSV files.

### Start the medallion pipeline

From `gridsense_starter/gridsense/infra`, copy `../.env.example` to `../.env` and set the database role passwords, `JWT_SECRET`, Argon2 `PLATFORM_USERS_JSON`, and `AZURE_STORAGE_CONNECTION_STRING`. Keep `.env` untracked. For local Azurite, use this development-only connection string:

```text
DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://azurite:10000/devstoreaccount1;
```

Start the one-shot pipeline first so the shared clean-data volume is populated before the APIs become healthy:

```powershell
docker compose --env-file ../.env -f compose.yaml --profile jobs build bronze silver gold pipeline mlflow
docker compose --env-file ../.env -f compose.yaml --profile jobs run --rm pipeline
docker compose --env-file ../.env -f compose.yaml --profile jobs build forecast-batch
docker compose --env-file ../.env -f compose.yaml --profile jobs run --rm --no-deps forecast-batch
```

Run the medallion and quality report jobs on demand with `--profile jobs`; the
Prefect deployment has no active schedule for static sample data. The gateway
is available at gateway port 8080, console 5173, Platform Swagger at 8001, MLflow 5000, Prefect 4200, Prometheus
9090, and Grafana 3000. See [`../docs/runbooks/local-operations.md`](../docs/runbooks/local-operations.md)
for health checks, alerts, and rollback guidance.

The medallion containers run in order and exit after their batch completes. Re-running the command is safe: Blob names and Bronze records are content-addressed, Silver records have deterministic keys, and Gold outputs have `(run_id, item_id)` keys. Then start the interactive services:

```powershell
docker compose --env-file ../.env -f compose.yaml --profile apps --profile observability up --build -d
```

Do not run the compose project with production credentials against an untrusted dataset.

Use `docker compose --env-file ../.env -f compose.yaml down` to stop services. `down -v` also deletes the local Postgres, Blob, clean-data and model volumes.

### Application images

The `apps` Compose profile includes Platform, Anomaly, Forecast APIs, the unified console, gateway, MLflow, and Prefect. Knowledge/RAG and Agent services are not started in this phase:

```powershell
docker compose --env-file ../.env -f compose.yaml --profile apps --profile observability up --build -d
```

Silver produces a **candidate** model and score file. The anomaly API requires a reviewed champion model before it can become ready. If no local champion exists, the anomaly API returns 503 while other services remain available. No model binaries are committed. After a model owner supplies a reviewed gate report, pass it through `anomaly-model-gate` or `forecast-model-gate`; these services require an approval identity and preserve one rollback pointer. Do not use classification accuracy to gate anomaly ranking; use the anomaly squad's documented ranking metrics.

The anomaly API currently does not expose Prometheus metrics; its squad should add `/metrics` before it is scraped. The production Azure storage connection string belongs in an uncommitted `.env` locally or a secret store in deployment. Do not commit credentials or use the Azurite development key in cloud environments. Container image tags must identify a commit or release; never use `latest`.

Platform identities are bootstrapped from Argon2id `PLATFORM_USERS_JSON` entries on first start, then stored persistently in PostgreSQL by migration `004_identity.sql`. Signup creates an operator account; admins can add role names, bounded by a built-in base role's permission set, and assign accounts to those roles. Swagger is bound to loopback only at `http://localhost:8001/docs`. Gateway authorization checks role permissions and mints short-lived operator-compatible service JWTs for Forecast and Anomaly upstream APIs.
