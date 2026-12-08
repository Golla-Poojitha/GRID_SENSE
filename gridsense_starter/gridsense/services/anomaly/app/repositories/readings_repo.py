from functools import lru_cache
from pathlib import Path

import pandas as pd

from app.core import config
from app.repositories.clean_store import load_clean


@lru_cache(maxsize=4)
def _daily_meter_kwh(readings_path: str, mtime_ns: int, as_of_iso: str) -> pd.DataFrame:
    """Read only the 29-day window before as_of with Parquet predicate pushdown and cache daily sums."""
    del mtime_ns  # cache key invalidation only
    as_of = pd.Timestamp(as_of_iso)
    window_start = as_of - pd.Timedelta(days=30)
    path = Path(readings_path)
    df = pd.read_parquet(
        path,
        columns=["meter_id", "ts_start", "kwh"],
        filters=[("ts_start", ">=", window_start), ("ts_start", "<", as_of)],
    )
    if df.empty:
        return pd.DataFrame(columns=["meter_id", "day", "kwh"])
    df["day"] = pd.to_datetime(df["ts_start"], utc=True).dt.tz_convert(config.LOCAL_TZ).dt.date
    return df.groupby(["meter_id", "day"], as_index=False)["kwh"].sum()


class ReadingsRepository:
    def history_and_peers(self, meter_id, as_of):
        meters = load_clean("meters")
        meter = meters[meters.meter_id == meter_id].iloc[0]
        local_end = as_of.tz_convert(config.LOCAL_TZ).date()
        days = pd.date_range(end=pd.Timestamp(local_end) - pd.Timedelta(days=1), periods=28, freq="D")

        readings_path = config.CLEAN_DIR / "meter_readings.parquet"
        if not readings_path.exists():
            raise FileNotFoundError(f"{readings_path} not found. Run first: python -m app.repositories.clean_store")
        daily = _daily_meter_kwh(str(readings_path), readings_path.stat().st_mtime_ns, as_of.isoformat())

        peer_ids = set(meters[meters.category == meter.category].meter_id)
        peers = daily[daily.meter_id.isin(peer_ids)].pivot(index="day", columns="meter_id", values="kwh")
        own = daily[daily.meter_id == meter_id].set_index("day")["kwh"]
        vals, med, low, high = [], [], [], []
        for d in days.date:
            vals.append(_num(own.get(d)))
            row = peers.loc[d].dropna().to_numpy() if d in peers.index else []
            med.append(float(pd.Series(row).median()) if len(row) else None)
            low.append(float(pd.Series(row).quantile(.25)) if len(row) else None)
            high.append(float(pd.Series(row).quantile(.75)) if len(row) else None)
        return meter, list(days.date), vals, med, low, high


def _num(v): return float(v) if pd.notna(v) else None
