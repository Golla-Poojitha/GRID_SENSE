# Local operations runbook

## Start and check the local stack

From `gridsense_starter/gridsense`, copy `.env.example` to `.env`, fill local
values, and start the interactive services:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile apps --profile observability up --build -d
docker compose --env-file .env -f infra/compose.yaml ps --all
```

Run the medallion and quality-report jobs on demand:

```powershell
docker compose --env-file .env -f infra/compose.yaml --profile jobs up --build --abort-on-container-exit bronze silver gold pipeline
```

For Prefect's on-demand deployment, start the jobs profile with `prefect-deploy`
after the Prefect API is healthy. No schedule is enabled for the bundled static
dataset.

## Alert response

- `GridSensePlatformDown` or `GridSenseForecastDown`: check
  `docker compose ... logs --tail 100 platform-api forecast-api postgres`, then
  inspect `/ready` on `http://127.0.0.1:8080/ready`.
- A failed pipeline job: inspect Bronze, Silver, Gold, and pipeline logs in
  order. Do not delete named volumes while investigating. Check the generated
  aggregate report under `docs/reports/` and compare row counts after a retry.
- PostgreSQL unavailable: restore the `postgres` service and wait for its
  health check; dependent APIs return a structured 503. Do not treat missing
  data as zero or promote a candidate to clear an alert.
- Gateway 401/403: check the login token and assigned role. Gateway 502/503:
  check upstream readiness and preserve the `X-Request-ID` when correlating
  service logs.
- Swagger UI: `http://localhost:8001/docs`; the Platform API is loopback-bound.
  Public signup always assigns `operator`; admins can manage users and bounded
  custom roles at `/admin/users` or `/api/v1/platform/{roles,users}`.
- Anomaly behavior is degraded when the anomaly API is not ready. Use its
  `/ready` and `/model-info` endpoints and its owner runbook; do not infer a
  model result from an empty response.
- If Anomaly reports `Missing dependency: champion model`, Silver has produced
  only a candidate. Obtain an owner-reviewed ranking-metric gate and approval
  before promotion; never point the service at a candidate as a fallback.

## Model changes

Record code revision, dataset hash, parameters, and validation/test metrics in
MLflow. Use the service's agreed holdout metrics. A candidate is not a champion
until an authorized reviewer runs the explicit model gate with an approval
identity. The previous pointer can be restored with the gate's one-step
rollback command. Do not call the anomaly scoring command as a promotion gate;
its current implementation updates its local champion pointer.

## Stop

```powershell
docker compose --env-file .env -f infra/compose.yaml down
```

This preserves named volumes. `down -v` deletes local state and is not part of
routine recovery.
