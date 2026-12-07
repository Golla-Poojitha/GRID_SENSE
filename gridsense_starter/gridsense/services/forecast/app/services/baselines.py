"""Naive baselines and regularized Ridge regression forecaster (zero FastAPI imports)."""
from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.linear_model import Ridge

from app.services.windows import FUTURE_BASE_FEATURE_NAMES, PAST_FEATURE_NAMES, FeederScaler


def predict_same_hour_yesterday(X_past: np.ndarray, scaler: FeederScaler, feeder_ids: np.ndarray) -> np.ndarray:
    """Predict t+h using observed/causal load at t+h-24 (last 24h of X_past)."""
    load_idx = PAST_FEATURE_NAMES.index("load_scaled")
    # X_past[:, -24:, load_idx] corresponds to t-23 .. t, i.e. 24h before t+1 .. t+24
    scaled_pred = X_past[:, -24:, load_idx]
    return scaler.inverse_load(feeder_ids, scaled_pred)


def predict_same_hour_last_week(X_past: np.ndarray, scaler: FeederScaler, feeder_ids: np.ndarray) -> np.ndarray:
    """Predict t+h using observed/causal load at t+h-168 (first 24h of 168h X_past)."""
    if X_past.shape[1] < 168:
        raise ValueError("Same-hour-last-week baseline requires context_hours >= 168")
    load_idx = PAST_FEATURE_NAMES.index("load_scaled")
    # X_past[:, 0:24, load_idx] corresponds to t-167 .. t-144, i.e. 168h before t+1 .. t+24
    scaled_pred = X_past[:, :24, load_idx]
    return scaler.inverse_load(feeder_ids, scaled_pred)


def build_ridge_features(
    X_past: np.ndarray,
    X_future: np.ndarray,
    feeder_idx: np.ndarray,
    static_feats: np.ndarray,
    num_feeders: int,
) -> np.ndarray:
    """Extract lag, rolling, weather, feeder, and future calendar features for Ridge."""
    n, ctx_len, _ = X_past.shape
    load_idx = PAST_FEATURE_NAMES.index("load_scaled")
    temp_idx = PAST_FEATURE_NAMES.index("temp_scaled")
    temp_sq_idx = PAST_FEATURE_NAMES.index("temp_sq_scaled")
    hum_idx = PAST_FEATURE_NAMES.index("humidity_scaled")
    outage_idx = PAST_FEATURE_NAMES.index("is_outage")

    load_seq = X_past[:, :, load_idx]  # [N, L]
    # Recent lags + yesterday profile (last 24h) + last-week profile (first 24h if L>=168)
    last_24 = load_seq[:, -24:]
    first_24 = load_seq[:, :24] if ctx_len >= 168 else last_24
    lag_48 = load_seq[:, -48:-24] if ctx_len >= 48 else last_24

    rolling_stats = np.stack(
        [
            load_seq[:, -24:].mean(axis=1),
            load_seq[:, -24:].std(axis=1),
            load_seq.mean(axis=1),
            load_seq.std(axis=1),
            load_seq[:, -1],
            X_past[:, -1, temp_idx],
            X_past[:, -1, temp_sq_idx],
            X_past[:, -1, hum_idx],
            X_past[:, -24:, temp_idx].mean(axis=1),
            X_past[:, -1, outage_idx],
        ],
        axis=1,
    )

    # Future calendar & planned outage flags across the 24h horizon
    hol_idx = FUTURE_BASE_FEATURE_NAMES.index("is_holiday")
    wknd_idx = FUTURE_BASE_FEATURE_NAMES.index("is_weekend")
    plan_idx = FUTURE_BASE_FEATURE_NAMES.index("is_planned_outage")
    hr_sin_idx = FUTURE_BASE_FEATURE_NAMES.index("hour_sin")
    hr_cos_idx = FUTURE_BASE_FEATURE_NAMES.index("hour_cos")
    dow_sin_idx = FUTURE_BASE_FEATURE_NAMES.index("dow_sin")
    dow_cos_idx = FUTURE_BASE_FEATURE_NAMES.index("dow_cos")

    fut_feats = np.concatenate(
        [
            X_future[:, 0, [hr_sin_idx, hr_cos_idx, dow_sin_idx, dow_cos_idx]],
            X_future[:, :, hol_idx],
            X_future[:, :, wknd_idx],
            X_future[:, :, plan_idx],
        ],
        axis=1,
    )

    feeder_onehot = np.eye(num_feeders, dtype=np.float32)[feeder_idx]

    return np.concatenate(
        [last_24, lag_48, first_24, rolling_stats, fut_feats, feeder_onehot, static_feats],
        axis=1,
    ).astype(np.float32)


@dataclass
class RidgeForecaster:
    """Multi-output regularized Ridge baseline operating in normalized feeder space."""

    alpha: float = 50.0
    num_feeders: int = 12

    def __post_init__(self) -> None:
        self.model = Ridge(alpha=self.alpha, random_state=42)

    def fit(
        self,
        X_past: np.ndarray,
        X_future: np.ndarray,
        feeder_idx: np.ndarray,
        static_feats: np.ndarray,
        y_norm: np.ndarray,
        y_mask: np.ndarray | None = None,
    ) -> "RidgeForecaster":
        X_tab = build_ridge_features(X_past, X_future, feeder_idx, static_feats, self.num_feeders)
        if y_mask is not None:
            # Keep only rows with complete valid targets for clean multi-output fit
            complete = y_mask.mean(axis=1) >= 0.999
            if complete.sum() > 0:
                X_tab = X_tab[complete]
                y_norm = y_norm[complete]
        self.model.fit(X_tab, y_norm)
        return self

    def predict_norm(
        self,
        X_past: np.ndarray,
        X_future: np.ndarray,
        feeder_idx: np.ndarray,
        static_feats: np.ndarray,
    ) -> np.ndarray:
        X_tab = build_ridge_features(X_past, X_future, feeder_idx, static_feats, self.num_feeders)
        return self.model.predict(X_tab).astype(np.float32)

    def predict_kw(
        self,
        X_past: np.ndarray,
        X_future: np.ndarray,
        feeder_idx: np.ndarray,
        static_feats: np.ndarray,
        scaler: FeederScaler,
        feeder_ids: np.ndarray,
    ) -> np.ndarray:
        pred_norm = self.predict_norm(X_past, X_future, feeder_idx, static_feats)
        return scaler.inverse_load(feeder_ids, pred_norm)

    def config_dict(self) -> dict[str, Any]:
        return {"architecture": "ridge", "alpha": self.alpha, "num_feeders": self.num_feeders}
