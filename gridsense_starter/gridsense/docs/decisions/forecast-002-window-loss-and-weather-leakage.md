# Decision record

**Title:** Window Design (`L = 168`, `H = 24`), Causal Gaps, Huber Loss, and Weather Leakage Handling  
**Squad / author:** Forecasting Squad (Member C)  
**Status:** accepted

## Context
Time-series deep learning models fail silently when windowing, scaling, missing values, outlier spikes, or exogenous weather features introduce leakage or gradient instability. Profiling `data/raw/` revealed:
- Feeder load gaps: `{1h: 2,052, 2h: 27, 120h: 1}` (one 5-day gap on `F10`, Nov 2023). Weather gaps: `{1h: 1,199, 2h: 29}`.
- All `159` zero-load hours match `outage_events.csv` (49 unplanned, 10 planned).
- Unquarantined single-hour spikes sit just below `2 × rated_kw` on `F06` (`140.67 kW` vs. median `25.90 kW`) and `F09` (`267.81 kW` vs. median `62.22 kW`).
- `weather_raw.csv.gz` contains **observed weather only** — no historical weather forecast (NWP) exists.

## Options considered
1. **Window length & decoding:**
   - `L = 24h` or `L = 72h` vs. `L = 168h` (7 days) vs. `L = 336h` (14 days).
   - Recursive 1-step-ahead forecasting vs. **Direct 24-hour multi-output** with a Future-Conditioned Horizon Decoder.
2. **Loss function:** MSE (`L2`) vs. MAE (`L1`) vs. **Masked Huber Loss (`SmoothL1Loss`, `delta = 1.0`)**.
3. **Weather handling:**
   - **Variant A (`weather_mode = "none"`, served):** Historical weather `t-167..t` only + known future calendar (`Asia/Kolkata`) & planned outages for `t+1..t+24`.
   - **Variant B (`weather_mode = "oracle"`, ablation only):** Observed actual weather at `t+1..t+24`.

## Decision
1. **`L = 168h -> H = 24h` Direct Multi-Horizon:** 168 hours captures full diurnal and weekly cycles (weekends drop ~18%) without excessive BPTT length. Direct 24-hour decoding avoids recursive error accumulation across `h = 1..24`.
2. **Strictly Train-Only Per-Feeder Scaling & Causal Gap Handling:**
   - `FeederScaler` fits per-feeder `mean`/`std` (excluding `0 kW` outage hours) and weather stats strictly on `ts_start < val_start` per fold (verified by unit test `test_scaler_is_strictly_train_only`).
   - Short 1–2h input gaps use **causal forward-fill** (`ffill(limit=2)` with `is_estimated = 1.0`) so zero future values leak into context. Targets (`load_kw`) are never interpolated; windows touching `F10`'s 120h gap are excluded.
   - Calendar features (`hour_ist`, `dow_ist`, `month_ist`, `is_holiday`) are extracted strictly in `Asia/Kolkata`.
3. **Masked Huber Loss (`delta = 1.0`) in Normalized Feeder Space:** Bounds gradients on the `F06`/`F09` single-hour spikes while staying smooth near zero, and weights all 12 feeders equally despite the 5.4× kW scale range.
4. **Serve Variant A (`weather_mode = "none"`) and Document Variant B Ablation:**
   - On 6-fold rolling-origin evaluation of `gru`:
     - **Variant A (`none`, no future weather):** `WAPE = 0.0405 ± 0.0007`, `MAE = 2.72 kW`, `RMSE = 4.56 kW`
     - **Variant B (`oracle`, observed future weather):** `WAPE = 0.0418 ± 0.0024`, `MAE = 2.81 kW`, `RMSE = 4.71 kW`
   - Because 24h weather is strongly autocorrelated in this synthetic dataset, the 168h encoder already extracts the weather regime from past observations, and adding 3 extra future weather inputs slightly increased variance. Serving Variant A therefore has **zero accuracy penalty** and **zero production leakage**.

## Consequences
- **What gets easier:** Zero train–serve skew (no NWP dependency required at inference time), stable training across outlier spikes, and clean handling of outages and 1–2h telemetry drops.
- **What gets harder / limits:** Sudden unexpected weather fronts (e.g., an unpredicted heatwave or storm in real utility operations) cannot be anticipated without an NWP feed; unplanned outages cannot be predicted from telemetry alone.
- **When to revisit:** If real utility NWP forecast archives become available, re-run Variant B with realistic forecast-error noise ($\sigma_h$ growing with lead time $h$) before enabling future weather inputs.
