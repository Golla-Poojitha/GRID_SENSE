# Runbook — Anomaly Detection Service (`anomaly-api`)

## 1. How to Tell It Is Healthy
- **Liveness:** `GET /health` returns `200 {"status": "ok"}`.
- **Readiness:** `GET /ready` (or `GET /anomaly-ready` via gateway) returns `200 {"status": "ready"}`. A `503` explicitly lists missing dependencies (`anomaly_scores` and/or `configured model artifact`).
- **Model provenance:** `GET /model-info` returns `model_version`, `run_id`, `scored_at`, and feature list.
- **Metrics:** `GET /metrics` exposes `anomaly_http_requests_total`, duration counters, and `anomaly_active_model_info`.

## 2. Common Failure Modes & Remediation

| Symptom | Likely Cause | Action |
|---|---|---|
| `/ready` returns `503` missing `anomaly_scores` or model | Scoring job has not run or `clean-data` / `models` volume is empty | Run `python -m app.repositories.clean_store` then `python -m app.services.scoring` (or Compose `silver` job), then restart `anomaly-api`. |
| Protected `/api/v1/anomalies*` returns `503` while `/ready` is `200` | `JWT_SECRET` is empty or shorter than 32 bytes | Verify `JWT_SECRET` in `.env` and restart `anomaly-api`. |
| `POST /api/v1/anomalies/{meter_id}/feedback` fails with `500` | `CLEAN_DIR` mounted read-only | Ensure `clean-data:/app/clean` is mounted read-write in `infra/compose.yaml`. |
| Scores reflect stale weights or old month | API loads champion model and scores once at startup (`lifespan`) | Re-run `clean_store` and `scoring`, then restart `anomaly-api`. |

## 3. Ingesting a New Month (Held-Back Oct–Dec 2024 Drill)
1. Place `meter_readings_raw_2024-10.csv.gz` (and updated feeder load/weather) in `data/raw/` (read-only).
2. Re-run `python -m app.repositories.clean_store` (reads `meter_readings_raw_*.csv.gz` automatically via glob — no code changes).
3. Re-run `python -m app.services.scoring` (updates `as_of` demo clock to last reading hour + 1 h and writes new scores).
4. Restart `anomaly-api` and verify `GET /model-info` shows the updated `scored_at`.

## 4. Rolling Back a Model
1. Identify the previous validated version directory under `services/anomaly/models/`.
2. Update `services/anomaly/models/champion.txt` to the previous version string (or run `python -m app.model_gate rollback ...`).
3. Restart `anomaly-api` (`docker compose -f infra/compose.yaml restart anomaly-api`).
4. Confirm `GET /ready` returns `200` and `GET /model-info` reports the rolled-back `model_version`.
