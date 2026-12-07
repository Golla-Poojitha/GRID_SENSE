# Decision record

**Title:** Forecasting Model Architecture and Promotion of `residual_skip_gru` (`forecast-dl-v1`)  
**Squad / author:** Forecasting Squad (Member C)  
**Status:** accepted

## Context
The Forecasting service must predict hourly demand (`load_kw`) for all 12 feeders over the next 24 hours (`H = 24`) and justify honestly whether a deep learning model earns its complexity over simpler baselines on identical expanding-window rolling-origin folds.

Two empirical properties of `clean_load` shaped the architecture space:
1. **5.4× scale spread across feeders** (`F06` mean `25.53 kW` vs. `F12` mean `145.76 kW`), requiring per-feeder train-only normalization so large feeders do not dominate gradients in a global model.
2. **Strong linear autocorrelation + nonlinear calendar/weather shifts**: hourly load repeats strongly at 24h and 168h lags, while holidays drop mean load by ~45% (`39.61 kW` vs. `72.11 kW` weekday) and temperature correlates `+0.49` to `+0.72` with load.

## Options considered
1. **Naive baselines (`SameHourYesterday`, `SameHourLastWeek`)** — zero-parameter operational floors.
2. **Regularized Ridge Regression (`RidgeForecaster`, `alpha=50`)** — fast, convex multi-output linear baseline over lag profiles (`t-24`, `t-48`, `t-168`), rolling stats, feeder one-hot, and future calendar/planned-outage flags.
3. **Global Encoder–Decoder GRU (`gru`) & LSTM (`lstm`)** — learned `FeederEmbedding(12, 8)` + 2-layer recurrent encoder (`hidden_size=64`, `dropout=0.2`) + Future-Conditioned Horizon Decoder MLP predicting all 24 hours directly.
4. **Dilated Causal TCN (`tcn`)** — 4 residual causal 1D conv blocks (`dilations=[1, 2, 4, 8]`) + Future-Conditioned Horizon Decoder.
5. **Residual Linear-Skip + GRU (`residual_skip_gru`)** — combines a direct linear highway (`Linear(168, 24)`) from normalized past load with the Future-Conditioned GRU residual decoder.

## Decision
We selected **`residual_skip_gru`** (`forecast-dl-v1`) and promoted it over `ridge` (`forecast-ridge-v1`), because it passed our explicit promotion gate (`>= 3%` relative WAPE improvement, finite non-negative outputs, `< 1s` inference budget) by **28.23% relative WAPE reduction** and beat `ridge` on **6 out of 6 rolling-origin folds** (including Q4 2023):

| Model | Rolling WAPE (mean ± std) | MAE (kW) | RMSE (kW) | Skill vs. Last Week |
|---|---:|---:|---:|---:|
| **`residual_skip_gru`** | **`0.0368 ± 0.0020`** | **`2.47`** | **`4.21`** | **`+0.486`** |
| `lstm` | `0.0398 ± 0.0014` | `2.68` | `4.47` | `+0.443` |
| `gru` | `0.0405 ± 0.0007` | `2.72` | `4.56` | `+0.434` |
| `tcn` | `0.0436 ± 0.0013` | `2.93` | `4.87` | `+0.390` |
| `ridge` | `0.0512 ± 0.0056` | `3.44` | `5.52` | `+0.285` |
| `naive_last_week` | `0.0718 ± 0.0171` | `4.81` | `10.01` | `0.000` |
| `naive_yesterday` | `0.1156 ± 0.0167` | `7.76` | `14.52` | `-0.613` |

**Why `residual_skip_gru` outperformed plain `gru`/`lstm`:** Vanilla RNNs force strong linear periodicities (`t-24`, `t-168`) through nonlinear `tanh`/sigmoid bottlenecks. The linear skip highway captures the dominant linear autocorrelation directly, freeing the GRU + future-conditioned decoder to model nonlinear weather dynamics, holiday drops (cutting holiday WAPE from `18.57%` on Ridge to `8.16%`), and ramp transitions.

## Consequences
- **What gets easier:** One compact global model (`weights.pt` = 227 KB, CPU inference `< 10 ms` for a 12-feeder daily batch) serves all 12 feeders with significantly lower error and tighter cross-fold variance (`±0.0020` vs. Ridge `±0.0056`).
- **What gets harder:** Requires CPU PyTorch (`torch==2.5.1+cpu`) in the serving container and takes ~15–30 seconds per fold on GPU (or ~2–3 minutes on CPU) to retrain vs. `< 1 second` for Ridge.
- **Rollback safety:** `forecast-ridge-v1` remains stored in `services/forecast/models/forecast-ridge-v1/` so rollback is a single-line change in `champion.txt` + service reload.
- **When to revisit:** If held-back Q4 2024 data shows error drift (`WAPE > 1.25 × 0.0368` for 3 consecutive days) or if an operational NWP weather forecast feed becomes available.
