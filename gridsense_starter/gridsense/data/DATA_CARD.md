# Data card

| Item | Statement |
|---|---|
| Origin | Synthetic data produced by the programme for training. Not real customers, not a real utility. |
| Period | Feeder load and weather: 2023-01-01 to 2024-09-30. Meter readings: 2024-01-01 to 2024-09-30. |
| Resolution | Hourly. Meter values are energy in the hour (kWh). Feeder values are average power in the hour (kW). |
| Time | Source systems use different time formats and zones. The contract (`contracts/conventions.md`) says UTC storage. |
| Quality | Raw and imperfect, as in production. Cleaning rules are decided and documented by the Platform squad. |
| Labels | `inspections.csv` holds partial, non-random inspection outcomes. There is no complete ground truth available to trainees. |
| Held back | October to December 2024 for review. |

## Known limits (state these in your own reports)
- Relationships between weather, calendar and demand are simplified compared with the real world.
- Complaint texts are written in a limited number of styles; real text is messier. Mixed-language phrases are illustrative.
- Documents are fictional. Numbers in them are not real standards.
- The holiday list is illustrative.
- Results measured on this data show how well a method works on this data. They do not prove it will work on a real network.

## Platform squad — Pipeline Findings (Jan–Sep 2024)

Full details and per-rule checks live in [data_quality_report.md](../docs/reports/data_quality_report.md).

| Source file | Clean rows | Quarantined | Key repairs & downstream notes |
|---|---:|---:|---|
| `feeders.csv` | 12 | 0 | IDs normalized (`F01`..`F12`); `zone` joins to `weather`; `n_meters` dropped from contract table (reconciled from `meters`). |
| `meters.csv` | 600 | 0 | IDs normalized (`M000001`..`M000600`); `sanctioned_kw` sets meter upper bound (`3 × sanctioned_kw`). |
| `meter_readings_raw_*.csv.gz` | 3,924,584 | 2,483 | 1,718 above `3 × sanctioned_kw`, 765 negative; 19,436 off-hour (`:15/:30/:45` IST) snapped to IST hour start; 11,613 duplicates removed (3,423 disagreeing, last-in-file-order tie-break); 53,351 short 1–2 h gaps interpolated (`is_estimated = true`); 198 long gaps left `NULL`. |
| `feeder_load_raw.csv.gz` | 181,806 | 267 | 177 above `2 × rated_kw`, 90 negative; `0 kW` hours preserved (real outages); `MW → kW` converted; 1–2 h gaps interpolated (`is_estimated = true`). |
| `weather_raw.csv.gz` | 60,087 | 30 | 30 out-of-range rows quarantined (°F mislabelled as °C); `°F → °C` converted; observed weather only (no forecast weather). |
| `inspections.csv` | 84 | 0 | 10 `confirmed`, 14 `false_positive`, 60 `no_issue` (0 industrial). Invalid outcomes/meters quarantine in `load_inspections_with_quarantine()`. |
| `outage_events.csv` | 59 | 0 | IST timestamps converted to UTC `TIMESTAMPTZ`. |
| `holidays.csv`, `complaints.csv`, `crews.csv` | Loaded | 0 | Illustrative holidays; complaints have no `feeder_id` (resolved by Operations Agent from `area_text`/`consumer_ref`); crews is a static roster snapshot. |

### Downstream Squad Caveats
- **Demo clock (`as_of`):** Data ends 30 Sep 2024 (`as_of = last loaded hour + 1 h`); all staleness checks and "next 24 h" forecasts anchor to `as_of`, never wall-clock time.
- **Re-runnability:** Monthly meter files are discovered by glob (`meter_readings_raw_*.csv.gz`), so held-back Oct–Dec 2024 files ingest without code changes.
- **Label bias:** `inspections.csv` is a non-random sample of 84 meters (none industrial). Uninspected meters are **unknown**, not normal.
- **No zero-filling:** Long missing gaps stay `NULL`/absent in storage and render as gaps in UI charts.
