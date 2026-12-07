"""Batch forecast generation and daily error backfill (zero FastAPI imports)."""
from typing import Any

import numpy as np
import pandas as pd

from app.core import config
from app.repositories.clean_repo import CleanDataRepository, resolve_as_of
from app.repositories.forecast_repo import ForecastRepository
from app.repositories.model_store import load_bundle
from app.services.baselines import RidgeForecaster
from app.services.evaluation import compute_metrics
from app.services.features import build_hourly_panel
from app.services.windows import FeederScaler, build_inference_inputs


def predict_from_bundle(
    bundle: dict[str, Any],
    inputs: dict[str, Any],
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None]:
    """Run CPU inference using either a PyTorch DL model or a RidgeForecaster bundle."""
    model = bundle["model"]
    scaler = FeederScaler.from_dict(bundle["scaler_state"])
    feeder_ids = np.array(inputs["feeder_ids"])

    if isinstance(model, RidgeForecaster):
        pred_kw = model.predict_kw(
            inputs["X_past"],
            inputs["X_future"],
            inputs["feeder_idx"],
            inputs["static_feats"],
            scaler,
            feeder_ids,
        )
        return pred_kw, None, None

    import torch

    model.eval()
    with torch.no_grad():
        out = model(
            torch.from_numpy(inputs["X_past"]),
            torch.from_numpy(inputs["X_future"]),
            torch.from_numpy(inputs["feeder_idx"]),
            torch.from_numpy(inputs["static_feats"]),
        ).cpu().numpy()

    kw = scaler.inverse_load(feeder_ids, out)
    if kw.ndim == 3 and kw.shape[2] == 3:
        kw_sorted = np.sort(kw, axis=2)
        return kw_sorted[:, :, 1], kw_sorted[:, :, 0], kw_sorted[:, :, 2]
    return kw, None, None


def run_batch_forecast(
    model_version: str | None = None,
    horizon_hours: int = config.HORIZON_HOURS,
) -> dict[str, Any]:
    """Generate next-24h forecasts from `as_of` for all feeders and persist idempotently."""
    clean_repo = CleanDataRepository()
    forecast_repo = ForecastRepository()
    bundle = load_bundle(model_version)
    version = bundle["info"]["model_version"]

    tables = clean_repo.load_all()
    as_of = resolve_as_of(tables["clean_load"])
    panel = build_hourly_panel(
        feeders=tables["feeders"],
        clean_load=tables["clean_load"],
        weather=tables["weather"],
        outage_events=tables["outage_events"],
        holidays=tables["holidays"],
        end_ts=as_of - pd.Timedelta(hours=1),
    )

    scaler = FeederScaler.from_dict(bundle["scaler_state"])
    inputs = build_inference_inputs(
        panel=panel,
        scaler=scaler,
        as_of=as_of,
        holidays=tables["holidays"],
        outage_events=tables["outage_events"],
        context_hours=int(bundle["info"].get("context_hours", config.CONTEXT_HOURS)),
        horizon_hours=horizon_hours,
        weather_mode="none",
    )

    pred_kw, p10_kw, p90_kw = predict_from_bundle(bundle, inputs)
    now_utc = pd.Timestamp.now(tz="UTC")
    rows: list[dict[str, Any]] = []
    for i, fid in enumerate(inputs["feeder_ids"]):
        for h, ts in enumerate(inputs["target_ts"]):
            row: dict[str, Any] = {
                "feeder_id": fid,
                "target_ts": ts,
                "predicted_kw": round(float(pred_kw[i, h]), 4),
                "model_version": version,
                "created_at": now_utc,
            }
            if p10_kw is not None and p90_kw is not None:
                row["p10_kw"] = round(float(p10_kw[i, h]), 4)
                row["p90_kw"] = round(float(p90_kw[i, h]), 4)
            rows.append(row)

    written = forecast_repo.upsert_forecasts(pd.DataFrame(rows))
    errors_written = backfill_forecast_errors(clean_repo, forecast_repo)
    return {
        "model_version": version,
        "as_of": as_of.isoformat(),
        "feeders_scored": len(inputs["feeder_ids"]),
        "rows_written": written,
        "error_rows_written": errors_written,
    }


def backfill_forecast_errors(
    clean_repo: CleanDataRepository | None = None,
    forecast_repo: ForecastRepository | None = None,
) -> int:
    """Score persisted forecasts against clean_load actuals whenever actuals exist."""
    c_repo = clean_repo or CleanDataRepository()
    f_repo = forecast_repo or ForecastRepository()

    preds = f_repo.load_forecasts()
    if preds.empty:
        return 0
    actuals = c_repo.load_clean_load()[["feeder_id", "ts_start", "load_kw"]].rename(
        columns={"ts_start": "target_ts"}
    )
    joined = preds.merge(actuals, on=["feeder_id", "target_ts"], how="inner")
    joined = joined[joined["load_kw"].notna()]
    if joined.empty:
        return 0

    joined["day"] = joined["target_ts"].dt.tz_convert(config.LOCAL_TZ).dt.date
    err_rows: list[dict[str, Any]] = []
    for (fid, day, ver), grp in joined.groupby(["feeder_id", "day", "model_version"]):
        m = compute_metrics(grp["load_kw"].to_numpy(), grp["predicted_kw"].to_numpy())
        err_rows.append(
            {
                "feeder_id": fid,
                "day": day,
                "wape": m["wape"],
                "rmse": m["rmse"],
                "model_version": ver,
            }
        )
    return f_repo.upsert_forecast_errors(pd.DataFrame(err_rows))
