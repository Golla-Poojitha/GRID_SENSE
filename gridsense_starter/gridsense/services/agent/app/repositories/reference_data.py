"""Read the reference tables the agent needs: feeders, meters, complaints, outage_events, crews.

The raw CSV files are never changed. Each loader returns a clean pandas DataFrame:
  - IDs trimmed and upper-cased (" m000396 " -> "M000396")
  - timestamps converted to UTC (naive times in the files are IST)
  - feeder areas split into a list ("Temple Road; Market Yard" -> ["Temple Road", "Market Yard"])
"""
from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path

import pandas as pd

from app.core import config


def _clean_dir() -> Path:
    return Path(os.getenv("CLEAN_DIR", str(config.REPO_DIR / "clean")))


def _read_table(name: str, csv_name: str, folder: Path | None = None) -> pd.DataFrame:
    """Prefer Platform's cleaned Parquet table; fall back to raw CSV only if clean table is absent."""
    if folder is None:
        clean_path = _clean_dir() / f"{name}.parquet"
        if clean_path.is_file():
            return pd.read_parquet(clean_path)
    return pd.read_csv((folder or config.DATA_RAW) / csv_name)


def _ids(series: pd.Series) -> pd.Series:
    """Trim + upper-case an ID column; empty strings become missing."""
    s = series.astype("string").str.strip().str.upper()
    return s.mask(s == "")


def _to_utc(series: pd.Series) -> pd.Series:
    """Text timestamps -> UTC. Values with an offset keep it; naive values are read as IST."""
    if pd.api.types.is_datetime64_any_dtype(series):
        parsed = series
    else:
        parsed = pd.to_datetime(series, errors="coerce", utc=False, format="mixed")
    if getattr(parsed.dt, "tz", None) is not None:          # whole column had offsets
        return parsed.dt.tz_convert("UTC")
    return parsed.dt.tz_localize(config.LOCAL_TZ, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")


def load_feeders(folder: Path | None = None) -> pd.DataFrame:
    df = _read_table("feeders", "feeders.csv", folder)
    df["feeder_id"] = _ids(df["feeder_id"])
    df["areas_list"] = df["areas"].fillna("").map(lambda s: [a.strip() for a in s.split(";") if a.strip()])
    if "n_meters" not in df.columns:
        meters = load_meters(folder)
        counts = meters.groupby("feeder_id").size()
        df["n_meters"] = df["feeder_id"].map(counts).fillna(0).astype(int)
    return df


def load_meters(folder: Path | None = None) -> pd.DataFrame:
    df = _read_table("meters", "meters.csv", folder)
    df["meter_id"] = _ids(df["meter_id"])
    df["feeder_id"] = _ids(df["feeder_id"])
    df["locality"] = df["locality"].astype("string").str.strip()
    return df


def load_complaints(folder: Path | None = None) -> pd.DataFrame:
    df = _read_table("complaints", "complaints.csv", folder)
    df["complaint_id"] = _ids(df["complaint_id"])
    df["consumer_ref"] = _ids(df["consumer_ref"])
    df["area_text"] = df["area_text"].astype("string").str.strip()
    df["received_ts"] = _to_utc(df["received_ts"])
    return df


def load_outage_events(folder: Path | None = None) -> pd.DataFrame:
    df = _read_table("outage_events", "outage_events.csv", folder)
    df["feeder_id"] = _ids(df["feeder_id"])
    df["start_ts"] = _to_utc(df["start_ts"])
    df["end_ts"] = _to_utc(df["end_ts"])
    df["planned"] = df["planned"].astype(bool)
    return df


def load_crews(folder: Path | None = None) -> pd.DataFrame:
    df = _read_table("crews", "crews.csv", folder)
    df["crew_id"] = _ids(df["crew_id"])
    df["status"] = df["status"].astype("string").str.strip().str.lower()
    return df


@dataclass
class ReferenceData:
    feeders: pd.DataFrame
    meters: pd.DataFrame
    complaints: pd.DataFrame
    outage_events: pd.DataFrame
    crews: pd.DataFrame


@lru_cache(maxsize=1)
def load_reference_data() -> ReferenceData:
    """Load all five tables once and keep them in memory (they are small)."""
    return ReferenceData(load_feeders(), load_meters(), load_complaints(), load_outage_events(), load_crews())
