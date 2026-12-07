import pandas as pd
from app.repositories.clean_store import load_clean
from app.core import config

class ReadingsRepository:
    def history_and_peers(self, meter_id, as_of):
        readings, meters = load_clean("meter_readings"), load_clean("meters")
        meter = meters[meters.meter_id == meter_id].iloc[0]
        local_end = as_of.tz_convert(config.LOCAL_TZ).date()
        days = pd.date_range(end=pd.Timestamp(local_end) - pd.Timedelta(days=1), periods=28, freq="D")
        dayframe = readings.copy()
        dayframe["day"] = dayframe["ts_start"].dt.tz_convert(config.LOCAL_TZ).dt.date
        dayframe = dayframe[dayframe.ts_start < as_of]
        peer_ids = set(meters[meters.category == meter.category].meter_id)
        peers = dayframe[dayframe.meter_id.isin(peer_ids)].groupby(["meter_id","day"]).kwh.sum().unstack("meter_id")
        own = dayframe[dayframe.meter_id == meter_id].groupby("day").kwh.sum()
        vals, med, low, high = [], [], [], []
        for d in days.date:
            vals.append(_num(own.get(d)))
            row = peers.loc[d].dropna().to_numpy() if d in peers.index else []
            med.append(float(pd.Series(row).median()) if len(row) else None)
            low.append(float(pd.Series(row).quantile(.25)) if len(row) else None)
            high.append(float(pd.Series(row).quantile(.75)) if len(row) else None)
        return meter, list(days.date), vals, med, low, high

def _num(v): return float(v) if pd.notna(v) else None
