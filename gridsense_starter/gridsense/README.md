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

## Architecture

The diagram shows the local Docker Compose topology. Azurite provides the local Azure Blob-compatible Bronze store; the service APIs and their data remain on the local Compose network.

```mermaid
flowchart LR
    operator[Admin or Operator] --> console[React + TypeScript Console<br/>127.0.0.1:5173]
    console -->|JWT /api/v1| gateway[Nginx Gateway<br/>127.0.0.1:8080<br/>RBAC + request IDs]

    subgraph APIs[GridSense API containers]
        platform[Platform FastAPI<br/>:8001]
        forecast[Forecast FastAPI<br/>:8002]
        knowledge[Knowledge / RAG FastAPI<br/>:8003]
        agent[Operations Agent FastAPI<br/>:8004]
        anomaly[Anomaly FastAPI<br/>:8005]
    end

    gateway --> platform
    gateway --> forecast
    gateway --> knowledge
    gateway --> agent
    gateway --> anomaly
    agent -->|forecast, anomaly, knowledge APIs| forecast
    agent --> anomaly
    agent --> knowledge
    knowledge -->|authenticated internal API calls| gateway

    subgraph Data[Local Medallion data pipeline]
        raw[(Read-only raw CSV data)] --> bronze[Bronze container]
        bronze -->|immutable source files| blob[(Azurite Blob<br/>Bronze layer)]
        bronze -->|file manifest + hashes| postgres[(PostgreSQL 16<br/>Bronze manifest, app tables, Gold outputs)]
        blob --> silver[Silver container / candidate worker]
        silver --> clean[(Persistent clean-data volume<br/>Silver tables)]
        silver -->|candidate model + metrics| mlflow[MLflow tracking / registry]
        clean --> gold[Gold container]
        gold -->|versioned anomaly model outputs| postgres
        silver -->|pipeline runs / quality metadata| postgres
        mlflow --> postgres
        clean -->|clean tables| forecast_batch[Forecast batch job]
        forecast_batch -->|persisted forecasts.parquet| clean
    end

    platform -->|admin raw-data uploads| blob
    platform -->|users, roles, pipeline and model metadata| postgres
    forecast -->|clean data + persisted forecasts| clean
    anomaly --> clean

    subgraph Ops[Local orchestration and observability]
        prefect[Prefect server + worker<br/>manual jobs; schedule inactive]
        prometheus[Prometheus]
        grafana[Grafana dashboards / alerts]
    end
    prefect -. orchestrates on-demand jobs .-> bronze
    prefect -. orchestrates on-demand jobs .-> silver
    prefect -. orchestrates on-demand jobs .-> gold
    platform -. /metrics .-> prometheus
    forecast -. /metrics .-> prometheus
    anomaly -. /metrics .-> prometheus
    knowledge -. /metrics .-> prometheus
    agent -. /metrics .-> prometheus
    prometheus --> grafana
```

## Rules that apply to everyone
- FastAPI for every service, React with TypeScript for the console, PostgreSQL as the shared store, Docker and Compose, GitHub with pull requests.
- Work on branches. Reach `main` only through reviewed pull requests with passing checks.
- Never commit secrets. Copy `.env.example` to `.env` and keep `.env` out of git.
- Services talk to each other only through their documented APIs and the shared tables.
- Nothing in `data/` is edited in place. Cleaned data is produced by the pipeline, not by hand.
- Every squad documents its decisions (templates in `docs/`).

Knowledge and Operations Agent each run in their own Compose container. All services remain local; image publication and cloud deployment are intentionally out of scope.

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

Then start PostgreSQL, Azurite, MLflow, Prefect, Platform, Anomaly, Forecast, Knowledge, and Agent APIs, the Silver candidate worker, Nginx gateway, unified console, and local monitoring:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile apps --profile observability up --build -d
```

Open the unified console at `http://127.0.0.1:5173`, gateway at `http://127.0.0.1:8080`, MLflow at `http://127.0.0.1:5000`, Prefect at `http://127.0.0.1:4200`, Prometheus at `http://127.0.0.1:9090`, and Grafana at `http://127.0.0.1:3000`. Use the configured local Argon2 user to log in. The console exposes Forecast, Anomalies, Operations, Knowledge, Users & roles, and (for admins) Data & models. Check readiness and logs with:

```powershell
docker compose --env-file .env -f infra/compose.yaml ps --all
Invoke-RestMethod http://127.0.0.1:8080/ready
docker compose --env-file .env -f infra/compose.yaml logs --tail 50 platform-api gateway forecast-api anomaly-api knowledge-api agent-api candidate-worker
```

Rerun the medallion ingestion and quality report on demand. Repeat this command to verify idempotency; generated reports are written under `docs/reports/`, never in `data/raw/`:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile jobs up --build --force-recreate --abort-on-container-exit bronze silver gold pipeline
```

The Nginx gateway routes Forecast, Anomaly, Knowledge, Agent, and Platform API requests and enforces JWT role checks. `/api/v1/auth/me` accepts any configured role; Platform pipeline-status, drift, models, and dataset lifecycle routes require `admin`/`rawdata:manage`. Uploading a new `meter_readings_raw_*.csv[.gz]` in the admin console stores it immutably in Bronze and starts a Silver challenger run. Maximum feature PSI above 0.05 promotes the new immutable model version; missing baseline data never promotes. The Anomaly API reloads model and scores on the next request after promotion. See the local [integrated stack runbook](docs/runbooks/local-integrated-stack.md) for thresholds, troubleshooting, and rollback.

Local Swagger UIs are available at Platform [http://localhost:8001/docs](http://localhost:8001/docs), Forecast [http://localhost:8002/docs](http://localhost:8002/docs), Knowledge [http://localhost:8003/docs](http://localhost:8003/docs), Agent [http://localhost:8004/docs](http://localhost:8004/docs), and Anomaly [http://localhost:8005/docs](http://localhost:8005/docs). Additive auth endpoints include `POST /api/v1/auth/register` (public signup always gets the operator base role), plus admin-only `GET/POST /api/v1/platform/users` and `/api/v1/platform/roles`. The initial users in `PLATFORM_USERS_JSON` are seeded once into PostgreSQL; new users and roles persist in PostgreSQL. Admin-created roles inherit a built-in base role and can only remove, not add, its permissions. JWT sessions persist across page refreshes in the current browser tab and expire after one hour.

The Platform contract changes for signup, user management, role management, and dataset lifecycle are additive. Flag Platform/Anomaly, Forecast, Agent, Knowledge, and Console consumers for review before merge.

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
