"""Metrics, slice error analysis, and expanding-window rolling-origin evaluation."""
from typing import Any

import numpy as np
import pandas as pd


def compute_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_mask: np.ndarray | None = None,
) -> dict[str, float]:
    """Compute WAPE, MAE, and RMSE over valid (non-missing) entries."""
    if y_mask is not None:
        valid = y_mask > 0.5
        yt = y_true[valid]
        yp = y_pred[valid]
    else:
        valid = ~np.isnan(y_true)
        yt = y_true[valid]
        yp = y_pred[valid]

    if len(yt) == 0:
        return {"wape": 0.0, "mae": 0.0, "rmse": 0.0, "n_points": 0}

    err = yp - yt
    abs_err = np.abs(err)
    denom = float(np.sum(np.abs(yt)))
    wape_val = float(np.sum(abs_err) / denom) if denom > 1e-9 else 0.0
    mae_val = float(np.mean(abs_err))
    rmse_val = float(np.sqrt(np.mean(err ** 2)))
    return {
        "wape": round(wape_val, 6),
        "mae": round(mae_val, 4),
        "rmse": round(rmse_val, 4),
        "n_points": int(len(yt)),
    }


def skill_score(mae_model: float, mae_baseline: float) -> float:
    """Skill score = 1 - MAE_model / MAE_baseline (positive = beats baseline)."""
    if mae_baseline <= 1e-9:
        return 0.0
    return round(1.0 - (mae_model / mae_baseline), 6)


def compute_slice_breakdown(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_mask: np.ndarray,
    meta: pd.DataFrame,
    panel: pd.DataFrame,
) -> dict[str, dict[str, dict[str, float]]]:
    """Break errors down by feeder, IST hour, day_type, temperature band, outage, and horizon."""
    if len(meta) == 0:
        return {}

    horizon = y_true.shape[1]
    # Build long-form target table aligned to (feeder_id, target_ts)
    rows: list[dict[str, Any]] = []
    for i, m in meta.reset_index(drop=True).iterrows():
        t0 = pd.Timestamp(m["first_target_ts"])
        if t0.tzinfo is None:
            t0 = t0.tz_localize("UTC")
        fid = m["feeder_id"]
        for h in range(horizon):
            if y_mask[i, h] < 0.5 or np.isnan(y_true[i, h]):
                continue
            rows.append(
                {
                    "feeder_id": fid,
                    "ts_start": t0 + pd.Timedelta(hours=h),
                    "horizon_h": h + 1,
                    "y_true": float(y_true[i, h]),
                    "y_pred": float(y_pred[i, h]),
                }
            )

    if not rows:
        return {}

    df = pd.DataFrame(rows)
    panel_cols = ["feeder_id", "ts_start", "hour_ist", "is_weekend", "is_holiday", "temp_ctx", "is_outage"]
    p_sub = panel[panel_cols].drop_duplicates(["feeder_id", "ts_start"])
    df = df.merge(p_sub, on=["feeder_id", "ts_start"], how="left")

    df["day_type"] = np.where(
        df["is_holiday"].fillna(0) > 0.5,
        "holiday",
        np.where(df["is_weekend"].fillna(0) > 0.5, "weekend", "weekday"),
    )
    df["temp_band"] = pd.cut(
        df["temp_ctx"],
        bins=[-100.0, 20.0, 30.0, 100.0],
        labels=["cool_lt20C", "mild_20_30C", "hot_gt30C"],
    ).astype(str)
    df["outage_slice"] = np.where(df["is_outage"].fillna(0) > 0.5, "outage_hour", "normal_hour")

    def _agg(col: str) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for key, g in df.groupby(col, sort=True):
            out[str(key)] = compute_metrics(g["y_true"].to_numpy(), g["y_pred"].to_numpy())
        return out

    return {
        "by_feeder": _agg("feeder_id"),
        "by_hour_ist": _agg("hour_ist"),
        "by_day_type": _agg("day_type"),
        "by_temp_band": _agg("temp_band"),
        "by_outage": _agg("outage_slice"),
        "by_horizon_h": _agg("horizon_h"),
    }


def default_rolling_cutoffs(panel: pd.DataFrame) -> list[pd.Timestamp]:
    """Return expanding-window test start dates covering Q4 2023 through Q3 2024."""
    candidates = [
        "2023-11-01T00:00:00Z",
        "2024-01-01T00:00:00Z",
        "2024-03-01T00:00:00Z",
        "2024-05-01T00:00:00Z",
        "2024-07-01T00:00:00Z",
        "2024-08-15T00:00:00Z",
    ]
    min_ts = panel["ts_start"].min()
    max_ts = panel["ts_start"].max()
    valid: list[pd.Timestamp] = []
    for c in candidates:
        ts = pd.Timestamp(c)
        # Need at least 90 days prior history (train+val) and 21 days test ahead
        if ts >= min_ts + pd.Timedelta(days=90) and ts + pd.Timedelta(days=21) <= max_ts:
            valid.append(ts)
    if not valid:
        span = max_ts - min_ts
        valid.append(min_ts + span * 0.75)
    return valid


def summarize_rolling_results(fold_records: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Aggregate mean and std of WAPE, MAE, RMSE across rolling-origin cut-offs."""
    if not fold_records:
        return {}
    df = pd.DataFrame(fold_records)
    summary: dict[str, dict[str, float]] = {}
    for model_name, g in df.groupby("model"):
        summary[str(model_name)] = {
            "wape_mean": round(float(g["wape"].mean()), 6),
            "wape_std": round(float(g["wape"].std(ddof=0)), 6),
            "mae_mean": round(float(g["mae"].mean()), 4),
            "mae_std": round(float(g["mae"].std(ddof=0)), 4),
            "rmse_mean": round(float(g["rmse"].mean()), 4),
            "rmse_std": round(float(g["rmse"].std(ddof=0)), 4),
            "n_folds": int(len(g)),
        }
    return summary
