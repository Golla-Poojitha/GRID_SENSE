# Model Card — GridSense Meter Anomaly Detection

**Name and version:** `anomaly-rank-blend` (`champion.txt` pointer; current default blend `0.5 / 0.5 / 0.0`)  
**Squad:** Anomaly Intelligence (Member B)  
**Purpose and intended users:** Rank ~600 smart meters weekly for control-room operators and field inspection crews under a finite inspection capacity ($k = 40$/week). **A high score means statistically unusual consumption relative to category peers, not proven theft.**

## Data
- **Sources:** `meter_readings` (Jan–Sep 2024, 3,924,584 clean hourly rows across 600 meters on 12 feeders), `meters`, `feeders`, `clean_load` (181,806 feeder-hours), `weather` (60,087 zone-hours), `outage_events` (59 outages), and `inspection_labels` (84 outcomes: 10 `confirmed`, 14 `false_positive`, 60 `no_issue`, 0 industrial).
- **Cleaning & honesty:** Raw files are immutable. Bad rows (negatives, `kWh > 3 * sanctioned_kw`, unknown units, out-of-range weather) are routed to `quarantine_rows` with source file, line number, and reason code. Only 1–2 h gaps are interpolated (`is_estimated = true`); longer gaps remain `NULL` (never zero-filled). Outage hours and `is_estimated` hours are excluded before feature computation.
- **Synthetic-data limit (DATA_CARD.md):** Data is synthetic and simplified. Results measure performance on this synthetic dataset, not a real distribution network.

## Method
All models run **per consumer category** (`household`, `commercial`, `industrial`) over 9 explainable features (`load_factor`, `night_day_ratio`, `zero_streak_max`, `week_change`, `peer_z`, `feeder_corr`, `temp_sensitivity`, `coverage`, plus feeder-level `energy_balance_gap` shown for context but not used to score single meters):
1. **Reference rule (unsupervised baseline):** Max $|\text{robust } z|$ using median and $1.4826 \times \text{MAD}$ (std fallback when $\text{MAD} = 0$).
2. **Isolation Forest (unsupervised):** 300 trees per category, fixed `RANDOM_SEED`.
3. **Supervised classifier:** `StandardScaler + LogisticRegression(class_weight="balanced")` trained on `confirmed = 1` vs `false_positive / no_issue = 0` (`access_denied` excluded). Training features are computed strictly as of the first day of the inspection month to prevent leakage.
4. **Rank blend:** Weighted average of rank percentiles across models (`0.5` reference + `0.5` Isolation Forest + `0.0` supervised). Top $k = 40$ meters are flagged with up to 3 human-readable reason strings (`|robust z| >= 3` plus feeder energy-balance loss when $\ge 12\%$).

## Evaluation
- **Split design:** Strict **time + meter split** — train on Apr–Jul 2024 inspections (55 total, 4 confirmed), test on Aug–Sep 2024 inspections (29 total, 6 confirmed). No meter appears in both sets.
- **Headline metrics (never accuracy):** At $k = 40$ (where random ranking captures $40/600 \approx 7\%$ of confirmed anomalies):
  - **Reference + Isolation Forest (`0.5 / 0.5 / 0.0`, chosen):** `Recall@40 = 0.667`, `PR-AUC = 0.720`.
  - **Supervised alone:** `Recall@40 = 0.500`, and adding supervised weight lowered the blend on the holdout, so its blend weight is held at `0.0` until more field labels accumulate.
- **Error analysis & false positives:** Vacant properties, seasonal shutdowns, and newly installed meters with sparse history produce low `load_factor`, high `zero_streak_max`, or extreme `week_change` and can be flagged despite no tampering. Peer-group comparison, `coverage`, and operator feedback mitigate these false positives over time.

## Limits and failure modes
- **Label selection bias:** `inspection_labels` only exist for meters an earlier process chose to inspect; uninspected meters are unknown, not normal. Only 6 test positives exist, so metric differences have wide uncertainty.
- **Blind spots:** Gradual, low-magnitude tampering that mirrors normal diurnal shape can evade both robust-z and Isolation Forest. Industrial category has 0 historical inspection labels.
- **Prohibited use:** Never use anomaly scores for automatic disconnection, billing penalties, or accusation without human field inspection.

## Operation
- **Versioning & serving:** Trained artifacts live under `services/anomaly/models/<version>/` with `champion.txt` pointing to the active version; every score row records `model_version` and deterministic `run_id`. Model comparisons log to MLflow when `MLFLOW_TRACKING_URI` is set.
- **Monitoring:** Prometheus `/metrics` (`anomaly_http_requests_total`, `anomaly_active_model_info`) and Platform `/api/v1/platform/drift` (PSI on `anomaly_scores.score`).
- **Retraining & rollback:** Operator feedback writes idempotently to `feedback_labels` + `audit_log`. Retrain after new inspection batches or sustained drift, evaluate against the model gate (never auto-promote), and roll back by pointing `champion.txt` to the previous version and restarting `anomaly-api`.
