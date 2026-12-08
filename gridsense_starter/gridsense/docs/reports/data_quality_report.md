# Data Quality Report — GridSense Raw Ingestion (Jan–Sep 2024)

> **Data honesty note (`data/DATA_CARD.md`):** All supplied datasets are synthetic, created for training with deliberate utility-export faults. Quality metrics below describe the supplied Jan–Sep 2024 files and do not represent a real distribution network.

| File | Rows loaded (clean) | Rows quarantined | Repairs / notes |
|---|---:|---:|---|
| `feeders.csv` | 12 | 0 | IDs normalized (`F01`..`F12`); `zone` links to `weather`. |
| `meters.csv` | 600 | 0 | IDs normalized (`M000001`..`M000600`); `sanctioned_kw` drives meter range rule. |
| `meter_readings_raw_*.csv.gz` | 3,924,584 | 2,483 | 1,718 above `3 * sanctioned_kw`, 765 negative; 19,436 off-hour (`:15/:30/:45` IST) aligned to IST hour start; 11,613 duplicates deduplicated (last-in-file-order); 53,351 short (1–2 h) gaps interpolated (`is_estimated = true`); 198 long gaps left `NULL`. |
| `feeder_load_raw.csv.gz` | 181,806 | 267 | 177 above `2 * rated_kw`, 90 negative; zero-load hours preserved (real outages); MW→kW converted. |
| `weather_raw.csv.gz` | 60,087 | 30 | 30 out-of-range temperature/humidity rows quarantined (Fahrenheit mislabelled as °C); weather gaps left `NULL`. |
| `inspections.csv` | 84 | 0 | 10 `confirmed`, 14 `false_positive`, 60 `no_issue` (0 industrial); IST dates normalized. |
| `outage_events.csv` | 59 | 0 | IST timestamps converted to UTC `TIMESTAMPTZ`. |

## Issues Found & Rules Applied
1. **Mixed timestamp formats and missing timezones:** Explicit `+05:30` and `Z` parsed as written; zoneless `dd/mm/yyyy HH:MM` (day-first verified up to 31) and `yyyy-mm-dd HH:MM` parsed as `Asia/Kolkata` (confirmed by diurnal load peaks and 14:00 IST weather peaks) and converted to UTC hour starts (`:30` UTC).
2. **Off-hour readings (19,436 rows):** Readings at `:15/:30/:45` IST each fill an otherwise empty hour and are shifted to the start of their IST hour.
3. **Impossible values:** Meter `kWh < 0` or `kWh > 3 * sanctioned_kw`, feeder `load_kw < 0` or `load_kw > 2 * rated_kw`, and weather outside `-10..50 °C` or `0..100%` humidity are routed to `quarantine_rows` with `source_file`, `row_number`, `reason`, and `raw_row`.
4. **Duplicates (11,613 extra copies, 3,423 disagreements):** Because no update timestamp exists, a deterministic last-occurrence-in-file-order tie-break is applied and counts are logged.
5. **Gaps:** Only 1–2 h meter/feeder gaps are linearly interpolated (`is_estimated = true`); longer gaps remain `NULL` (never zero-filled).

## Issues Not Resolved (Downstream Caveats)
- **No update timestamp on duplicate readings:** Last-in-file-order is deterministic but cannot prove which copy was corrected upstream.
- **Partial, biased inspection labels:** Only 84 meters have outcomes (none industrial); uninspected meters are unknown, not normal.
- **Observed weather only:** No historical weather forecast exists; Forecasting documents weather-leakage handling explicitly.
- **Illustrative holidays:** `holidays.csv` is illustrative only.

## Checks That Run on Every Load
- Schema & ID normalization (`F\d{2}`, `M\d{6}`) with quarantine on ambiguous/unknown IDs.
- Unit conversion (`Wh→kWh`, `MW→kW`, `°F→°C`) and range validation into `quarantine_rows`.
- Idempotent upserts on natural keys (`meter_id + ts_start`, `feeder_id + ts_start`, `zone + ts_start`) verified by two-pass CI idempotency checks.
- Staleness checked against the configured `as_of` demo clock (last loaded hour) rather than wall-clock time.
- Glob discovery (`meter_readings_raw_*.csv.gz`) so held-back Oct–Dec 2024 files run without code changes.
