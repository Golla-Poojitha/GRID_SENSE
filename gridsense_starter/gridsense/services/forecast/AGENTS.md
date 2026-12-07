# AGENTS.md — GridSense Demand Forecasting (Member C)

Guide for AI coding agents and teammates working on the forecasting feature of GridSense.
Read this before changing anything under `services/forecast/` or `console/src/features/forecast/`.

Authoritative specs: `docs/GridSense_Capstone_Project_Brief.pdf` (Sections 5, 6, 7, 8.3, 9, 11.2),
`contracts/tables.sql`, `contracts/conventions.md`, and `contracts/api/forecast.yaml`.
If this file and a contract disagree, the contract wins.

---

## 1. What this feature does

Predict hourly electricity demand (`load_kw`) for all 12 distribution feeders (`F01`–`F12`)
over the next 24 hours (`H = 24`), benchmark honestly against naive and linear baselines
on identical expanding-window rolling-origin folds, and serve persisted forecasts and
accuracy metrics through FastAPI and the Forecast Explorer React panel.

Consumers of this service:
- **Forecast Explorer panel** (`console/src/features/forecast/`)
- **Operator Home** (Member A) — calls `GET /api/v1/forecast/summary` for tomorrow's peaks
- **Operations Agent** (Member D) — tool `get_forecast` calls `GET /api/v1/forecast/{feeder_id}`
- **Platform Health / Drift** (Member A/C) — `forecast_errors`, `/metrics`, `/model-info`

---

## 2. Ownership (do not edit other squads' folders)

- **Owned here:** `services/forecast/`, `console/src/features/forecast/`, and forecast docs in `docs/decisions/forecast-*.md`, `docs/model_cards/forecast_model_card.md`, `docs/runbooks/forecast_runbook.md`.
- **Owned by Member A (do not edit without PR):** `contracts/`, `infra/`, `console/src/app/`, `console/src/api/`, `console/vite.config.ts`.
- **Read-only:** `data/raw/` (never edit raw files).

---

## 3. Layout of `services/forecast/`

```text
services/forecast/
  app/
    main.py                  create_app() + lifespan: loads champion bundle, clean tables, and persisted forecasts ONCE
    core/
      config.py              All settings & thresholds (Docker-safe REPO_DIR); loads gridsense/.env
      security.py            HS256 Bearer JWT verification; require_role("operator", "planner"); fail-closed 503 if JWT_SECRET empty
      errors.py              Uniform error envelope {code, message, request_id}
      logging.py             Structured JSON request logs + thread-safe Prometheus /metrics formatter
      request_id.py          Accept/generate X-Request-ID and echo on every response
    repositories/            Data & artifact I/O only — zero ML logic, zero FastAPI imports
      clean_repo.py          Unified read door for clean_load, weather, feeders, outage_events, holidays (Parquet or Postgres)
      forecast_repo.py       Idempotent upserts & reads for forecasts and forecast_errors
      model_store.py         Versioned CPU model bundles (weights.pt / model.joblib, scaler.json, model_info.json, eval_report.json) + champion.txt + optional MLflow logging
    services/                Pure ML/DL & domain logic — zero FastAPI imports
      features.py            Asia/Kolkata calendar features, causal <=2h input ffill, planned vs unplanned outage flags
      windows.py             Strictly train-only FeederScaler, non-leaking 168h -> 24h windows, Variant A ("none") vs Variant B ("oracle") weather modes
      baselines.py           SameHourYesterday, SameHourLastWeek, RidgeForecaster
      models_dl.py           PyTorch GlobalRNNForecaster (GRU, LSTM, residual_skip_gru) & TemporalConvForecaster (TCN)
      training.py            Deterministic training loop (masked Huber/Pinball loss, AdamW, grad clip, early stopping) + promotion gate
      evaluation.py          WAPE/MAE/RMSE/Skill, 6-fold rolling-origin cutoffs, slice breakdowns (feeder/hour/day_type/temp/outage/horizon)
      inference.py           run_batch_forecast() + backfill_forecast_errors()
      drift.py               PSI / KS covariate drift + error-drift retraining trigger
    schemas/forecast.py      Pydantic v2 contracts (starter fields + additive actual_kw, as_of, is_stale, mae, rated_kw, peak_utilization_pct, p10_kw, p90_kw)
    api/v1/forecast.py       Plain def routes: /api/v1/forecast/summary, /api/v1/forecast/{feeder_id}, /api/v1/forecast/{feeder_id}/accuracy
    api/v1/health.py         Root routes (no auth): /health, /ready, /model-info, /metrics
  scripts/
    prepare_clean_tables.py  Standalone clean parquet prep if Platform's pipeline hasn't run yet
    run_train.py             6-fold rolling-origin benchmark + honest gate + final refit (CPU or Colab/Kaggle GPU --device cuda)
    run_batch_forecast.py    Generates next-24h persisted forecasts + backfills forecast_errors
    make_dev_token.py        Generates local HS256 dev JWT (--role operator|planner)
  tests/                     pytest suite (unit/leakage, API, contract, PyTorch DL tests)
  models/                    GENERATED (git-ignored): <version>/ + champion.txt
  Dockerfile                 python:3.12-slim, torch==2.5.1+cpu, non-root appuser, HEALTHCHECK
  requirements.txt           Pinned runtime deps (CPU PyTorch wheel)
  requirements-dev.txt       Runtime + pytest + httpx
  pyproject.toml             pytest pythonpath config
  VIVA_NOTES.md              Brief §11.2 / §11.6 / §11.7 viva probe quick-reference
```

