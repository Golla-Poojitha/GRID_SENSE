"""Forecast API v1 routers (parse, validate, call repository/service, return)."""
from typing import Annotated

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from app.core import config
from app.core.security import require_role
from app.schemas.forecast import (
    ActualPoint,
    AccuracyOut,
    ForecastOut,
    ForecastSummaryItem,
    ForecastSummaryOut,
    HourPoint,
)

router = APIRouter(prefix="/api/v1/forecast", tags=["forecast"])


def _get_state_or_503(request: Request):
    bundle = getattr(request.app.state, "bundle", None)
    forecasts_df = getattr(request.app.state, "forecasts_df", None)
    feeders_df = getattr(request.app.state, "feeders_df", None)
    if bundle is None or forecasts_df is None or feeders_df is None:
        raise HTTPException(status_code=503, detail="Forecast service not ready")
    return bundle, forecasts_df, feeders_df


def _is_stale(as_of: pd.Timestamp | None, clean_load_df: pd.DataFrame | None) -> bool:
    if as_of is None or clean_load_df is None or clean_load_df.empty:
        return False
    latest_actual = pd.to_datetime(clean_load_df["ts_start"], utc=True).max()
    # Stale if latest actual is older than STALE_AFTER_HOURS behind as_of - 1h
    return (as_of - pd.Timedelta(hours=1) - latest_actual) > pd.Timedelta(
        hours=config.STALE_AFTER_HOURS
    )


@router.get("/summary", response_model=ForecastSummaryOut)
def get_forecast_summary(
    request: Request,
    _user: dict = Depends(require_role("operator", "planner")),
) -> ForecastSummaryOut:
    """Return tomorrow's peak kW, peak timestamp, and total energy (kWh) per feeder."""
    bundle, forecasts_df, feeders_df = _get_state_or_503(request)
    model_version = bundle["info"]["model_version"]
    as_of: pd.Timestamp | None = getattr(request.app.state, "as_of", None)
    clean_load_df = getattr(request.app.state, "clean_load_df", None)

    df = forecasts_df[forecasts_df["model_version"] == model_version].copy()
    if as_of is not None:
        window_end = as_of + pd.Timedelta(hours=config.HORIZON_HOURS)
        sub = df[(df["target_ts"] >= as_of) & (df["target_ts"] < window_end)]
        if not sub.empty:
            df = sub

    rated_map = feeders_df.set_index("feeder_id")["rated_kw"].to_dict()
    items: list[ForecastSummaryItem] = []
    for fid in sorted(feeders_df["feeder_id"].unique()):
        fg = df[df["feeder_id"] == fid].sort_values("target_ts")
        if fg.empty:
            continue
        peak_row = fg.loc[fg["predicted_kw"].idxmax()]
        peak_kw = float(peak_row["predicted_kw"])
        rated_kw = float(rated_map[fid]) if fid in rated_map and pd.notna(rated_map[fid]) else None
        util = round((peak_kw / rated_kw) * 100.0, 2) if rated_kw and rated_kw > 0 else None
        items.append(
            ForecastSummaryItem(
                feeder_id=fid,
                peak_kw=round(peak_kw, 4),
                peak_ts=peak_row["target_ts"].to_pydatetime(),
                energy_kwh=round(float(fg["predicted_kw"].sum()), 4),
                rated_kw=rated_kw,
                peak_utilization_pct=util,
            )
        )

    return ForecastSummaryOut(
        items=items,
        model_version=model_version,
        as_of=as_of.to_pydatetime() if as_of is not None else None,
        is_stale=_is_stale(as_of, clean_load_df),
    )


