"""Calendar, outage, weather, and hourly grid feature construction (zero FastAPI imports)."""
import numpy as np
import pandas as pd

from app.core import config


def add_ist_calendar_features(df: pd.DataFrame, holidays: pd.DataFrame | None = None) -> pd.DataFrame:
    """Extract Asia/Kolkata calendar features from UTC ts_start without shifting peaks."""
    out = df.copy()
    ts_utc = pd.to_datetime(out["ts_start"], utc=True)
    ist = ts_utc.dt.tz_convert(config.LOCAL_TZ)

    hour = ist.dt.hour.astype(float)
    dow = ist.dt.dayofweek.astype(float)
    month = ist.dt.month.astype(float)
    date_str = ist.dt.strftime("%Y-%m-%d")

    out["hour_ist"] = hour.astype(int)
    out["dow_ist"] = dow.astype(int)
    out["month_ist"] = month.astype(int)
    out["date_ist"] = date_str

    out["hour_sin"] = np.sin(2.0 * np.pi * hour / 24.0)
    out["hour_cos"] = np.cos(2.0 * np.pi * hour / 24.0)
    out["dow_sin"] = np.sin(2.0 * np.pi * dow / 7.0)
    out["dow_cos"] = np.cos(2.0 * np.pi * dow / 7.0)
    out["month_sin"] = np.sin(2.0 * np.pi * (month - 1.0) / 12.0)
    out["month_cos"] = np.cos(2.0 * np.pi * (month - 1.0) / 12.0)

    out["is_weekend"] = (dow >= 5).astype(np.float32)

    holiday_dates: set[str] = set()
    if holidays is not None and not holidays.empty and "date" in holidays.columns:
        holiday_dates = set(pd.to_datetime(holidays["date"]).dt.strftime("%Y-%m-%d").dropna())
    out["is_holiday"] = date_str.isin(holiday_dates).astype(np.float32)
    return out


def build_hourly_panel(
    feeders: pd.DataFrame,
    clean_load: pd.DataFrame,
    weather: pd.DataFrame,
    outage_events: pd.DataFrame | None = None,
    holidays: pd.DataFrame | None = None,
    end_ts: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Build a contiguous per-feeder UTC hourly panel with causal gap flags and outages.

    Causal gap policy:
    - Never interpolates across future target timestamps; only applies causal forward-fill
      of up to MAX_FILL_HOURS (2h) for input covariates (`load_ctx`, `temp_c`, `humidity_pct`)
      so short 1-2h telemetry drops do not discard 168h windows.
    - Keeps true observed target `load_kw` untouched (NaN where missing) so evaluation and
      training losses never optimize against synthetic target values.
    - Long gaps (>2h, e.g. F10's 120h gap) remain NaN in both `load_ctx` and `load_kw`.
    """
    load_df = clean_load.copy()
    load_df["ts_start"] = pd.to_datetime(load_df["ts_start"], utc=True)
    weather_df = weather.copy()
    weather_df["ts_start"] = pd.to_datetime(weather_df["ts_start"], utc=True)

    global_min = load_df["ts_start"].min()
    global_max = end_ts if end_ts is not None else load_df["ts_start"].max()
    global_max = pd.Timestamp(global_max)
    if global_max.tzinfo is None:
        global_max = global_max.tz_localize("UTC")
    else:
        global_max = global_max.tz_convert("UTC")

    grid_ts = pd.date_range(global_min, global_max, freq="h", tz="UTC")

    outages = outage_events.copy() if outage_events is not None else pd.DataFrame()
    if not outages.empty:
        outages["start_ts"] = pd.to_datetime(outages["start_ts"], utc=True)
        outages["end_ts"] = pd.to_datetime(outages["end_ts"], utc=True)
        outages["planned"] = outages["planned"].fillna(False).astype(bool)

    parts: list[pd.DataFrame] = []
    for _, f_row in feeders.sort_values("feeder_id").iterrows():
        fid = str(f_row["feeder_id"]).strip().upper()
        zone = str(f_row["zone"]).strip()
        rated_kw = float(f_row["rated_kw"])

        f_load = load_df[load_df["feeder_id"] == fid].drop_duplicates("ts_start", keep="last")
        f_weather = weather_df[weather_df["zone"] == zone].drop_duplicates("ts_start", keep="last")

        panel = pd.DataFrame({"ts_start": grid_ts})
        panel = panel.merge(
            f_load[["ts_start", "load_kw", "is_estimated"]], on="ts_start", how="left"
        )
        panel = panel.merge(
            f_weather[["ts_start", "temp_c", "humidity_pct"]], on="ts_start", how="left"
        )

        panel["feeder_id"] = fid
        panel["zone"] = zone
        panel["rated_kw"] = rated_kw
        panel["area_type"] = str(f_row.get("area_type", "unknown"))

        # Track genuine missingness before causal ffill
        load_missing = panel["load_kw"].isna()
        weather_missing = panel["temp_c"].isna() | panel["humidity_pct"].isna()

        panel["load_is_estimated"] = panel["is_estimated"].astype("boolean").fillna(False).astype(bool)
        # Causal forward-fill up to MAX_FILL_HOURS (2h) for context inputs only
        panel["load_ctx"] = panel["load_kw"].ffill(limit=config.MAX_FILL_HOURS)
        panel["temp_ctx"] = panel["temp_c"].ffill(limit=config.MAX_FILL_HOURS)
        panel["humidity_ctx"] = panel["humidity_pct"].ffill(limit=config.MAX_FILL_HOURS)

        filled_load = load_missing & panel["load_ctx"].notna()
        filled_weather = weather_missing & panel["temp_ctx"].notna() & panel["humidity_ctx"].notna()
        panel["is_estimated"] = (panel["load_is_estimated"] | filled_load | filled_weather).astype(np.float32)

        # Outage flags (both any outage in history and planned-only for future horizon)
        is_outage = np.zeros(len(panel), dtype=np.float32)
        is_planned = np.zeros(len(panel), dtype=np.float32)
        if not outages.empty:
            f_out = outages[outages["feeder_id"] == fid]
            for _, o in f_out.iterrows():
                o_end = o["end_ts"] if pd.notna(o["end_ts"]) else global_max
                mask = (panel["ts_start"] >= o["start_ts"]) & (panel["ts_start"] <= o_end)
                is_outage[mask.to_numpy()] = 1.0
                if bool(o["planned"]):
                    is_planned[mask.to_numpy()] = 1.0
        panel["is_outage"] = is_outage
        panel["is_planned_outage"] = is_planned
        parts.append(panel)

    combined = pd.concat(parts, ignore_index=True)
    combined = add_ist_calendar_features(combined, holidays=holidays)
    return combined.sort_values(["feeder_id", "ts_start"]).reset_index(drop=True)
