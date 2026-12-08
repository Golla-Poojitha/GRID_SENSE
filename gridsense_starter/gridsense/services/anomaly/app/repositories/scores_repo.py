from functools import lru_cache
from pathlib import Path

import pandas as pd

from app.core import config
from app.repositories.clean_store import load_clean


@lru_cache(maxsize=4)
def _meter_id_set(meters_path: str, mtime_ns: int) -> frozenset[str]:
    del mtime_ns
    return frozenset(pd.read_parquet(Path(meters_path), columns=["meter_id"])["meter_id"])


class ScoresRepository:
    def latest(self):
        df = load_clean("anomaly_scores")
        if df.empty: raise FileNotFoundError("anomaly_scores is empty")
        latest = df["scored_at"].max()
        df = df[df["scored_at"] == latest].copy()
        return df.sort_values("rank"), load_clean("anomaly_features")

    def meter_exists(self, meter_id):
        path = config.CLEAN_DIR / "meters.parquet"
        if not path.exists():
            return False
        return meter_id in _meter_id_set(str(path), path.stat().st_mtime_ns)

    def readings(self): return load_clean("meter_readings")
    def meters(self): return load_clean("meters")