@router.get("/{feeder_id}", response_model=ForecastOut)
def get_feeder_forecast(
    request: Request,
    feeder_id: Annotated[str, Path(pattern=r"^F\d{2}$")],
    horizon: Annotated[int, Query(ge=1, le=168)] = 24,
    history_window: Annotated[str | None, Query(pattern=r"^(7d|14d|30d|90d|all)$")] = None,
    _user: dict = Depends(require_role("operator", "planner")),
) -> ForecastOut:
    """Return hourly demand forecast for one feeder (plain def for sync/CPU work)."""
    bundle, forecasts_df, feeders_df = _get_state_or_503(request)
    fid = feeder_id.upper()
    if fid not in set(feeders_df["feeder_id"]):
        raise HTTPException(status_code=404, detail=f"Unknown feeder: {fid}")

    model_version = bundle["info"]["model_version"]
    as_of: pd.Timestamp | None = getattr(request.app.state, "as_of", None)
    clean_load_df = getattr(request.app.state, "clean_load_df", None)

    fg = forecasts_df[
        (forecasts_df["feeder_id"] == fid) & (forecasts_df["model_version"] == model_version)
    ].sort_values("target_ts")

    if as_of is not None:
        future_fg = fg[fg["target_ts"] >= as_of]
        if not future_fg.empty:
            fg = future_fg

    if fg.empty:
        raise HTTPException(status_code=404, detail=f"No persisted forecast for feeder {fid}")

    fg_slice = fg.iloc[:horizon]
    points: list[HourPoint] = []
    for _, row in fg_slice.iterrows():
        ts = row["target_ts"]
        p10 = float(row["p10_kw"]) if "p10_kw" in row and pd.notna(row["p10_kw"]) else None
        p90 = float(row["p90_kw"]) if "p90_kw" in row and pd.notna(row["p90_kw"]) else None
        points.append(
            HourPoint(
                target_ts=ts.to_pydatetime(),
                predicted_kw=round(float(row["predicted_kw"]), 4),
                p10_kw=round(p10, 4) if p10 is not None else None,
                p90_kw=round(p90, 4) if p90 is not None else None,
            )
        )

    # Add a matching recent history window so the chart can show observed actuals
    # beside future predictions. Explicit nulls keep missing hours as visible gaps.
    actuals: list[ActualPoint] = []
    if as_of is not None and clean_load_df is not None and not clean_load_df.empty:
        feeder_history = clean_load_df[clean_load_df["feeder_id"] == fid][["ts_start", "load_kw"]].copy()
        feeder_history["ts_start"] = pd.to_datetime(feeder_history["ts_start"], utc=True)
        if history_window is None:
            history_hours = horizon
        elif history_window == "all" and not feeder_history.empty:
            first_actual = feeder_history["ts_start"].min()
            history_hours = max(1, int((as_of - first_actual) / pd.Timedelta(hours=1)))
        elif history_window == "all":
            history_hours = 0
        else:
            history_hours = int(history_window.removesuffix("d")) * 24
        history_start = as_of - pd.Timedelta(hours=history_hours)
        history = feeder_history[
            (feeder_history["ts_start"] >= history_start)
            & (feeder_history["ts_start"] < as_of)
        ]
        values = history.set_index("ts_start")["load_kw"]
        for ts in pd.date_range(start=history_start, periods=history_hours, freq="h"):
            value = values.get(ts)
            actuals.append(
                ActualPoint(
                    target_ts=ts.to_pydatetime(),
                    actual_kw=round(float(value), 4) if value is not None and pd.notna(value) else None,
                )
            )

    return ForecastOut(
        feeder_id=fid,
        model_version=model_version,
        as_of=as_of.to_pydatetime() if as_of is not None else None,
        is_stale=_is_stale(as_of, clean_load_df),
        points=points,
        actuals=actuals,
    )


@router.get("/{feeder_id}/accuracy", response_model=AccuracyOut)
def get_feeder_accuracy(
    request: Request,
    feeder_id: Annotated[str, Path(pattern=r"^F\d{2}$")],
    window: Annotated[str, Query(pattern=r"^(7d|14d|30d|90d|all)$")] = "30d",
    _user: dict = Depends(require_role("operator", "planner")),
) -> AccuracyOut:
    """Return error metrics against actuals and baselines for a feeder."""
    bundle, _, feeders_df = _get_state_or_503(request)
    fid = feeder_id.upper()
    if fid not in set(feeders_df["feeder_id"]):
        raise HTTPException(status_code=404, detail=f"Unknown feeder: {fid}")

    model_version = bundle["info"]["model_version"]
    errors_df = getattr(request.app.state, "errors_df", None)
    eval_report = bundle.get("eval_report", {})

    # 1. Try persisted daily forecast_errors within the requested window
    wape_val: float | None = None
    rmse_val: float | None = None
    mae_val: float | None = None

    if errors_df is not None and not errors_df.empty:
        sub = errors_df[
            (errors_df["feeder_id"] == fid) & (errors_df["model_version"] == model_version)
        ].copy()
        if not sub.empty:
            if window != "all":
                days = int(window.rstrip("d"))
                max_day = pd.to_datetime(sub["day"]).max()
                cutoff = max_day - pd.Timedelta(days=days)
                sub = sub[pd.to_datetime(sub["day"]) >= cutoff]
            if not sub.empty:
                wape_val = round(float(sub["wape"].mean()), 6)
                rmse_val = round(float(sub["rmse"].mean()), 4)

    # 2. Enrich / fallback from rolling-origin evaluation report stored with the model bundle
    summary = eval_report.get("summary", {})
    last_slices = eval_report.get("last_fold_slices", {})
    arch = bundle["info"].get("architecture", "unknown")

    feeder_slice = last_slices.get(arch, {}).get("by_feeder", {}).get(fid, {})
    if wape_val is None:
        wape_val = float(feeder_slice.get("wape", summary.get(arch, {}).get("wape_mean", 0.0)))
    if rmse_val is None:
        rmse_val = float(feeder_slice.get("rmse", summary.get(arch, {}).get("rmse_mean", 0.0)))
    mae_val = float(feeder_slice.get("mae", summary.get(arch, {}).get("mae_mean", 0.0)))

    baselines: dict[str, dict[str, float]] = {}
    for b_name in ("naive_yesterday", "naive_last_week", "ridge"):
        if b_name in summary:
            baselines[b_name] = {
                "wape": float(summary[b_name].get("wape_mean", 0.0)),
                "mae": float(summary[b_name].get("mae_mean", 0.0)),
                "rmse": float(summary[b_name].get("rmse_mean", 0.0)),
            }

    slices_out: dict[str, dict[str, float]] = {}
    day_slices = last_slices.get(arch, {}).get("by_day_type", {})
    if day_slices:
        for k, v in day_slices.items():
            slices_out[k] = {"wape": float(v.get("wape", 0.0)), "mae": float(v.get("mae", 0.0))}

    return AccuracyOut(
        feeder_id=fid,
        window=window,
        wape=round(wape_val, 6),
        rmse=round(rmse_val, 4),
        mae=round(mae_val, 4),
        baselines=baselines,
        slices=slices_out or None,
        model_version=model_version,
    )
