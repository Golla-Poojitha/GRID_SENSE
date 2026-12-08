# ADR anomaly-001: Evidence-Based Data Cleaning and Quarantine Rules

- **Status:** Accepted
- **Owner:** Member B (Data Pipeline & Anomaly ML)

## Context
Raw utility exports in `data/raw/` contain mixed timestamp zones/formats, unit mismatches (`Wh` vs `kWh`, `MW` vs `kW`, `°F` vs `°C`), duplicate keys with conflicting values, impossible spikes/negatives, and gaps. Silently dropping or zero-filling corrupts both forecasting and anomaly features.

## Options Considered
1. Drop malformed rows silently or clip outliers to bounds.
2. Quarantine every invalid row with full provenance (`source_file`, `row_number`, `reason`, `raw_row`) and apply deterministic, documented rules for timestamps, duplicates, and short gaps.

## Decision
Adopt Option 2:
- **Timestamps:** Parse explicit `+05:30`/`Z` as written; parse zoneless timestamps as `Asia/Kolkata` (verified by diurnal load peak and 14:00 IST temperature peak) and store UTC hour starts (`ts_start` at `:30` UTC). Align 19,436 off-hour readings (`:15/:30/:45` IST) to their IST hour start because each fills an otherwise empty hour.
- **Range checks:** Quarantine negative meter `kWh` (765 rows) and `kWh > 3 * sanctioned_kw` (1,718 rows); quarantine negative feeder load (90 rows) and `load > 2 * rated_kw` (177 rows) while **keeping zero feeder load** (real outages); quarantine weather outside `-10..50 °C` or `0..100%` humidity (30 rows).
- **Duplicates:** Keep the last row in file order (deterministic tie-break; no update timestamp exists) and log counts (11,613 extra copies, 3,423 value disagreements).
- **Gaps:** Linearly interpolate only 1–2 h gaps with `is_estimated = true` (53,351 h); leave longer gaps as `NULL` (198 long gaps). Never zero-fill.

## Consequences
- Every downstream service gets reproducible, auditable clean tables and a complete quarantine trail.
- New monthly files (`meter_readings_raw_*.csv.gz`) run unchanged through the same validation rules.
