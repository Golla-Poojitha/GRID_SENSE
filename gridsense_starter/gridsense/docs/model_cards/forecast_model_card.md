# Model, index or prompt card

**Name and version:** `forecast-dl-v1` (`residual_skip_gru`)  
**Squad:** Forecasting Squad (Deep Learning — Member C)  
**Purpose and intended users:** Predict hourly active power demand (`load_kw`) for the next 24 hours across all 12 distribution feeders (`F01`–`F12`) for control-room operators (tomorrow's peak & reserve margin), network planners (accuracy & slice error tracking), and the Operations Agent (`get_forecast` tool).

## Data
- **Sources:** Cleaned shared tables `clean_load` (181,806 valid rows across 12 feeders), `weather` (60,087 valid rows across 4 zones `Z1`–`Z4`), `feeders`, `outage_events` (59 outages: 49 unplanned, 10 planned), and `holidays` (19 illustrative dates).
- **Period:** `2023-01-01 00:00 IST` to `2024-09-30 23:00 IST` (`2022-12-31 18:30 UTC` to `2024-09-30 17:30 UTC`, 15,336 hours). **October–December 2024 is held back** for trainer review.
- **Cleaning & gaps:** Negative values and readings `> 2 × rated_kw` are quarantined upstream. All `159` zero-load hours match recorded outages (never treated as missing). Short 1–2h input gaps are filled causally (`ffill(limit=2)` with `is_estimated = 1.0`); `F10`'s 120-hour gap (`2023-11-09` to `2023-11-14`) is left missing and excluded from windows. Targets are never interpolated.
- **Data limits (from `data/DATA_CARD.md`):**
  - Data is **synthetic**, created for training — results prove method performance on this synthetic dataset, **not** on a real utility network.
  - Weather–calendar–demand relationships are simplified relative to real grids.
  - Weather is **observed-only** (no real NWP forecast archive).
  - The holiday list is illustrative.

## Method
- **Architecture (`GlobalRNNForecaster` with `residual_skip=True`):** One global PyTorch model serving all 12 feeders via a learned `FeederEmbedding(12, 8)` + normalized `log1p(rated_kw)` static context.
  - **Encoder:** 2-layer GRU (`hidden_size=64`, `dropout=0.2`) reading `L = 168` past hours of 15 normalized features (`load_scaled`, `load_diff_24h`, `temp_scaled`, `temp_sq_scaled`, `humidity_scaled`, cyclical IST `hour`/`dow`/`month`, `is_weekend`, `is_holiday`, `is_outage`, `is_estimated`).
  - **Future-Conditioned Direct Decoder (`H = 24`):** Concatenates final encoder state, feeder embedding, static feature, and known future covariates (`hour`/`dow`/`month`, `is_weekend`, `is_holiday`, `is_planned_outage` — **no future weather**, Variant A) to predict all 24 hours simultaneously.
  - **Linear Skip Highway:** `Linear(168, 24)` on normalized past load added to the GRU decoder output, combining linear seasonality with nonlinear residual learning.
- **Training discipline:** Strictly train-only per-feeder `FeederScaler`, masked Huber loss (`delta = 1.0`), `AdamW(lr=1e-3, weight_decay=1e-4)`, `ReduceLROnPlateau`, gradient norm clipping (`1.0`), early stopping on validation WAPE (`patience = 6`), fixed seed (`42`), CPU-portable weights (`weights.pt`, 227 KB).
- **Simpler alternatives compared on identical folds:** `SameHourYesterday`, `SameHourLastWeek`, `RidgeForecaster` (`alpha=50`), plain `gru`, `lstm`, and dilated causal `tcn`.

## Evaluation
- **Split design:** Expanding-window **6-fold rolling-origin backtest** (`2023-11-01`, `2024-01-01`, `2024-03-01`, `2024-05-01`, `2024-07-01`, `2024-08-15` UTC; 21-day validation, 28-day test per fold; never shuffled; includes Q4 2023 as the only prior-year Q4 analogue).
- **Primary metric:** WAPE (`Σ|y − ŷ| / Σ|y|`), chosen over MAPE because `load_kw = 0` during outages causes division by zero.

| Model | Rolling WAPE (mean ± std) | MAE (kW) | RMSE (kW) | Skill vs. Last Week |
|---|---:|---:|---:|---:|
| **`residual_skip_gru` (`forecast-dl-v1`)** | **`0.0368 ± 0.0020`** | **`2.47 ± 0.12`** | **`4.21 ± 0.67`** | **`+0.486`** |
| `lstm` | `0.0398 ± 0.0014` | `2.68 ± 0.06` | `4.47 ± 0.57` | `+0.443` |
| `gru` (Variant A, no future weather) | `0.0405 ± 0.0007` | `2.72 ± 0.09` | `4.56 ± 0.50` | `+0.434` |
| `gru` (Variant B, oracle future weather) | `0.0418 ± 0.0024` | `2.81 ± 0.09` | `4.71 ± 0.48` | `+0.416` |
| `tcn` | `0.0436 ± 0.0013` | `2.93 ± 0.08` | `4.87 ± 0.51` | `+0.390` |
| `ridge` (`forecast-ridge-v1`) | `0.0512 ± 0.0056` | `3.44 ± 0.32` | `5.52 ± 0.97` | `+0.285` |
| `naive_last_week` | `0.0718 ± 0.0171` | `4.81 ± 1.05` | `10.01 ± 3.67` | `0.000` |
| `naive_yesterday` | `0.1156 ± 0.0167` | `7.76 ± 1.00` | `14.52 ± 2.59` | `-0.613` |

`residual_skip_gru` beat `ridge` on **all 6 folds** (`21.7%` to `33.4%` relative WAPE reduction per fold; `28.23%` mean gain).

- **Slice error analysis (`residual_skip_gru`, last fold):**
  - **By day type:** `weekday` WAPE `3.58%` (`MAE 2.52 kW`), `weekend` `3.58%` (`MAE 2.09 kW`), `holiday` **`8.16%`** (`MAE 3.15 kW` — more than 2× lower than Ridge's `18.57%`, but still the hardest calendar slice due to only ~19 holiday dates in 21 months).
  - **By outage status:** `normal_hour` WAPE `3.60%` (`MAE 2.38 kW`) vs. `outage_hour` **`261.47%`** (`MAE 22.43 kW` — unplanned faults drop load to 0 unpredictably).
  - **By feeder:** Best on `F11` (`2.93%`), `F05` (`3.02%`), `F01` (`3.03%`); highest on `F06` (`5.55%`, single-hour spikes near `2 × rated_kw`) and `F02` (`5.50%`).
  - **By IST hour:** Most accurate during evening peak (`19:00–21:00 IST`: `2.87%–3.05%` WAPE); highest percentage WAPE at low-load night hours (`00:00`, `02:00`, `05:00 IST`: `4.39%–5.04%`, though absolute MAE is only `1.65–2.07 kW`).
  - **By temperature band:** `hot_gt30C` `3.08%`, `mild_20_30C` `3.65%`, `cool_lt20C` `4.47%`.
  - **By horizon lead:** Graceful degradation from `h=1` (`3.34%`) to `h=12` (`3.66%`) to `h=24` (`3.98%`).

## Limits and failure modes
- **Unplanned outages:** Cannot predict sudden faults (`storm_damage`, `conductor_snap`, `overload_trip`). Must not be used as a fault predictor.
- **Rare holidays & festivals:** Limited holiday examples (e.g., only one Diwali in history) cause higher holiday WAPE (`8.16%`).
- **Sudden weather fronts:** Because Variant A uses no future NWP weather, abrupt 24-hour temperature swings will increase error.
- **Unquarantined single-hour telemetry spikes:** Rare spikes just under `2 × rated_kw` inflate RMSE on `F06` and `F09`.
- **Not for automated protection/switching:** Forecasts support human load planning and reserve-margin triage only.

## Operation
- **Versioning & serving:** Stored as a versioned bundle under `services/forecast/models/<version>/` (`weights.pt`, `scaler.json`, `model_info.json`, `eval_report.json`) with active pointer `champion.txt` (and MLflow registry when configured). Batch job (`scripts/run_batch_forecast.py`) writes `forecasts` idempotently with `model_version`; FastAPI serves persisted rows so model runtime faults do not crash the console.
- **Monitoring:** `app/services/drift.py` tracks input covariate drift (PSI/KS on `load_kw`, `temp_c`, `humidity_pct`) and concept drift (rolling daily WAPE in `forecast_errors`).
- **Retraining rule:** Trigger challenger training when rolling 7-day WAPE exceeds `1.25 × 0.0368` (`4.60%`) for 3 consecutive days, or when input `PSI > 0.25` coincides with rising WAPE. **Never auto-promote:** a challenger promotes only if it beats the champion by `>= 3%` relative WAPE on the fixed rolling holdout and passes finite/non-negative/latency sanity checks.
- **Rollback:** Point `services/forecast/models/champion.txt` to `forecast-ridge-v1` (or move the MLflow `champion` alias), re-run `python -m scripts.run_batch_forecast`, and restart `forecast-api`.
