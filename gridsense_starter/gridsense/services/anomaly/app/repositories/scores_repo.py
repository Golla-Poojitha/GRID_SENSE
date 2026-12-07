import pandas as pd
from app.repositories.clean_store import load_clean

class ScoresRepository:
    def latest(self):
        df = load_clean("anomaly_scores")
        if df.empty: raise FileNotFoundError("anomaly_scores is empty")
        latest = df["scored_at"].max()
        df = df[df["scored_at"] == latest].copy()
        return df.sort_values("rank"), load_clean("anomaly_features")

    def meter_exists(self, meter_id):
        meters = load_clean("meters")
        return meter_id in set(meters["meter_id"])

    def readings(self): return load_clean("meter_readings")
    def meters(self): return load_clean("meters")
