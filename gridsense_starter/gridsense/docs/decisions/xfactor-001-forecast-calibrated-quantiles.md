# X-factor proposal: Calibrated Probabilistic Demand Forecasting (Quantile Loss + Split Conformal Intervals)

**Squad:** Forecast DL (Member C)
**Title:** Calibrated P10–P90 Prediction Intervals via Pinball Quantile Loss & Split Conformal Calibration

## Problem
Distribution planners purchase power and schedule feeder reserves under asymmetric risk: under-predicting a hot-afternoon peak risks transformer overload, while over-predicting wastes purchased power. A point forecast (`predicted_kw`) alone cannot quantify uncertainty on volatile hours (holidays, heatwaves, post-outage recovery).

## Hypothesis
Training the Global Residual-Skip-GRU with a 3-head quantile output (`p10`, `p50`, `p90`) using masked Pinball Loss and calibrating interval half-widths via split conformal prediction on the validation fold will achieve empirical 80% coverage (PICP ∈ [0.78, 0.82]) across rolling origins without degrading point WAPE by more than 0.3 percentage points.

## Method
1. Enable `num_outputs=3` in `GlobalRNNForecaster` (`services/forecast/app/services/models_dl.py`, plumbing already present) trained with masked Pinball Loss ($\tau \in \{0.1, 0.5, 0.9\}$).
2. Compute non-conformity scores $s_i = \max(\hat{q}_{0.1}(x_i) - y_i,\; y_i - \hat{q}_{0.9}(x_i))$ on the chronological validation slice (never test) and add the $(1-\alpha)(1+1/n_{\text{val}})$ conformal quantile $q_{\text{cal}}$ to widen/tighten raw intervals.
3. Surface calibrated `p10_kw`/`p90_kw` through the existing additive `HourPoint` schema and render them in `ForecastChart.tsx`.

## How success will be measured
- **Metrics:** Empirical coverage (PICP vs 80% target), Winkler/Pinball score, mean interval width (kW), and point WAPE/MAE across all 6 rolling-origin folds plus high-temperature and holiday slices.
- **Baseline:** Uncalibrated quantile head (before conformal step) and Gaussian residual intervals around the Ridge baseline.
- **Anti-leakage control:** Conformal calibration uses strictly the chronological validation fold before each test origin.

## Risks and integration
- **Additive only:** `p10_kw` and `p90_kw` are already optional fields on `HourPoint` in `services/forecast/app/schemas/forecast.py` and rendered in `ForecastChart.tsx`; zero breaking contract changes.
- **Limitation:** Exchangeability assumption of split conformal prediction weakens under severe covariate/concept drift (e.g., held-back Q4 winter regime), which is why ongoing PSI/WAPE drift monitoring remains mandatory.
