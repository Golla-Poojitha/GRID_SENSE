"""Train-only normalization and leakage-proof sliding-window dataset builders."""
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from app.core import config
from app.services.features import add_ist_calendar_features

PAST_FEATURE_NAMES = [
    "load_scaled",
    "load_diff_24h",
    "temp_scaled",
    "temp_sq_scaled",
    "humidity_scaled",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "month_sin",
    "month_cos",
    "is_weekend",
    "is_holiday",
    "is_outage",
    "is_estimated",
]

FUTURE_BASE_FEATURE_NAMES = [
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "month_sin",
    "month_cos",
    "is_weekend",
    "is_holiday",
    "is_planned_outage",
]

FUTURE_WEATHER_FEATURE_NAMES = [
    "temp_scaled",
    "temp_sq_scaled",
    "humidity_scaled",
]


def future_feature_names(weather_mode: str = "none") -> list[str]:
    if weather_mode == "oracle":
        return FUTURE_BASE_FEATURE_NAMES + FUTURE_WEATHER_FEATURE_NAMES
    if weather_mode == "none":
        return list(FUTURE_BASE_FEATURE_NAMES)
    raise ValueError(f"Unsupported weather_mode={weather_mode!r}; use 'none' or 'oracle'")


@dataclass
class FeederScaler:
    """Strictly train-fitted per-feeder target scaler and global exogenous scalers."""

    feeder_to_idx: dict[str, int]
    feeder_mean: dict[str, float]
    feeder_std: dict[str, float]
    temp_mean: float
    temp_std: float
    humidity_mean: float
    humidity_std: float
    rated_mean: float
    rated_std: float

    @classmethod
    def fit(cls, train_panel: pd.DataFrame) -> "FeederScaler":
        """Fit statistics strictly on training rows (never validation or test)."""
        feeders = sorted(train_panel["feeder_id"].unique())
        feeder_to_idx = {fid: i for i, fid in enumerate(feeders)}

        feeder_mean: dict[str, float] = {}
        feeder_std: dict[str, float] = {}
        for fid in feeders:
            sub = train_panel[(train_panel["feeder_id"] == fid) & train_panel["load_kw"].notna()]
            # Exclude 0 kW outage hours from scale estimation so outages don't skew normal std
            non_outage = sub.loc[sub["load_kw"] > 0, "load_kw"]
            vals = non_outage if len(non_outage) >= 24 else sub["load_kw"]
            mu = float(vals.mean()) if len(vals) > 0 else 0.0
            sd = float(vals.std(ddof=0)) if len(vals) > 0 else 1.0
            feeder_mean[fid] = mu
            feeder_std[fid] = max(sd, 1.0)

        t_vals = train_panel["temp_ctx"].dropna()
        h_vals = train_panel["humidity_ctx"].dropna()
        r_vals = train_panel.drop_duplicates("feeder_id")["rated_kw"].astype(float)

        return cls(
            feeder_to_idx=feeder_to_idx,
            feeder_mean=feeder_mean,
            feeder_std=feeder_std,
            temp_mean=float(t_vals.mean()) if len(t_vals) else 25.0,
            temp_std=max(float(t_vals.std(ddof=0)) if len(t_vals) else 5.0, 1e-3),
            humidity_mean=float(h_vals.mean()) if len(h_vals) else 60.0,
            humidity_std=max(float(h_vals.std(ddof=0)) if len(h_vals) else 15.0, 1e-3),
            rated_mean=float(np.log1p(r_vals).mean()) if len(r_vals) else 4.5,
            rated_std=max(float(np.log1p(r_vals).std(ddof=0)) if len(r_vals) else 0.5, 1e-3),
        )

    def transform_panel(self, panel: pd.DataFrame) -> pd.DataFrame:
        """Apply frozen training statistics to any panel slice."""
        out = panel.copy()
        means = out["feeder_id"].map(self.feeder_mean).astype(np.float32)
        stds = out["feeder_id"].map(self.feeder_std).astype(np.float32)

        out["load_scaled"] = ((out["load_ctx"] - means) / stds).astype(np.float32)
        out["target_scaled"] = ((out["load_kw"] - means) / stds).astype(np.float32)
        out["temp_scaled"] = ((out["temp_ctx"] - self.temp_mean) / self.temp_std).astype(np.float32)
        out["temp_sq_scaled"] = (out["temp_scaled"] ** 2).astype(np.float32)
        out["humidity_scaled"] = (
            (out["humidity_ctx"] - self.humidity_mean) / self.humidity_std
        ).astype(np.float32)
        out["rated_scaled"] = (
            (np.log1p(out["rated_kw"].astype(float)) - self.rated_mean) / self.rated_std
        ).astype(np.float32)
        return out

    def inverse_load(self, feeder_ids: np.ndarray, scaled_pred: np.ndarray) -> np.ndarray:
        """Convert normalized predictions back to physical kW (non-negative)."""
        means = np.array([self.feeder_mean[str(fid)] for fid in feeder_ids], dtype=np.float32)
        stds = np.array([self.feeder_std[str(fid)] for fid in feeder_ids], dtype=np.float32)
        if scaled_pred.ndim == 2:
            means = means[:, None]
            stds = stds[:, None]
        elif scaled_pred.ndim == 3:
            means = means[:, None, None]
            stds = stds[:, None, None]
        return np.maximum(0.0, scaled_pred * stds + means)

    def to_dict(self) -> dict[str, Any]:
        return {
            "feeder_to_idx": self.feeder_to_idx,
            "feeder_mean": self.feeder_mean,
            "feeder_std": self.feeder_std,
            "temp_mean": self.temp_mean,
            "temp_std": self.temp_std,
            "humidity_mean": self.humidity_mean,
            "humidity_std": self.humidity_std,
            "rated_mean": self.rated_mean,
            "rated_std": self.rated_std,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FeederScaler":
        return cls(**data)


def build_supervised_windows(
    scaled_panel: pd.DataFrame,
    scaler: FeederScaler,
    context_hours: int = config.CONTEXT_HOURS,
    horizon_hours: int = config.HORIZON_HOURS,
    weather_mode: str = "none",
    min_target_valid: int = 24,
    stride: int = 1,
    min_origin_ts: pd.Timestamp | None = None,
    max_origin_ts: pd.Timestamp | None = None,
) -> dict[str, Any]:
    """Slice contiguous per-feeder series into non-leaking (X_past, X_future) -> Y windows.

    Never crosses feeder boundaries and skips windows touching long (>2h) gaps in context.
    """
    fut_cols = future_feature_names(weather_mode)
    x_past_list: list[np.ndarray] = []
    x_fut_list: list[np.ndarray] = []
    y_norm_list: list[np.ndarray] = []
    y_raw_list: list[np.ndarray] = []
    y_mask_list: list[np.ndarray] = []
    feeder_idx_list: list[int] = []
    static_list: list[np.ndarray] = []
    meta_rows: list[dict[str, Any]] = []

    for fid, grp in scaled_panel.groupby("feeder_id", sort=True):
        if fid not in scaler.feeder_to_idx:
            continue
        g = grp.sort_values("ts_start").reset_index(drop=True)
        n = len(g)
        if n < context_hours + horizon_hours:
            continue

        # Compute diff_24h causally inside each feeder before slicing PAST_FEATURE_NAMES
        load_s = g["load_scaled"].to_numpy(dtype=np.float32)
        diff_24 = np.zeros_like(load_s)
        diff_24[24:] = load_s[24:] - load_s[:-24]
        g["load_diff_24h"] = diff_24

        ts_arr = g["ts_start"].to_numpy()
        past_arr = g[PAST_FEATURE_NAMES].to_numpy(dtype=np.float32)
        fut_arr = g[fut_cols].to_numpy(dtype=np.float32)
        y_norm_arr = g["target_scaled"].to_numpy(dtype=np.float32)
        y_raw_arr = g["load_kw"].to_numpy(dtype=np.float32)
        rated_val = float(g["rated_scaled"].iloc[0])
        f_idx = scaler.feeder_to_idx[fid]

        # origin idx is the last observed context index t; targets are idx+1 .. idx+horizon_hours
        for idx in range(context_hours - 1, n - horizon_hours, stride):
            origin_ts = pd.Timestamp(ts_arr[idx])
            if origin_ts.tzinfo is None:
                origin_ts = origin_ts.tz_localize("UTC")
            if min_origin_ts is not None and origin_ts < min_origin_ts:
                continue
            if max_origin_ts is not None and origin_ts > max_origin_ts:
                continue

            c_start = idx - context_hours + 1
            c_end = idx + 1
            t_start = idx + 1
            t_end = idx + 1 + horizon_hours

            ctx = past_arr[c_start:c_end]
            fut = fut_arr[t_start:t_end]
            # Reject window if any context or future input contains NaN (long gap >2h)
            if np.isnan(ctx).any() or np.isnan(fut).any():
                continue

            y_raw_win = y_raw_arr[t_start:t_end]
            valid_mask = ~np.isnan(y_raw_win)
            if int(valid_mask.sum()) < min_target_valid:
                continue

            y_norm_win = np.where(valid_mask, y_norm_arr[t_start:t_end], 0.0).astype(np.float32)
            x_past_list.append(ctx)
            x_fut_list.append(fut)
            y_norm_list.append(y_norm_win)
            y_raw_list.append(y_raw_win)
            y_mask_list.append(valid_mask.astype(np.float32))
            feeder_idx_list.append(f_idx)
            static_list.append(np.array([rated_val], dtype=np.float32))
            meta_rows.append(
                {
                    "feeder_id": fid,
                    "origin_ts": origin_ts,
                    "first_target_ts": pd.Timestamp(ts_arr[t_start]),
                }
            )

    if not meta_rows:
        return {
            "X_past": np.empty((0, context_hours, len(PAST_FEATURE_NAMES)), dtype=np.float32),
            "X_future": np.empty((0, horizon_hours, len(fut_cols)), dtype=np.float32),
            "y_norm": np.empty((0, horizon_hours), dtype=np.float32),
            "y_raw": np.empty((0, horizon_hours), dtype=np.float32),
            "y_mask": np.empty((0, horizon_hours), dtype=np.float32),
            "feeder_idx": np.empty((0,), dtype=np.int64),
            "static_feats": np.empty((0, 1), dtype=np.float32),
            "meta": pd.DataFrame(columns=["feeder_id", "origin_ts", "first_target_ts"]),
        }

    return {
        "X_past": np.stack(x_past_list, axis=0),
        "X_future": np.stack(x_fut_list, axis=0),
        "y_norm": np.stack(y_norm_list, axis=0),
        "y_raw": np.stack(y_raw_list, axis=0),
        "y_mask": np.stack(y_mask_list, axis=0),
        "feeder_idx": np.array(feeder_idx_list, dtype=np.int64),
        "static_feats": np.stack(static_list, axis=0),
        "meta": pd.DataFrame(meta_rows),
    }


def build_inference_inputs(
    panel: pd.DataFrame,
    scaler: FeederScaler,
    as_of: pd.Timestamp,
    holidays: pd.DataFrame | None = None,
    outage_events: pd.DataFrame | None = None,
    context_hours: int = config.CONTEXT_HOURS,
    horizon_hours: int = config.HORIZON_HOURS,
    weather_mode: str = "none",
) -> dict[str, Any]:
    """Build single-origin inference tensors for all feeders starting at `as_of`."""
    if weather_mode != "none":
        raise ValueError("Serving inference only supports causal weather_mode='none'")

    as_of_utc = pd.Timestamp(as_of)
    as_of_utc = as_of_utc.tz_localize("UTC") if as_of_utc.tzinfo is None else as_of_utc.tz_convert("UTC")

    scaled = scaler.transform_panel(panel)
    future_ts = pd.date_range(as_of_utc, periods=horizon_hours, freq="h", tz="UTC")
    fut_base = add_ist_calendar_features(pd.DataFrame({"ts_start": future_ts}), holidays=holidays)

    x_past_list, x_fut_list, feeder_idx_list, static_list, feeder_ids = [], [], [], [], []
    # Also retain recent context raw load for naive baselines / Ridge lags
    recent_loads: dict[str, pd.Series] = {}

    for fid in sorted(scaler.feeder_to_idx.keys()):
        g = scaled[(scaled["feeder_id"] == fid) & (scaled["ts_start"] < as_of_utc)].sort_values("ts_start")
        if len(g) < context_hours:
            continue
        ctx_df = g.iloc[-context_hours:].copy()

        # Compute causal diff_24h
        load_s = ctx_df["load_scaled"].to_numpy(dtype=np.float32)
        diff_24 = np.zeros_like(load_s)
        diff_24[24:] = load_s[24:] - load_s[:-24]
        ctx_df["load_diff_24h"] = diff_24

        past_arr = ctx_df[PAST_FEATURE_NAMES].to_numpy(dtype=np.float32)
        # Fallback within-window ffill/bfill only if context starts inside a rare gap
        if np.isnan(past_arr).any():
            past_arr = pd.DataFrame(past_arr).ffill().bfill().fillna(0.0).to_numpy(dtype=np.float32)

        fut_df = fut_base.copy()
        is_planned = np.zeros(horizon_hours, dtype=np.float32)
        if outage_events is not None and not outage_events.empty:
            f_out = outage_events[
                (outage_events["feeder_id"] == fid) & (outage_events["planned"].fillna(False))
            ]
            for _, o in f_out.iterrows():
                start_o = pd.Timestamp(o["start_ts"]).tz_convert("UTC")
                end_o = pd.Timestamp(o["end_ts"]).tz_convert("UTC") if pd.notna(o["end_ts"]) else future_ts[-1]
                mask = (fut_df["ts_start"] >= start_o) & (fut_df["ts_start"] <= end_o)
                is_planned[mask.to_numpy()] = 1.0
        fut_df["is_planned_outage"] = is_planned

        x_past_list.append(past_arr)
        x_fut_list.append(fut_df[FUTURE_BASE_FEATURE_NAMES].to_numpy(dtype=np.float32))
        feeder_idx_list.append(scaler.feeder_to_idx[fid])
        static_list.append(np.array([float(ctx_df["rated_scaled"].iloc[0])], dtype=np.float32))
        feeder_ids.append(fid)
        recent_loads[fid] = ctx_df.set_index("ts_start")["load_ctx"]

    return {
        "feeder_ids": feeder_ids,
        "target_ts": future_ts,
        "X_past": np.stack(x_past_list, axis=0) if x_past_list else np.empty((0, context_hours, len(PAST_FEATURE_NAMES)), dtype=np.float32),
        "X_future": np.stack(x_fut_list, axis=0) if x_fut_list else np.empty((0, horizon_hours, len(FUTURE_BASE_FEATURE_NAMES)), dtype=np.float32),
        "feeder_idx": np.array(feeder_idx_list, dtype=np.int64),
        "static_feats": np.stack(static_list, axis=0) if static_list else np.empty((0, 1), dtype=np.float32),
        "recent_loads": recent_loads,
    }