**Architecture rules:**
- Routers never contain ML logic; `services/` never imports FastAPI.
- All data access goes through `repositories/` (`CLEAN_DIR` Parquet when `DATABASE_URL` is empty; PostgreSQL when `DATABASE_URL` is set).
- Always register `/summary` before `/{feeder_id}` in `api/v1/forecast.py`.

---

## 4. Commands (run from `services/forecast/`)

### Local Python (without Docker)
```powershell
pip install -r requirements-dev.txt
python -m scripts.prepare_clean_tables                  # only if gridsense/clean/ isn't populated yet
python -m scripts.run_train --mode baselines --promote  # fast CPU baselines (or --mode all --device cuda on Colab)
python -m scripts.run_batch_forecast                    # writes forecasts.parquet / Postgres forecasts table
python -m pytest -q                                     # all tests must pass
python -m uvicorn app.main:app --reload --port 8002     # Swagger UI at http://127.0.0.1:8002/docs
```

### Docker (Docker Desktop running; `gridsense/.env` has `JWT_SECRET`)
```powershell
docker build -t gridsense-forecast .

# 1) Generate clean tables if gridsense/clean/ does not exist yet
docker run --rm --env-file ..\..\.env -v ${PWD}\..\..\clean:/app/clean -v ${PWD}\..\..\data\raw:/app/data/raw:ro gridsense-forecast python -m scripts.prepare_clean_tables

# 2) Generate persisted next-24h forecasts using champion.txt
docker run --rm --env-file ..\..\.env -v ${PWD}\..\..\clean:/app/clean -v ${PWD}\models:/app/models -v ${PWD}\..\..\data\raw:/app/data/raw:ro gridsense-forecast python -m scripts.run_batch_forecast

# 3) Start API on port 8002
docker run --rm --name forecast-api -p 8002:8000 --env-file ..\..\.env -v ${PWD}\..\..\clean:/app/clean -v ${PWD}\models:/app/models -v ${PWD}\..\..\data\raw:/app/data/raw:ro gridsense-forecast

# 4) Dev token & smoke check (in a second terminal)
$token = docker exec forecast-api python -m scripts.make_dev_token --role operator
Invoke-RestMethod http://127.0.0.1:8002/ready
Invoke-RestMethod http://127.0.0.1:8002/model-info
Invoke-RestMethod -Uri "http://127.0.0.1:8002/api/v1/forecast/F01?horizon=24" -Headers @{ Authorization = "Bearer $token" }
```

Order matters: `prepare_clean_tables` (or Platform pipeline) -> `models/<version>/` + `champion.txt` -> `run_batch_forecast` -> start/restart `forecast-api`.

### Console (`console/`)
```powershell
npm ci
npm run typecheck
npm test
npm run build
```
To mount the Forecast Explorer panel in Member A's shell:
- Route `/forecast` -> `console/src/features/forecast/ForecastExplorer.tsx`
- Proxy `/api/v1/forecast` -> `http://127.0.0.1:8002` (or via NGINX gateway in Compose)

