"""Read-only access to cleaned tables (Parquet in CLEAN_DIR or PostgreSQL via DATABASE_URL)."""
from functools import lru_cache
import pandas as pd
from sqlalchemy import create_engine, text

from app.core import config


@lru_cache(maxsize=4)
def _engine(database_url: str):
    return create_engine(database_url, pool_pre_ping=True)


def _read_parquet(name: str) -> pd.DataFrame:
    path = config.CLEAN_DIR / f"{name}.parquet"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Run Platform/Anomaly data cleaning pipeline first."
        )
    return pd.read_parquet(path)


def _ensure_utc(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    out = df.copy()
    for col in cols:
        if col in out.columns and len(out) > 0:
            out[col] = pd.to_datetime(out[col], utc=True)
    return out


class CleanDataRepository:
    """Single data door for cleaned forecasting inputs."""

    def load_feeders(self) -> pd.DataFrame:
        if config.DATABASE_URL:
            df = pd.read_sql(
                text("SELECT feeder_id, zone, rated_kw, area_type, areas FROM feeders"),
                _engine(config.DATABASE_URL),
            )
        else:
            df = _read_parquet("feeders")
        df["feeder_id"] = df["feeder_id"].astype(str).str.strip().str.upper()
        return df

    def load_clean_load(self) -> pd.DataFrame:
        if config.DATABASE_URL:
            df = pd.read_sql(
                text("SELECT feeder_id, ts_start, load_kw, is_estimated FROM clean_load"),
                _engine(config.DATABASE_URL),
            )
        else:
            df = _read_parquet("clean_load")
        if "is_estimated" not in df.columns:
            df["is_estimated"] = False
        df["feeder_id"] = df["feeder_id"].astype(str).str.strip().str.upper()
        return _ensure_utc(df, ["ts_start"])

    def load_weather(self) -> pd.DataFrame:
        if config.DATABASE_URL:
            df = pd.read_sql(
                text("SELECT zone, ts_start, temp_c, humidity_pct FROM weather"),
                _engine(config.DATABASE_URL),
            )
        else:
            df = _read_parquet("weather")
        df["zone"] = df["zone"].astype(str).str.strip()
        return _ensure_utc(df, ["ts_start"])

    def load_outages(self) -> pd.DataFrame:
        if config.DATABASE_URL:
            df = pd.read_sql(
                text("SELECT event_id, feeder_id, start_ts, end_ts, cause, planned FROM outage_events"),
                _engine(config.DATABASE_URL),
            )
        else:
            path = config.CLEAN_DIR / "outage_events.parquet"
            if not path.exists():
                return pd.DataFrame(columns=["event_id", "feeder_id", "start_ts", "end_ts", "cause", "planned"])
            df = pd.read_parquet(path)
        df["feeder_id"] = df["feeder_id"].astype(str).str.strip().str.upper()
        df["planned"] = df["planned"].fillna(False).astype(bool)
        return _ensure_utc(df, ["start_ts", "end_ts"])

    def load_holidays(self) -> pd.DataFrame:
        """Load holiday calendar (Parquet/Postgres if present, else read-only raw fallback)."""
        if config.DATABASE_URL:
            try:
                df = pd.read_sql(text("SELECT date, name, note FROM holidays"), _engine(config.DATABASE_URL))
                df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
                return df
            except Exception:
                pass
        parquet_path = config.CLEAN_DIR / "holidays.parquet"
        if parquet_path.exists():
            df = pd.read_parquet(parquet_path)
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            return df
        raw_path = config.DATA_RAW / "holidays.csv"
        if raw_path.exists():
            df = pd.read_csv(raw_path, dtype=str)
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            return df
        return pd.DataFrame(columns=["date", "name", "note"])

    def load_all(self) -> dict[str, pd.DataFrame]:
        """Load all forecasting tables in one dict."""
        return {
            "feeders": self.load_feeders(),
            "clean_load": self.load_clean_load(),
            "weather": self.load_weather(),
            "outage_events": self.load_outages(),
            "holidays": self.load_holidays(),
        }


def resolve_as_of(clean_load: pd.DataFrame) -> pd.Timestamp:
    """Resolve the demo/operational clock as UTC Timestamp (last loaded hour + 1h)."""
    if config.DEMO_AS_OF:
        ts = pd.Timestamp(config.DEMO_AS_OF)
        return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    if clean_load.empty:
        raise ValueError("clean_load is empty; cannot infer as_of timestamp")
    last_ts = pd.to_datetime(clean_load["ts_start"], utc=True).max()
    return last_ts + pd.Timedelta(hours=1)
