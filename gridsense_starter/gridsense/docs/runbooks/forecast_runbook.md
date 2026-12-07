# Runbook entry

**Service:** `forecast-api` (`services/forecast/`)  
**Owner:** Forecasting Squad (Member C)

## How to tell it is unhealthy
- **Health / Readiness:** `GET /health` fails (container down) or `GET /ready` returns `503 Service Unavailable` with `{"code": "service_not_ready", "message": "Missing dependency: ..."}`.
- **Console / Agent symptoms:** Forecast Explorer shows `"Forecast service is not reachable or not ready. Try again shortly."` or a `"Stale relative to data as-of"` badge; Operations Agent logs degraded triage runs without forecast context.
- **Metrics & logs:** Elevated `5xx` counts on `forecast_http_requests_total` at `GET /metrics`, rising `forecast_errors.wape` (`> 0.046` for 3 consecutive days), or structured JSON error logs with matching `request_id`.

## First checks
1. **Check liveness, readiness, and active model:**
   ```powershell
   curl http://127.0.0.1:8002/health
   curl http://127.0.0.1:8002/ready
   curl http://127.0.0.1:8002/model-info
   ```
2. **Inspect container / service logs** (filter by `request_id` if debugging a specific UI error):
   ```powershell
   docker logs --tail 100 forecast-api
   ```
3. **Verify auth configuration and mounted volumes:**
   - If protected `/api/v1/forecast/*` routes return `503` while `/ready` is `200`, `JWT_SECRET` is missing in `.env` / Compose env.
   - Verify `services/forecast/models/champion.txt` points to an existing version folder containing `weights.pt` (or `model.joblib`), `scaler.json`, and `model_info.json`.
   - Verify clean upstream tables (`clean_load`, `weather`, `feeders`) and persisted `forecasts` exist in `CLEAN_DIR` or PostgreSQL (`DATABASE_URL`).

## Recovery
1. **Missing or stale persisted forecasts:**
   ```powershell
   # From services/forecast/ (or via docker exec forecast-api ...)
   python -m scripts.run_batch_forecast
   ```
   Restart `forecast-api` so the lifespan hook reloads the latest `forecasts` and `as_of` timestamp, then verify `GET /ready` returns `200`.
2. **Rollback a bad champion model (1-step reversible):**
   ```powershell
   # Point champion.txt back to the previous verified bundle (e.g. forecast-ridge-v1)
   Set-Content -NoNewline services/forecast/models/champion.txt "forecast-ridge-v1"
   # Or in MLflow: move the `champion` alias back to the previous model version
   cd services/forecast
   python -m scripts.run_batch_forecast
   ```
   Restart `forecast-api` and confirm `GET /model-info` reports `"model_version": "forecast-ridge-v1"` and `GET /ready` returns `200`.
3. **Retraining after drift or new monthly data (e.g., Oct–Dec 2024):**
   - Confirm Platform's ingestion pipeline loaded the new clean rows into `clean_load` and `weather`.
   - Run `python -m scripts.run_train --mode all --models residual_skip_gru --version forecast-dl-v2` (without `--promote` first), inspect `eval_report.json` against the gate, then promote only if all gate criteria pass.

## Escalation
- **Forecast model / inference / UI issues:** Contact Forecasting Squad (Member C).
- **Upstream missing `clean_load` or `weather` tables / quarantine anomalies:** Escalate to Data Pipeline owner (Member B).
- **PostgreSQL, NGINX gateway, JWT secret rotation, MLflow, or Compose networking:** Escalate to Platform Squad (Member A).