---

## 5. Key Data & ML Decisions (measured evidence)

- **Data span:** 12 feeders (`F01`–`F12`), 4 weather zones (`Z1`–`Z4`), 181,806 clean feeder-load hours (`2022-12-31 18:30 UTC` to `2024-09-30 17:30 UTC`). Demo clock `as_of` = last loaded hour + 1h (`2024-09-30T18:30:00Z`). Oct–Dec 2024 is held back.
- **Gaps & outages:** 1–2h input gaps use causal `ffill(limit=2)` (`is_estimated=1`); `F10`'s 120h gap is never filled and windows touching it are excluded. All 159 `load_kw == 0` hours match `outage_events.csv` (real outages, so WAPE is used instead of MAPE).
- **Window & scaling:** `L = 168h -> H = 24h` direct multi-output with Future-Conditioned Horizon Decoder. `FeederScaler` fits per-feeder `mean`/`std` strictly on training rows (`ts_start < val_start`). Calendar features are extracted strictly in `Asia/Kolkata`.
- **Weather leakage:** Observed weather only (`weather_mode="none"` served). Variant B (`oracle`) ablation on `gru` scored `0.0418 ± 0.0024` vs Variant A `0.0405 ± 0.0007` — serving Variant A avoids leakage with zero accuracy penalty.
- **Champion selection (6-fold rolling-origin WAPE):**
  - `residual_skip_gru` (`forecast-dl-v1`): **`0.0368 ± 0.0020`** (MAE `2.47`, RMSE `4.21`, Skill `+0.486`, beat Ridge by **28.23%** across 6/6 folds)
  - `lstm` `0.0398`, `gru` `0.0405`, `tcn` `0.0436`, `ridge` (`forecast-ridge-v1`) `0.0512`, `naive_last_week` `0.0718`, `naive_yesterday` `0.1156`.
- **Rollback:** Set `services/forecast/models/champion.txt` to `forecast-ridge-v1`, re-run `scripts.run_batch_forecast`, and restart `forecast-api`.

---

## 6. Known Pitfalls (do not reintroduce)

- **Never commit `models/`, `clean/`, `mlruns/`, `.env`, or `node_modules/`.** Share pre-trained `services/forecast/models/` bundles out-of-band or via MLflow / Docker volume.
- **Python 3.12 in Docker:** Keep `FROM python:3.12-slim` so `numpy==1.26.4` and `torch==2.5.1+cpu` install from prebuilt wheels without needing `gcc`.
- **Route ordering:** `/api/v1/forecast/summary` must stay defined before `/api/v1/forecast/{feeder_id}`.
- **PyTorch CPU portability:** Always save `state_dict` on CPU and load with `torch.load(..., map_location="cpu", weights_only=False)`.
- **No future interpolation:** Never use bidirectional `.interpolate()` across the full panel before window splitting (it leaks `t+1` into `t`); keep causal `ffill(limit=2)` on context inputs only.

## 7. Forecast chart actual-history behavior

- The Forecast Explorer's accuracy-window selector controls both the accuracy metric
  request and the actual-history range shown in the chart. Keep the selected window in
  the forecast query key so changing it refetches chart data.
- `horizon` continues to control future forecast points. The Forecast API's additive
  `history_window` query parameter (`7d`, `14d`, `30d`, `90d`, or `all`) controls the
  observed history returned in the additive `actuals` array. Callers that omit it keep
  the backwards-compatible behavior of receiving actual history matching `horizon`.
- Preserve missing observed hours as null values so the solid Actual line breaks across
  gaps. Do not zero-fill. Forecast stays dashed; actuals use a solid stroke.
- The shared `contracts/api/forecast.yaml` addition is documented in
  `docs/decisions/forecast-actual-history-overlay.md`; affected consumers must review it
  before merge.
- Verification for this behavior: the Forecast Explorer UI test confirms window changes
  issue a new chart query; the Forecast API test checks 7d history length and invalid
  window rejection. Live checks observed 168, 720, and 15,336 hourly actual slots for
  7d, 30d, and all respectively, with forecast points remaining at the selected horizon.
