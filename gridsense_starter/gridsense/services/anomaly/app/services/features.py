"""Features per meter: numbers that describe how a meter behaves, compared later with its peers.

All features are computed from clean data only, over a window that ends at `as_of`.
Hours when the meter's feeder had an outage, and hours we filled ourselves (is_estimated),
are left out so they cannot create fake anomalies.
"""
import pandas as pd

from app.core import config

WINDOW_DAYS = 28          # most features look at the last 4 weeks
BASELINE_DAYS = 28        # week_change compares the last 7 days with the 28 days before them
NEAR_ZERO_KWH = 0.01      # below this, an hour counts as "near zero"
NIGHT_HOURS = range(0, 5)     # 00:00-05:00 IST
DAY_HOURS = range(10, 17)     # 10:00-17:00 IST


def outage_hours(outages: pd.DataFrame) -> pd.DataFrame:
    """Every (feeder_id, hour) that was inside an outage, as UTC hour starts."""
    rows = []
    for _, event in outages.iterrows():
        start = event["start_ts"].floor("h")
        end = event["end_ts"] if pd.notna(event["end_ts"]) else start
        for hour in pd.date_range(start, end, freq="h", inclusive="left"):
            rows.append((event["feeder_id"], hour))
    return pd.DataFrame(rows, columns=["feeder_id", "ts_start"]).drop_duplicates()


def prepare_readings(readings: pd.DataFrame, meters: pd.DataFrame, outages: pd.DataFrame,
                     as_of: pd.Timestamp, days: int) -> pd.DataFrame:
    """Keep the last `days` days before as_of, drop outage and estimated hours, add IST hour."""
    start = as_of - pd.Timedelta(days=days)
    df = readings[(readings["ts_start"] >= start) & (readings["ts_start"] < as_of)]
    df = df.merge(meters[["meter_id", "feeder_id"]], on="meter_id", how="left")

    off = outage_hours(outages).assign(in_outage=True)
    df = df.merge(off, on=["feeder_id", "ts_start"], how="left")
    df = df[df["in_outage"].isna() & ~df["is_estimated"]].drop(columns=["in_outage"])

    df["hour_ist"] = df["ts_start"].dt.tz_convert(config.LOCAL_TZ).dt.hour
    return df.reset_index(drop=True)


def longest_zero_run(group: pd.DataFrame) -> int:
    """Longest run of consecutive hours below NEAR_ZERO_KWH (a missing hour breaks the run)."""
    g = group.sort_values("ts_start")
    zero = g["kwh"] < NEAR_ZERO_KWH
    next_hour = g["ts_start"].diff() == pd.Timedelta(hours=1)
    run_id = (~(zero & zero.shift(fill_value=False) & next_hour)).cumsum()
    runs = zero.groupby(run_id).sum()
    return int(runs.max()) if len(runs) else 0


def basic_features(readings: pd.DataFrame, meters: pd.DataFrame, outages: pd.DataFrame,
                   as_of: pd.Timestamp) -> pd.DataFrame:
    """Five per-meter features that need only the meter's own readings."""
    recent = prepare_readings(readings, meters, outages, as_of, WINDOW_DAYS)
    by_meter = recent.groupby("meter_id")

    out = pd.DataFrame(index=meters["meter_id"])
    mean_kwh = by_meter["kwh"].mean()
    peak_kwh = by_meter["kwh"].max()
    out["mean_kwh"] = mean_kwh
    out["load_factor"] = (mean_kwh / peak_kwh).where(peak_kwh > 0, 0.0)

    night = recent[recent["hour_ist"].isin(NIGHT_HOURS)].groupby("meter_id")["kwh"].mean()
    day = recent[recent["hour_ist"].isin(DAY_HOURS)].groupby("meter_id")["kwh"].mean()
    out["night_day_ratio"] = (night / day).where(day > 0)

    out["zero_streak_max"] = by_meter.apply(longest_zero_run, include_groups=False)

    longer = prepare_readings(readings, meters, outages, as_of, 7 + BASELINE_DAYS)
    last_week_start = as_of - pd.Timedelta(days=7)
    this_week = longer[longer["ts_start"] >= last_week_start].groupby("meter_id")["kwh"].mean()
    before = longer[longer["ts_start"] < last_week_start].groupby("meter_id")["kwh"].mean()
    out["week_change"] = (this_week / before - 1).where(before > 0)

    expected_hours = WINDOW_DAYS * 24
    out["coverage"] = by_meter.size().reindex(out.index, fill_value=0) / expected_hours
    out["zero_streak_max"] = out["zero_streak_max"].fillna(0).astype(int)
    return out.reset_index()
TEMP_WINDOW_DAYS = 90     # temperature needs a longer stretch to see hot and cool days
MIN_HOURS_FOR_CORR = 48   # fewer shared hours than this -> correlation is not trusted


