"""Idempotent storage & retrieval for persisted forecasts and daily forecast_errors."""
import pandas as pd
from sqlalchemy import text

from app.core import config
from app.repositories.clean_repo import _engine, _ensure_utc


class ForecastRepository:
    """Read and idempotently upsert forecasts and forecast_errors."""

    def upsert_forecasts(self, df: pd.DataFrame) -> int:
        """Upsert predictions keyed on (feeder_id, target_ts, model_version)."""
        if df.empty:
            return 0
        required = {"feeder_id", "target_ts", "predicted_kw", "model_version"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Missing forecast columns: {sorted(missing)}")

        out = df.copy()
        out["feeder_id"] = out["feeder_id"].astype(str).str.strip().str.upper()
        out["target_ts"] = pd.to_datetime(out["target_ts"], utc=True)
        out["predicted_kw"] = pd.to_numeric(out["predicted_kw"]).clip(lower=0.0)
        if "created_at" not in out.columns:
            out["created_at"] = pd.Timestamp.now(tz="UTC")
        else:
            out["created_at"] = pd.to_datetime(out["created_at"], utc=True)

        if config.DATABASE_URL:
            sql = text(
                """
                INSERT INTO forecasts (feeder_id, target_ts, predicted_kw, model_version, created_at)
                VALUES (:feeder_id, :target_ts, :predicted_kw, :model_version, :created_at)
                ON CONFLICT (feeder_id, target_ts, model_version)
                DO UPDATE SET predicted_kw = EXCLUDED.predicted_kw, created_at = EXCLUDED.created_at
                """
            )
            records = out[["feeder_id", "target_ts", "predicted_kw", "model_version", "created_at"]].to_dict("records")
            with _engine(config.DATABASE_URL).begin() as conn:
                conn.execute(sql, records)
            return len(records)

        config.CLEAN_DIR.mkdir(parents=True, exist_ok=True)
        path = config.CLEAN_DIR / "forecasts.parquet"
        if path.exists():
            existing = _ensure_utc(pd.read_parquet(path), ["target_ts", "created_at"])
            combined = pd.concat([existing, out], ignore_index=True)
        else:
            combined = out
        combined = combined.drop_duplicates(
            subset=["feeder_id", "target_ts", "model_version"], keep="last"
        ).sort_values(["model_version", "feeder_id", "target_ts"]).reset_index(drop=True)
        combined.to_parquet(path, index=False)
        return len(out)

    def load_forecasts(
        self,
        model_version: str | None = None,
        feeder_id: str | None = None,
    ) -> pd.DataFrame:
        """Load persisted forecasts, optionally filtered by model_version and feeder_id."""
        if config.DATABASE_URL:
            clauses = []
            params: dict = {}
            if model_version:
                clauses.append("model_version = :model_version")
                params["model_version"] = model_version
            if feeder_id:
                clauses.append("feeder_id = :feeder_id")
                params["feeder_id"] = feeder_id.upper()
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            df = pd.read_sql(
                text(f"SELECT feeder_id, target_ts, predicted_kw, model_version, created_at FROM forecasts {where} ORDER BY target_ts"),
                _engine(config.DATABASE_URL),
                params=params,
            )
            return _ensure_utc(df, ["target_ts", "created_at"])

        path = config.CLEAN_DIR / "forecasts.parquet"
        if not path.exists():
            return pd.DataFrame(columns=["feeder_id", "target_ts", "predicted_kw", "model_version", "created_at"])
        df = _ensure_utc(pd.read_parquet(path), ["target_ts", "created_at"])
        if model_version is not None:
            df = df[df["model_version"] == model_version]
        if feeder_id is not None:
            df = df[df["feeder_id"] == feeder_id.upper()]
        return df.sort_values(["feeder_id", "target_ts"]).reset_index(drop=True)

    def upsert_forecast_errors(self, df: pd.DataFrame) -> int:
        """Upsert daily forecast_errors keyed on (feeder_id, day, model_version)."""
        if df.empty:
            return 0
        out = df.copy()
        out["feeder_id"] = out["feeder_id"].astype(str).str.strip().str.upper()
        out["day"] = pd.to_datetime(out["day"]).dt.date

        if config.DATABASE_URL:
            sql = text(
                """
                INSERT INTO forecast_errors (feeder_id, day, wape, rmse, model_version)
                VALUES (:feeder_id, :day, :wape, :rmse, :model_version)
                ON CONFLICT (feeder_id, day, model_version)
                DO UPDATE SET wape = EXCLUDED.wape, rmse = EXCLUDED.rmse
                """
            )
            records = out[["feeder_id", "day", "wape", "rmse", "model_version"]].to_dict("records")
            with _engine(config.DATABASE_URL).begin() as conn:
                conn.execute(sql, records)
            return len(records)

        config.CLEAN_DIR.mkdir(parents=True, exist_ok=True)
        path = config.CLEAN_DIR / "forecast_errors.parquet"
        if path.exists():
            existing = pd.read_parquet(path)
            existing["day"] = pd.to_datetime(existing["day"]).dt.date
            combined = pd.concat([existing, out], ignore_index=True)
        else:
            combined = out
        combined = combined.drop_duplicates(
            subset=["feeder_id", "day", "model_version"], keep="last"
        ).sort_values(["model_version", "feeder_id", "day"]).reset_index(drop=True)
        combined.to_parquet(path, index=False)
        return len(out)

    def load_forecast_errors(self, feeder_id: str | None = None) -> pd.DataFrame:
        """Load persisted daily forecast_errors."""
        if config.DATABASE_URL:
            where = "WHERE feeder_id = :feeder_id" if feeder_id else ""
            params = {"feeder_id": feeder_id.upper()} if feeder_id else {}
            df = pd.read_sql(
                text(f"SELECT feeder_id, day, wape, rmse, model_version FROM forecast_errors {where} ORDER BY day"),
                _engine(config.DATABASE_URL),
                params=params,
            )
            df["day"] = pd.to_datetime(df["day"]).dt.date
            return df

        path = config.CLEAN_DIR / "forecast_errors.parquet"
        if not path.exists():
            return pd.DataFrame(columns=["feeder_id", "day", "wape", "rmse", "model_version"])
        df = pd.read_parquet(path)
        df["day"] = pd.to_datetime(df["day"]).dt.date
        if feeder_id is not None:
            df = df[df["feeder_id"] == feeder_id.upper()]
        return df.sort_values(["feeder_id", "day"]).reset_index(drop=True)
