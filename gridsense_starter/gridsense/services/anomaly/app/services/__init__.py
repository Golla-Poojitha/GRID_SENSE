"""Read the raw data files and return clean tables for the anomaly model.

Raw files in data/raw are only read, never changed.
"""
import pandas as pd

from app.core import config


def normalise_id(ids: pd.Series) -> pd.Series:
    """Fix ID text: ' m000123 ' -> 'M000123'. Only spaces and letter case change."""
    return ids.astype("string").str.strip().str.upper()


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


def load_inspections(meters: pd.DataFrame) -> pd.DataFrame:
    """Inspection outcomes (our labels). Rows with an unknown meter or outcome are dropped."""
    df = pd.read_csv(config.DATA_RAW / "inspections.csv", dtype=str)
    df["meter_id"] = normalise_id(df["meter_id"])
    df["outcome"] = df["outcome"].str.strip().str.lower()
    df["inspected_on"] = pd.to_datetime(df["inspected_on"], errors="coerce")

    valid = (
        df["meter_id"].isin(meters["meter_id"])
        & df["outcome"].isin(config.INSPECTION_OUTCOMES)
        & df["inspected_on"].notna()
    )
    return df[valid].reset_index(drop=True)


def load_outages() -> pd.DataFrame:
    """Feeder outages. Times in the file are Indian time; we store them in UTC."""
    df = pd.read_csv(config.DATA_RAW / "outage_events.csv", dtype=str)
    df["feeder_id"] = normalise_id(df["feeder_id"])
    for col in ["start_ts", "end_ts"]:
        local = pd.to_datetime(df[col], errors="coerce")
        df[col] = local.dt.tz_localize(config.LOCAL_TZ).dt.tz_convert("UTC")
    df["planned"] = df["planned"].str.strip() == "1"
    return df