def peer_z(features: pd.DataFrame, meters: pd.DataFrame) -> pd.Series:
    """How far a meter's average use is from its category's average, in standard deviations."""
    df = features[["meter_id", "mean_kwh"]].merge(meters[["meter_id", "category"]], on="meter_id")
    group = df.groupby("category")["mean_kwh"]
    z = (df["mean_kwh"] - group.transform("mean")) / group.transform("std")
    return pd.Series(z.to_numpy(), index=df["meter_id"])


def feeder_corr(recent: pd.DataFrame, feeder_load: pd.DataFrame) -> pd.Series:
    """Correlation of each meter's hourly use with its feeder's hourly load (same hours)."""
    df = recent.merge(feeder_load, on=["feeder_id", "ts_start"], how="inner")

    def corr(g: pd.DataFrame) -> float:
        if len(g) < MIN_HOURS_FOR_CORR or g["kwh"].std() == 0:
            return float("nan")
        return g["kwh"].corr(g["load_kw"])

    return df.groupby("meter_id").apply(corr, include_groups=False)


def temp_sensitivity(longer: pd.DataFrame, feeders: pd.DataFrame, weather: pd.DataFrame) -> pd.Series:
    """Change in daily use per +1 degree C, as a share of the meter's own average use."""
    df = longer.merge(feeders[["feeder_id", "zone"]], on="feeder_id")
    df["day"] = df["ts_start"].dt.tz_convert(config.LOCAL_TZ).dt.date
    daily_use = df.groupby(["meter_id", "zone", "day"], as_index=False)["kwh"].mean()

    w = weather.copy()
    w["day"] = w["ts_start"].dt.tz_convert(config.LOCAL_TZ).dt.date
    daily_temp = w.groupby(["zone", "day"], as_index=False)["temp_c"].mean()
    daily = daily_use.merge(daily_temp, on=["zone", "day"])

    def slope(g: pd.DataFrame) -> float:
        if len(g) < 14 or g["temp_c"].var() == 0 or g["kwh"].mean() == 0:
            return float("nan")
        b = g["kwh"].cov(g["temp_c"]) / g["temp_c"].var()   # kWh per degree C
        return b / g["kwh"].mean()                          # as a share of normal use

    return daily.groupby("meter_id").apply(slope, include_groups=False)


def energy_balance_gap(recent: pd.DataFrame, feeder_load: pd.DataFrame,
                       as_of: pd.Timestamp) -> pd.Series:
    """Per feeder: (energy into the feeder - energy its meters recorded) / energy in, last 4 weeks."""
    start = as_of - pd.Timedelta(days=WINDOW_DAYS)
    load = feeder_load[(feeder_load["ts_start"] >= start) & (feeder_load["ts_start"] < as_of)]
    shared_hours = load[["feeder_id", "ts_start"]]
    metered = recent.merge(shared_hours, on=["feeder_id", "ts_start"])

    energy_in = load.groupby("feeder_id")["load_kw"].sum()        # kW x 1 hour = kWh
    energy_metered = metered.groupby("feeder_id")["kwh"].sum()
    return ((energy_in - energy_metered) / energy_in).rename("energy_balance_gap")


FEATURE_COLUMNS = ["load_factor", "night_day_ratio", "zero_streak_max", "week_change",
                   "peer_z", "feeder_corr", "temp_sensitivity", "energy_balance_gap", "coverage"]


def build_features(data: dict, as_of: pd.Timestamp) -> pd.DataFrame:
    """All features for every meter at one moment. `data` holds the clean tables by name."""
    readings, meters, outages = data["meter_readings"], data["meters"], data["outage_events"]

    out = basic_features(readings, meters, outages, as_of)
    out["peer_z"] = out["meter_id"].map(peer_z(out, meters))

    recent = prepare_readings(readings, meters, outages, as_of, WINDOW_DAYS)
    out["feeder_corr"] = out["meter_id"].map(feeder_corr(recent, data["clean_load"]))

    longer = prepare_readings(readings, meters, outages, as_of, TEMP_WINDOW_DAYS)
    out["temp_sensitivity"] = out["meter_id"].map(
        temp_sensitivity(longer, data["feeders"], data["weather"]))

    out = out.merge(meters[["meter_id", "feeder_id", "category"]], on="meter_id")
    gap = energy_balance_gap(recent, data["clean_load"], as_of)
    out["energy_balance_gap"] = out["feeder_id"].map(gap)

    out["as_of"] = as_of
    return out[["meter_id", "feeder_id", "category", "as_of", "mean_kwh"] + FEATURE_COLUMNS]


def load_feature_data() -> dict:
    """The clean tables the features need, read through the one data door."""
    from app.repositories.clean_store import load_clean
    names = ["meter_readings", "meters", "feeders", "outage_events", "clean_load", "weather"]
    return {name: load_clean(name) for name in names}