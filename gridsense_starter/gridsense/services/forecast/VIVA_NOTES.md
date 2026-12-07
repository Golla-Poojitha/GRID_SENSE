# Forecast Squad — Viva Quick-Reference (Brief §11.2, §11.6, §11.7)

Concise, evidence-backed talking points mapped directly to the Brief's viva probe lists.

## Deep Learning Probes (§11.2)
1. **Why must the scaler be fitted only on the training period?**
   - Fitting `mean`/`std` on validation or test leaks future load levels and variance into training; production only ever sees past history. In [windows.py](app/services/windows.py), `FeederScaler.fit()` runs strictly on `ts_start < val_start` inside every rolling fold, verified by `test_scaler_is_strictly_train_only` in [test_windows.py](tests/test_windows.py).
2. **Which weather do you feed at training time, and at inference time?**
   - `weather_raw.csv.gz` is observed-only (no forecast weather exists). We serve **Variant A (`weather_mode="none"`)**: historical weather `t-167..t` only, zero future weather. We ran a 6-fold **Variant B (`oracle`)** ablation on `gru`: Variant A achieved `WAPE 0.0405 ± 0.0007` vs. Variant B `0.0418 ± 0.0024` — proving Variant A avoids production leakage at zero accuracy cost on this dataset.
3. **Explain the forget gate of an LSTM (and GRU gates) in plain words.**
   - An LSTM keeps a cell state `c_t` updated additively rather than purely multiplicatively, which counters vanishing gradients over 168 steps. The **forget gate `f_t ∈ (0,1)`** decides how much old memory in `c_{t-1}` to keep; the **input gate `i_t`** decides how much new candidate `g_t` to write; the **output gate `o_t`** decides how much of `tanh(c_t)` to expose as `h_t`. Our winning **GRU** simplifies this into two gates (**reset** and **update**) with ~33% fewer parameters, reducing overfitting on ~180k rows, plus a **linear skip connection** (`Linear(168, 24)`) so the GRU only learns nonlinear residuals.
4. **Your DL model beats the linear model by 0.5%. Do you ship it?**
   - **No.** A 0.5% gain can vanish across rolling origins and doesn't justify PyTorch latency and maintenance risk. Our written gate requires `>= 3%` relative WAPE improvement plus consistent fold wins. Here, `residual_skip_gru` beat Ridge by **28.23%** (`0.0368 ± 0.0020` vs `0.0512 ± 0.0056`), won **6/6 folds**, cut holiday WAPE from `18.57%` to `8.16%`, and runs CPU batch inference in `< 10 ms` — so it genuinely earned promotion.
5. **Direct multi-output vs. recursive forecasting?**
   - Recursive predicts `t+1` and feeds predictions back 24 times, compounding errors across the day. Direct multi-output predicts all 24 hours in one pass using a **Future-Conditioned Horizon Decoder** (`[h_L, feeder_emb, static, X_future[:, h, :]]`), so hour `t+h` directly sees tomorrow's IST hour, weekend, holiday, and planned-outage flags.
6. **Why is MAPE risky for feeder load?**
   - All `159` zero-load hours in `clean_load` are real outages; `|y - ŷ| / |y|` explodes (`÷ 0`). **WAPE = `Σ|y - ŷ| / Σ|y|`** weights errors by total energy and stays bounded and interpretable.
7. **Where does your model fail and why?**
   - **Unplanned outages** (`outage_hour` WAPE `261.5%`, MAE `22.4 kW` vs. normal `3.60%`) — faults aren't predictable from past load.
   - **Holidays** (`8.16%` WAPE vs. `3.58%` weekday/weekend) — only ~19 holiday dates in 21 months.
   - **Spike-prone feeders** (`F06` `5.55%`, `F02` `5.50%`) — rare single-hour spikes just below `2 × rated_kw` (mitigated during training with Huber loss).
8. **How do you know when to retrain?**
   - Monitor covariate drift (`PSI > 0.25` / KS on load & weather, no labels needed) and concept drift (rolling 7-day WAPE `> 1.25 × 0.0368` for 3 consecutive days in `forecast_errors`). Retrain a challenger, run the fixed-holdout gate, and never auto-promote.

## FastAPI & React Quick Checks (§11.6, §11.7)
- **Lifespan & sync `def`:** Champion bundle & forecasts load once in `lifespan` (`app/main.py`); routes use plain `def` so synchronous pandas/CPU work runs in FastAPI's threadpool without blocking the event loop.
- **Security & errors:** HS256 JWT `require_role("operator", "planner")`, fail-closed `503` if `JWT_SECRET` empty, uniform `{code, message, request_id}` envelope with `X-Request-ID`.
- **UI state & honesty:** Server state in TanStack Query (`staleTime = 5m`), UI filters (`feeder`, `horizon`, `window`) in URL params; `Asia/Kolkata` formatter, explicit `kW`/`kWh` units, solid actual vs. dashed forecast, gaps not zero-filled, `model_version` + `as_of` + stale chip visible, and all 4 states (`loading`, `error`, `empty`, `degraded`).
