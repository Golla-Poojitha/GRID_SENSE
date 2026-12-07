# services/forecast: Demand Forecasting Service

**Concept:** Deep learning (time series) · **Brief section:** 8.3  
**Mission:** Predict each feeder's load (kW) for every hour of the next day (`H=24`), benchmark honestly against naive and Ridge baselines on rolling-origin folds, and serve persisted forecasts cleanly.

## Architecture
- `app/core/`: config, HS256 JWT role checks (`operator`, `planner`), uniform `{code, message, request_id}` errors, structured JSON logging, Prometheus `/metrics`.
- `app/repositories/`: `CleanDataRepository` (Parquet or PostgreSQL), `ForecastRepository` (idempotent upserts), `model_store` (portable CPU bundles + `champion.txt` + optional MLflow logging).
- `app/services/`:
  - `features.py`: IST calendar features (`Asia/Kolkata`), causal `<=2h` gap fill, planned vs. unplanned outages.
  - `windows.py`: train-only `FeederScaler`, non-leaking `168h -> 24h` sliding windows, Variant A (`none`) vs. Variant B (`oracle`) weather modes.
  - `baselines.py`: `SameHourYesterday`, `SameHourLastWeek`, `RidgeForecaster`.
  - `models_dl.py`: `GlobalRNNForecaster` (GRU/LSTM + optional linear skip), `TemporalConvForecaster` (dilated causal TCN).
  - `training.py` & `evaluation.py`: masked Huber/Pinball loss, gradient clipping, early stopping, rolling-origin evaluation, slice breakdowns, promotion gate.
  - `inference.py` & `drift.py`: batch forecast job, `forecast_errors` backfill, PSI/KS drift checks.
- `app/api/v1/`: `/api/v1/forecast/{feeder_id}`, `/api/v1/forecast/summary`, `/api/v1/forecast/{feeder_id}/accuracy`, plus `/health`, `/ready`, `/model-info`, `/metrics`.

## Local Quickstart (Windows PowerShell from `services/forecast/`)
```powershell
# 1. Prepare local clean parquet tables if Platform pipeline hasn't run yet
python -m scripts.prepare_clean_tables

# 2. Run baselines + rolling-origin evaluation (CPU, fast)
python -m scripts.run_train --mode baselines --promote

# 3. Or run full DL comparison (local CPU or Colab/Kaggle GPU)
python -m scripts.run_train --mode all --models gru residual_skip_gru lstm tcn --weather-ablation --device cuda --promote

# 4. Generate persisted forecasts + daily errors
python -m scripts.run_batch_forecast

# 5. Run tests & start API
python -m pytest -q
python -m uvicorn app.main:app --reload --port 8002
```

## Colab / Kaggle GPU Training Workflow
1. Copy/clone `services/forecast/` and upload `gridsense/clean/*.parquet` (`feeders`, `clean_load`, `weather`, `outage_events`, `holidays`).
2. Run `python -m scripts.run_train --mode all --models gru residual_skip_gru lstm tcn --weather-ablation --device cuda --promote`.
3. Download `services/forecast/models/<version>/` (CPU `weights.pt`, `scaler.json`, `model_info.json`, `eval_report.json`) and `champion.txt` back to local `services/forecast/models/`.
