"""Generate local CLEAN_DIR parquet tables for forecasting (read-only over data/raw).

Intended for standalone local/Colab testing when Platform's full pipeline has not run yet.
Follows the exact cleaning rules in contracts/conventions.md and data/DATA_CARD.md.
"""
import pandas as pd

from app.core import config


def _normalise_id(ids: pd.Series) -> pd.Series:
    return ids.astype("string").str.strip().str.upper()


def _parse_timestamps(raw: pd.Series) -> pd.Series:
    text = raw.astype("string").str.strip()
    ts = pd.Series(pd.NaT, index=text.index, dtype="datetime64[ns, UTC]")
    has_zone = text.str.contains(r"(?:Z|[+-]\d\d:\d\d)$", regex=True, na=False)
    ts[has_zone] = pd.to_datetime(text[has_zone], utc=True, format="ISO8601", errors="coerce")
    day_first = ~has_zone & text.str.match(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$", na=False)
    ts[day_first] = (
        pd.to_datetime(text[day_first], format="%d/%m/%Y %H:%M", errors="coerce")
        .dt.tz_localize(config.LOCAL_TZ)
        .dt.tz_convert("UTC")
    )
    plain = ~has_zone & ~day_first & text.str.match(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", na=False)
    ts[plain] = (
        pd.to_datetime(text[plain], format="ISO8601", errors="coerce")
        .dt.tz_localize(config.LOCAL_TZ)
        .dt.tz_convert("UTC")
    )
    return ts.dt.tz_convert(config.LOCAL_TZ).dt.floor("h").dt.tz_convert("UTC")


def main() -> None:
    config.CLEAN_DIR.mkdir(parents=True, exist_ok=True)

    feeders = pd.read_csv(config.DATA_RAW / "feeders.csv", dtype=str)
    feeders["feeder_id"] = _normalise_id(feeders["feeder_id"])
    feeders["rated_kw"] = pd.to_numeric(feeders["rated_kw"], errors="coerce")
    feeders = feeders[["feeder_id", "zone", "rated_kw", "area_type", "areas"]]

    raw_fl = pd.read_csv(config.DATA_RAW / "feeder_load_raw.csv.gz", dtype=str)
    fl_fid = _normalise_id(raw_fl["feeder_id"])
    fl_ts = _parse_timestamps(raw_fl["timestamp"])
    fl_val = pd.to_numeric(raw_fl["load_kw"], errors="coerce")
    fl_kw = fl_val * raw_fl["unit"].map({"kW": 1.0, "MW": 1000.0})
    limit = fl_fid.map(feeders.set_index("feeder_id")["rated_kw"]) * 2.0
    valid_fl = fl_fid.isin(feeders["feeder_id"]) & fl_ts.notna() & fl_kw.notna() & (fl_kw >= 0) & (fl_kw <= limit)
    clean_load = (
        pd.DataFrame({"feeder_id": fl_fid, "ts_start": fl_ts, "load_kw": fl_kw, "is_estimated": False})[valid_fl]
        .drop_duplicates(["feeder_id", "ts_start"], keep="last")
        .reset_index(drop=True)
    )

    raw_w = pd.read_csv(config.DATA_RAW / "weather_raw.csv.gz", dtype=str)
    w_ts = _parse_timestamps(raw_w["timestamp"])
    w_temp = pd.to_numeric(raw_w["temp"], errors="coerce")
    w_unit = raw_w["unit"].str.strip().str.upper()
    w_temp_c = w_temp.where(w_unit != "F", (w_temp - 32.0) * 5.0 / 9.0)
    w_hum = pd.to_numeric(raw_w["humidity_pct"], errors="coerce")
    valid_w = w_ts.notna() & w_unit.isin(["C", "F"]) & w_temp_c.between(-10.0, 50.0) & w_hum.between(0.0, 100.0)
    weather = (
        pd.DataFrame({"zone": raw_w["zone"].str.strip(), "ts_start": w_ts, "temp_c": w_temp_c, "humidity_pct": w_hum})[valid_w]
        .drop_duplicates(["zone", "ts_start"], keep="last")
        .reset_index(drop=True)
    )

    outages = pd.read_csv(config.DATA_RAW / "outage_events.csv", dtype=str)
    outages["feeder_id"] = _normalise_id(outages["feeder_id"])
    for col in ["start_ts", "end_ts"]:
        outages[col] = pd.to_datetime(outages[col], errors="coerce").dt.tz_localize(config.LOCAL_TZ).dt.tz_convert("UTC")
    outages["planned"] = outages["planned"].str.strip() == "1"

    holidays = pd.read_csv(config.DATA_RAW / "holidays.csv", dtype=str)

    for name, df in [
        ("feeders", feeders),
        ("clean_load", clean_load),
        ("weather", weather),
        ("outage_events", outages),
        ("holidays", holidays),
    ]:
        df.to_parquet(config.CLEAN_DIR / f"{name}.parquet", index=False)
        print(f"Saved {name}: {len(df):,} rows")


if __name__ == "__main__":
    main()
