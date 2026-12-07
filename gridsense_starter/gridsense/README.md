# GridSense: integrated capstone starter

Five squads build one product: a control-room platform for an electricity distribution utility.
This folder contains the GridSense project, shared contracts, synthetic starter data and squad instructions.

## Read in this order
1. `docs/GridSense_Capstone_Project_Brief.pdf` : the full brief (architecture, flows, algorithms, standards, evaluation).
2. The `README.md` inside the folder your squad owns (see the table below).
3. `contracts/` : the shared tables, conventions and starter API specifications every squad must respect.
4. `data/README.md` and `data/DATA_CARD.md` : what data you have and what it is not.

## Who owns what
| Squad | Concept | Works in | Brief section |
|---|---|---|---|
| Platform and MLOps | MLOps, data engineering, DevOps | `services/platform/`, `infra/`, `contracts/`, `tests/integration/`, shell of `console/` | 8.1 |
| Anomaly Intelligence | Machine learning | `services/anomaly/`, `console/src/features/anomalies/` | 8.2 |
| Forecasting | Deep learning | `services/forecast/`, `console/src/features/forecast/` | 8.3 |
| Knowledge | GenAI and RAG | `services/knowledge/`, `console/src/features/knowledge/` | 8.4 |
| Operations Agent | Agentic AI | `services/agent/`, `console/src/features/operations/` | 8.5 |

## Folder map
```
contracts/          shared tables, conventions, starter OpenAPI specs
data/               raw data and documents supplied by the programme (read only)
services/<name>/    one FastAPI service per squad (you create the code)
console/            one React application, one panel per squad
infra/              Docker Compose, gateway and CI/CD (Platform builds it)
tests/integration/  end-to-end scenarios the whole system must pass
docs/               brief, templates for decisions, model cards, runbooks
```

## Rules that apply to everyone
- FastAPI for every service, React with TypeScript for the console, PostgreSQL as the shared store, Docker and Compose, GitHub with pull requests.
- Work on branches. Reach `main` only through reviewed pull requests with passing checks.
- Never commit secrets. Copy `.env.example` to `.env` and keep `.env` out of git.
- Services talk to each other only through their documented APIs and the shared tables.
- Nothing in `data/` is edited in place. Cleaned data is produced by the pipeline, not by hand.
- Every squad documents its decisions (templates in `docs/`).

## What is deliberately not provided
Forecast, Knowledge and Agent API images are still supplied by their owning squads. This starter includes the Platform API stub and Docker build, as well as the Anomaly API/console images.

## Start the project (Windows PowerShell)

From this directory (`gridsense_starter\gridsense`), create the local environment file once:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit `.env` and set fresh local values for `DB_PASSWORD`, `APP_DB_PASSWORD`, `PIPELINE_DB_PASSWORD`, `MLFLOW_DB_PASSWORD`, `JWT_SECRET` (at least 32 characters), `PLATFORM_USERS_JSON`, and `GRAFANA_ADMIN_PASSWORD`. `PLATFORM_USERS_JSON` must contain Argon2id hashes; create one with `python -m app.password_hash` from `services/platform` or migrate a local plaintext config with `python -m app.password_hash --migrate-env` after loading it into your environment. Use the local Azurite connection string documented in [`infra/README.md`](infra/README.md). Keep `.env` local and never commit it.

On first run, populate the shared persistent clean-data volume and train a Silver candidate. The job writes model files only under the ignored local Anomaly model directory; it does not replace its champion:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile jobs build bronze silver gold pipeline mlflow
docker compose --env-file .env -f infra/compose.yaml --profile jobs run --rm pipeline
docker compose --env-file .env -f infra/compose.yaml --profile jobs build forecast-batch
docker compose --env-file .env -f infra/compose.yaml --profile jobs run --rm --no-deps forecast-batch
```

Then start PostgreSQL, Azurite, MLflow, Prefect, Platform, Anomaly and Forecast APIs, the Nginx gateway, unified console, and local monitoring:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile apps --profile observability up --build -d
```

Open the console at `http://127.0.0.1:5173`, gateway at `http://127.0.0.1:8080`, MLflow at `http://127.0.0.1:5000`, Prefect at `http://127.0.0.1:4200`, Prometheus at `http://127.0.0.1:9090`, and Grafana at `http://127.0.0.1:3000`. Use the configured local Argon2 user to log in. Check readiness and logs with:

```powershell
docker compose --env-file .env -f infra/compose.yaml ps --all
Invoke-RestMethod http://127.0.0.1:8080/ready
docker compose --env-file .env -f infra/compose.yaml logs --tail 50 platform-api gateway forecast-api anomaly-api
```

Rerun the medallion ingestion and quality report on demand. Repeat this command to verify idempotency; generated reports are written under `docs/reports/`, never in `data/raw/`:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile jobs up --build --force-recreate --abort-on-container-exit bronze silver gold pipeline
```

The Nginx gateway routes Forecast and Anomaly API requests and enforces role checks. `/api/v1/auth/me` accepts any configured role; Platform pipeline-status, drift, and models routes require `admin`. Drift remains empty until a validated detector is integrated. A Silver-trained model is a candidate only; promotion requires the explicit reviewed model gate and approval identity.

The local Platform Swagger UI is available at [http://localhost:8001/docs](http://localhost:8001/docs); the Platform OpenAPI document is at `http://localhost:8001/openapi.json`. The web console remains at `http://localhost:5173`. Additive auth endpoints include `POST /api/v1/auth/register` (public signup always gets the operator base role), plus admin-only `GET/POST /api/v1/platform/users` and `/api/v1/platform/roles`. The initial users in `PLATFORM_USERS_JSON` are seeded once into PostgreSQL; new users and roles persist in PostgreSQL. Admin-created roles inherit a built-in base role and can only remove, not add, its permissions. JWT sessions persist across page refreshes in the current browser tab and expire after one hour.

The Platform contract change for signup, user management, and role management is additive. Flag the Console and API consumers for contract review before merge.

Register the inactive Prefect deployment on demand:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile jobs run --rm prefect-deploy
```

Run local Python, contract, Compose, pipeline-idempotency, and API role checks with the commands in [`.github/workflows/local-stack.yml`](.github/workflows/local-stack.yml). RAG is intentionally excluded from this phase.

Stop the stack and preserve local data with:

```powershell
docker compose --env-file .env -f infra/compose.yaml down
```

`down -v` also deletes the local PostgreSQL, Blob, clean-data and model volumes.
