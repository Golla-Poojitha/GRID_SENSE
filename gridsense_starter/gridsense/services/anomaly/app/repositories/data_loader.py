"""Read the raw data files and return clean tables for the anomaly model.

Raw files in data/raw are only read, never changed.
"""
import pandas as pd

from app.core import config


def normalise_id(ids: pd.Series) -> pd.Series:
    """Fix ID text: ' m000123 ' -> 'M000123'. Only spaces and letter case change."""
    return ids.astype("string").str.strip().str.upper()
def parse_timestamps(raw: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Turn mixed timestamp text into the UTC instant when the Indian (IST) hour begins.

    Returns two columns:
      ts      - the cleaned time in UTC (empty if the text could not be read)
      snapped - True where the minutes were not :00 and we moved it to the hour start
    """
    text = raw.astype("string").str.strip()
    ts = pd.Series(pd.NaT, index=text.index, dtype="datetime64[ns, UTC]")

    # 1) Text that already says its zone: ends with Z or +05:30
    has_zone = text.str.contains(r"(?:Z|[+-]\d\d:\d\d)$", regex=True, na=False)
    ts[has_zone] = pd.to_datetime(text[has_zone], utc=True, format="ISO8601", errors="coerce")

    # 2) Day/month/year with no zone, e.g. 01/01/2024 00:00 -> Indian time
    day_first = ~has_zone & text.str.match(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$", na=False)
    local = pd.to_datetime(text[day_first], format="%d/%m/%Y %H:%M", errors="coerce")
    ts[day_first] = local.dt.tz_localize(config.LOCAL_TZ).dt.tz_convert("UTC")

    # 3) Year-month-day with no zone, e.g. 2024-01-01 00:00 -> Indian time
    plain = ~has_zone & ~day_first & text.str.match(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", na=False)
    local = pd.to_datetime(text[plain], format="ISO8601", errors="coerce")
    ts[plain] = local.dt.tz_localize(config.LOCAL_TZ).dt.tz_convert("UTC")

    # 4) Move odd minutes (05:45 IST) back to the start of the Indian hour (05:00 IST)
    in_india = ts.dt.tz_convert(config.LOCAL_TZ)
    hour_start = in_india.dt.floor("h")
    snapped = ts.notna() & (in_india != hour_start)

    return hour_start.dt.tz_convert("UTC"), snapped

def load_meters() -> pd.DataFrame:
    """600 meters: which feeder, which category, allowed load, install date."""
    df = pd.read_csv(config.DATA_RAW / "meters.csv", dtype=str)
    df["meter_id"] = normalise_id(df["meter_id"])
    df["feeder_id"] = normalise_id(df["feeder_id"])
    df["category"] = df["category"].str.strip().str.lower()
    df["sanctioned_kw"] = pd.to_numeric(df["sanctioned_kw"], errors="coerce")
    df["install_date"] = pd.to_datetime(df["install_date"], errors="coerce")
    return df


def load_feeders() -> pd.DataFrame:
    """12 feeders: zone (to join weather), rated load, area type."""
    df = pd.read_csv(config.DATA_RAW / "feeders.csv", dtype=str)
    df["feeder_id"] = normalise_id(df["feeder_id"])
    df["rated_kw"] = pd.to_numeric(df["rated_kw"], errors="coerce")
    return df[["feeder_id", "zone", "rated_kw", "area_type", "areas"]]


def load_inspections_with_quarantine(meters: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Inspection outcomes (our labels). Invalid rows are quarantined with a reason code."""
    raw = pd.read_csv(config.DATA_RAW / "inspections.csv", dtype=str)
    raw["source_file"] = "inspections.csv"
    raw["row_number"] = range(2, len(raw) + 2)

    meter_id = normalise_id(raw["meter_id"])
    outcome = raw["outcome"].str.strip().str.lower()
    inspected_on = pd.to_datetime(raw["inspected_on"], errors="coerce")

    reason = _first_reason([
        (~meter_id.isin(meters["meter_id"]), "UNKNOWN_METER"),
        (~outcome.isin(config.INSPECTION_OUTCOMES), "UNKNOWN_OUTCOME"),
        (inspected_on.isna(), "BAD_DATE"),
    ], raw.index)

    bad = reason.notna()
    quarantine = raw[bad].assign(reason=reason[bad]).reset_index(drop=True)
    clean = raw[~bad].drop(columns=["source_file", "row_number"]).copy()
    clean["meter_id"] = meter_id[~bad]
    clean["outcome"] = outcome[~bad]
    clean["inspected_on"] = inspected_on[~bad]
    return clean.reset_index(drop=True), quarantine


def load_inspections(meters: pd.DataFrame) -> pd.DataFrame:
    """Inspection outcomes (our labels). Convenience wrapper returning only valid rows."""
    clean, _ = load_inspections_with_quarantine(meters)
    return clean


def load_outages() -> pd.DataFrame:
    """Feeder outages. Times in the file are Indian time; we store them in UTC."""
    df = pd.read_csv(config.DATA_RAW / "outage_events.csv", dtype=str)
    df["feeder_id"] = normalise_id(df["feeder_id"])
    for col in ["start_ts", "end_ts"]:
        local = pd.to_datetime(df[col], errors="coerce")
        df[col] = local.dt.tz_localize(config.LOCAL_TZ).dt.tz_convert("UTC")
    df["planned"] = df["planned"].str.strip() == "1"
    return df
def read_raw_readings(files=None) -> pd.DataFrame:
    """Read the monthly reading files (.csv.gz) into one table, exactly as written."""
    if files is None:
        files = sorted(config.READINGS_DIR.glob("meter_readings_raw_*.csv.gz"))
    parts = []
    for f in files:
        df = pd.read_csv(f, dtype=str)
        df["source_file"] = f.name
        df["row_number"] = range(2, len(df) + 2)  # line 1 of the file is the header
        parts.append(df)
    return pd.concat(parts, ignore_index=True)


def validate_readings(raw: pd.DataFrame, meters: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply the cleaning rules. Returns (good rows, quarantined rows with a reason)."""
    meter_id = normalise_id(raw["meter_id"])
    ts, snapped = parse_timestamps(raw["reading_ts"])
    value = pd.to_numeric(raw["value"], errors="coerce")
    factor = raw["unit"].map(config.ENERGY_TO_KWH)
    kwh = value * factor

    info = meters.set_index("meter_id")
    limit = meter_id.map(info["sanctioned_kw"]) * config.METER_LIMIT_X_SANCTIONED
    installed = meter_id.map(info["install_date"]).dt.tz_localize(config.LOCAL_TZ).dt.tz_convert("UTC")

    rules = [
        (~meter_id.isin(info.index), "UNKNOWN_METER"),
        (ts.isna(), "BAD_TIMESTAMP"),
        (value.isna(), "MISSING_VALUE"),
        (factor.isna(), "UNKNOWN_UNIT"),
        (kwh < 0, "NEGATIVE"),
        (kwh > limit, "ABOVE_LIMIT"),
        (ts < installed, "BEFORE_INSTALL"),
    ]
    reason = pd.Series(pd.NA, index=raw.index, dtype="string")
    for broken, code in rules:
        reason = reason.mask(reason.isna() & broken.fillna(False), code)

    bad = reason.notna()
    quarantine = raw[bad].assign(reason=reason[bad])
    good = pd.DataFrame({
        "meter_id": meter_id,
        "ts_start": ts,
        "kwh": kwh,
        "is_estimated": raw["quality"].fillna("").str.strip().str.upper().eq("E"),
        "snapped": snapped,
    })[~bad]
    return good.reset_index(drop=True), quarantine.reset_index(drop=True)
def remove_duplicates(good: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Keep one row per meter per hour: the last one in file order."""
    key = ["meter_id", "ts_start"]
    copies = good[good.duplicated(key, keep=False)]
    disagree = int((copies.groupby(key)["kwh"].nunique() > 1).sum())
    removed = int(good.duplicated(key, keep="last").sum())
    deduped = good.drop_duplicates(key, keep="last").reset_index(drop=True)
    return deduped, {"duplicates_removed": removed, "duplicates_disagreeing": disagree}


def fill_short_gaps(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Fill gaps of 1-2 missing hours with a straight line and mark them is_estimated.

    Longer gaps stay missing. A missing hour is never written as zero.
    """
    filled_parts = []
    filled_hours, long_gaps, long_gap_hours = 0, 0, 0

    for meter, g in df.sort_values(["meter_id", "ts_start"]).groupby("meter_id"):
        g = g.set_index("ts_start")
        every_hour = pd.date_range(g.index.min(), g.index.max(), freq="h")
        g = g.reindex(every_hour)

        missing = g["kwh"].isna()
        gap_id = (missing != missing.shift()).cumsum()
        gap_len = missing.groupby(gap_id).transform("size")
        short = missing & (gap_len <= config.MAX_FILL_HOURS)
        long = missing & (gap_len > config.MAX_FILL_HOURS)

        g["kwh"] = g["kwh"].where(~short, g["kwh"].interpolate(method="time"))
        g.loc[short, "is_estimated"] = True
        g = g[~long]

        g["meter_id"] = meter
        g["is_estimated"] = g["is_estimated"].fillna(False).astype(bool)
        g["snapped"] = g["snapped"].fillna(False).astype(bool)
        filled_parts.append(g.rename_axis("ts_start").reset_index())

        filled_hours += int(short.sum())
        long_gaps += int(gap_id[long].nunique())
        long_gap_hours += int(long.sum())

    out = pd.concat(filled_parts, ignore_index=True)
    return out, {"hours_filled": filled_hours, "long_gaps": long_gaps, "long_gap_hours": long_gap_hours}
def _first_reason(rules: list, index) -> pd.Series:
    """Give each row the code of the first rule it breaks (empty if it breaks none)."""
    reason = pd.Series(pd.NA, index=index, dtype="string")
    for broken, code in rules:
        reason = reason.mask(reason.isna() & broken.fillna(False), code)
    return reason


def load_feeder_load(feeders: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Hourly load per feeder in kW. Returns (clean rows, quarantined rows)."""
    raw = pd.read_csv(config.DATA_RAW / "feeder_load_raw.csv.gz", dtype=str)
    raw["source_file"] = "feeder_load_raw.csv.gz"
    raw["row_number"] = range(2, len(raw) + 2)

    feeder_id = normalise_id(raw["feeder_id"])
    ts, _ = parse_timestamps(raw["timestamp"])
    value = pd.to_numeric(raw["load_kw"], errors="coerce")
    factor = raw["unit"].map(config.POWER_TO_KW)
    load_kw = value * factor
    limit = feeder_id.map(feeders.set_index("feeder_id")["rated_kw"]) * config.FEEDER_LIMIT_X_RATED

    reason = _first_reason([
        (~feeder_id.isin(feeders["feeder_id"]), "UNKNOWN_FEEDER"),
        (ts.isna(), "BAD_TIMESTAMP"),
        (value.isna(), "MISSING_VALUE"),
        (factor.isna(), "UNKNOWN_UNIT"),
        (load_kw < 0, "NEGATIVE"),
        (load_kw > limit, "ABOVE_LIMIT"),
    ], raw.index)

    bad = reason.notna()
    quarantine = raw[bad].assign(reason=reason[bad])
    clean = pd.DataFrame({
        "feeder_id": feeder_id,
        "ts_start": ts,
        "load_kw": load_kw,
        "is_estimated": False,
    })[~bad]
    clean = clean.drop_duplicates(["feeder_id", "ts_start"], keep="last")
    clean = _fill_short_feeder_gaps(clean)
    return clean.reset_index(drop=True), quarantine.reset_index(drop=True)


def _fill_short_feeder_gaps(df: pd.DataFrame) -> pd.DataFrame:
    """Interpolate 1-2h feeder load gaps with is_estimated=True; leave longer gaps missing."""
    if df.empty:
        return df
    parts = []
    for feeder, g in df.sort_values(["feeder_id", "ts_start"]).groupby("feeder_id"):
        g = g.set_index("ts_start")
        every_hour = pd.date_range(g.index.min(), g.index.max(), freq="h")
        g = g.reindex(every_hour)
        missing = g["load_kw"].isna()
        gap_id = (missing != missing.shift()).cumsum()
        gap_len = missing.groupby(gap_id).transform("size")
        short = missing & (gap_len <= config.MAX_FILL_HOURS)
        long = missing & (gap_len > config.MAX_FILL_HOURS)
        g["load_kw"] = g["load_kw"].where(~short, g["load_kw"].interpolate(method="time"))
        g.loc[short, "is_estimated"] = True
        g = g[~long]
        g["feeder_id"] = feeder
        g["is_estimated"] = g["is_estimated"].fillna(False).infer_objects(copy=False).astype(bool)
        parts.append(g.rename_axis("ts_start").reset_index())
    return pd.concat(parts, ignore_index=True)


def load_holidays() -> pd.DataFrame:
    """Illustrative holiday calendar: day, name, note."""
    path = config.DATA_RAW / "holidays.csv"
    if not path.exists():
        return pd.DataFrame(columns=["day", "name", "note"])
    df = pd.read_csv(path, dtype=str)
    day_col = "date" if "date" in df.columns else "day"
    out = pd.DataFrame({
        "day": pd.to_datetime(df[day_col], errors="coerce").dt.date,
        "name": df["name"].astype("string").str.strip(),
        "note": df["note"].astype("string").str.strip() if "note" in df.columns else pd.Series(pd.NA, index=df.index),
    })
    return out.dropna(subset=["day", "name"]).drop_duplicates(["day"], keep="last").reset_index(drop=True)


def load_complaints() -> pd.DataFrame:
    """Customer complaints (received_ts converted from IST to UTC; no feeder_id column)."""
    path = config.DATA_RAW / "complaints.csv"
    if not path.exists():
        return pd.DataFrame(columns=["complaint_id", "received_ts", "channel", "consumer_ref", "area_text", "text"])
    df = pd.read_csv(path, dtype=str)
    local = pd.to_datetime(df["received_ts"], errors="coerce")
    received_ts = local.dt.tz_localize(config.LOCAL_TZ, ambiguous="NaT", nonexistent="shift_forward").dt.tz_convert("UTC")
    out = pd.DataFrame({
        "complaint_id": df["complaint_id"].astype("string").str.strip(),
        "received_ts": received_ts,
        "channel": df.get("channel", pd.Series(pd.NA, index=df.index)),
        "consumer_ref": df.get("consumer_ref", pd.Series(pd.NA, index=df.index)),
        "area_text": df.get("area_text", pd.Series(pd.NA, index=df.index)),
        "text": df["text"].astype("string").str.strip(),
    })
    return out.dropna(subset=["complaint_id", "received_ts", "text"]).drop_duplicates(["complaint_id"], keep="last").reset_index(drop=True)


def load_crews() -> pd.DataFrame:
    """Crew roster snapshot."""
    path = config.DATA_RAW / "crews.csv"
    if not path.exists():
        return pd.DataFrame(columns=["crew_id", "zone", "skill", "status", "base"])
    df = pd.read_csv(path, dtype=str)
    df["crew_id"] = normalise_id(df["crew_id"])
    df["zone"] = df["zone"].astype("string").str.strip()
    return df[["crew_id", "zone", "skill", "status", "base"]].drop_duplicates(["crew_id"], keep="last").reset_index(drop=True)


def check_staleness(
    feeder_load: pd.DataFrame,
    readings: pd.DataFrame,
    max_lag_hours: int = 24,
) -> dict:
    """Check feed freshness relative to the demo clock (as_of = latest loaded hour + 1h)."""
    candidates = []
    if not feeder_load.empty:
        candidates.append(pd.to_datetime(feeder_load["ts_start"], utc=True).max())
    if not readings.empty:
        candidates.append(pd.to_datetime(readings["ts_start"], utc=True).max())
    if not candidates:
        return {"as_of": None, "stale_feeders": [], "is_stale": True}
    latest = max(candidates)
    as_of = latest + pd.Timedelta(hours=1)
    cutoff = latest - pd.Timedelta(hours=max_lag_hours)
    stale_feeders: list[str] = []
    if not feeder_load.empty:
        per_feeder = pd.to_datetime(feeder_load["ts_start"], utc=True).groupby(feeder_load["feeder_id"]).max()
        stale_feeders = sorted(per_feeder[per_feeder < cutoff].index.tolist())
    return {
        "as_of": as_of.isoformat(),
        "stale_feeders": stale_feeders,
        "is_stale": len(stale_feeders) > 0,
    }


def load_weather() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Hourly temperature (deg C) and humidity per zone. Returns (clean rows, quarantined rows)."""
    raw = pd.read_csv(config.DATA_RAW / "weather_raw.csv.gz", dtype=str)
    raw["source_file"] = "weather_raw.csv.gz"
    raw["row_number"] = range(2, len(raw) + 2)

    ts, _ = parse_timestamps(raw["timestamp"])  # no zone written in this file: read as IST
    temp = pd.to_numeric(raw["temp"], errors="coerce")
    unit = raw["unit"].str.strip().str.upper()
    temp_c = temp.where(unit != "F", (temp - 32) * 5 / 9)
    humidity = pd.to_numeric(raw["humidity_pct"], errors="coerce")

    reason = _first_reason([
        (ts.isna(), "BAD_TIMESTAMP"),
        (temp.isna() | humidity.isna(), "MISSING_VALUE"),
        (~unit.isin(["C", "F"]), "UNKNOWN_UNIT"),
        (~temp_c.between(config.TEMP_C_MIN, config.TEMP_C_MAX), "OUT_OF_RANGE"),
        (~humidity.between(0, 100), "OUT_OF_RANGE"),
    ], raw.index)

    bad = reason.notna()
    quarantine = raw[bad].assign(reason=reason[bad])
    clean = pd.DataFrame({"zone": raw["zone"].str.strip(), "ts_start": ts,
                          "temp_c": temp_c, "humidity_pct": humidity})[~bad]
    clean = clean.drop_duplicates(["zone", "ts_start"], keep="last")
    return clean.reset_index(drop=True), quarantine.reset_index(drop=True)