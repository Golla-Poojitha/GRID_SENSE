# GridSense

GridSense capstone starter for a control-room platform. Application code and data live under [`gridsense_starter/gridsense`](gridsense_starter/gridsense/).

## Local startup (Windows PowerShell)

The starter has a runnable Anomaly API and React console. You can start them directly in separate terminals using the commands below, or use the Docker medallion stack documented later in this file. Run the API setup once; for later starts, skip installation and cleaning when the clean data already exists.

### 1. Prepare and start the API

From the repository root, open a PowerShell terminal and run:

```powershell
cd gridsense_starter\gridsense\services\anomaly
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
$env:JWT_SECRET = "replace-with-a-local-secret-of-at-least-32-characters"
python -m app.repositories.clean_store
python -m app.services.scoring
python -m uvicorn app.main:app --reload --port 8001
```

The first clean-data build takes about 30 seconds. Keep this terminal open. The API is at `http://127.0.0.1:8001`; its interactive docs are at `http://127.0.0.1:8001/docs`.

### 2. Start the console

Open a second PowerShell terminal from the repository root:

```powershell
cd gridsense_starter\gridsense\console
npm install
npm run dev
```

Open `http://localhost:5173`. The Vite development server proxies API requests to the local Anomaly API.

### Optional: create a local operator token

In the API terminal, from `gridsense_starter\gridsense\services\anomaly`:

```powershell
python scripts\make_dev_token.py
```

Use the printed token as a Bearer token when calling protected API endpoints. Keep the local `JWT_SECRET` private and do not commit it.

## Project guidance

- [GridSense starter overview](gridsense_starter/gridsense/README.md)
- [Platform and MLOps startup and ownership notes](gridsense_starter/gridsense/services/platform/README.md)
- [Integration and team conventions](gridsense_starter/gridsense/AGENTS.md)

## Docker medallion stack

The Compose stack runs PostgreSQL, local Azurite Blob Storage, and the Bronze, Silver and Gold images in order. From the repository root:

```powershell
cd gridsense_starter\gridsense\infra
if (-not (Test-Path ..\.env)) { Copy-Item ..\.env.example ..\.env }
# Edit ../.env: set DB_PASSWORD, JWT_SECRET, and AZURE_STORAGE_CONNECTION_STRING.
docker compose --env-file ..\.env -f compose.yaml up --build
```

For a detached start use `docker compose --env-file ..\.env -f compose.yaml up --build -d`. Check batch status and logs with `docker compose --env-file ..\.env -f compose.yaml ps --all` and `docker compose --env-file ..\.env -f compose.yaml logs --tail 50 bronze silver gold`. The local Azurite connection string and optional application image profile are documented in the [infra README](gridsense_starter/gridsense/infra/README.md). Stop the stack with `docker compose --env-file ..\.env -f compose.yaml down`; `down -v` also deletes local database, Blob and model data.

### Start the Platform FastAPI stub

After the medallion stack has initialized PostgreSQL, start the Platform API image from `gridsense_starter\gridsense\infra`:

```powershell
docker compose --env-file ..\.env -f compose.yaml up --build -d platform-api
```

Set `PLATFORM_USERS_JSON` in the ignored local `.env` to a JSON object of users and roles (for example, `{"admin":{"password":"your-local-password","role":"admin"},"operator":{"password":"another-local-password","role":"operator"}}`). Use a unique `JWT_SECRET` of at least 32 characters. Login at `POST http://127.0.0.1:8000/api/v1/auth/login`; API docs are at `http://127.0.0.1:8000/docs`. The pipeline status, drift and models routes require an `admin` Bearer token. Other configured roles can call `GET /api/v1/auth/me`. Drift currently returns an empty list until a detector is integrated.
