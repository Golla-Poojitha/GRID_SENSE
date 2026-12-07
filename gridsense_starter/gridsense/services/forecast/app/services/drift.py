"""Covariate drift (PSI / KS) and error-drift retraining trigger checks."""
from typing import Any

import numpy as np
from scipy.stats import ks_2samp

from app.core import config


def population_stability_index(
    reference: np.ndarray,
    current: np.ndarray,
    bins: int = 10,
    eps: float = 1e-6,
) -> float:
    """Compute PSI using reference-quantile bin edges (rule of thumb: >0.25 major shift)."""
    ref = reference[~np.isnan(reference)]
    cur = current[~np.isnan(current)]
    if len(ref) < bins or len(cur) == 0:
        return 0.0

    quantiles = np.linspace(0.0, 1.0, bins + 1)
    edges = np.unique(np.quantile(ref, quantiles))
    if len(edges) < 3:
        return 0.0
    edges[0] = -np.inf
    edges[-1] = np.inf

    ref_counts, _ = np.histogram(ref, bins=edges)
    cur_counts, _ = np.histogram(cur, bins=edges)

    e_pct = np.clip(ref_counts / max(len(ref), 1), eps, 1.0)
    a_pct = np.clip(cur_counts / max(len(cur), 1), eps, 1.0)
    return round(float(np.sum((a_pct - e_pct) * np.log(a_pct / e_pct))), 6)


def ks_statistic(reference: np.ndarray, current: np.ndarray) -> float:
    """Two-sample Kolmogorov-Smirnov statistic D = max |F_ref(x) - F_cur(x)|."""
    ref = reference[~np.isnan(reference)]
    cur = current[~np.isnan(current)]
    if len(ref) == 0 or len(cur) == 0:
        return 0.0
    return round(float(ks_2samp(ref, cur).statistic), 6)


def check_drift_and_retrain(
    ref_df: dict[str, np.ndarray],
    cur_df: dict[str, np.ndarray],
    recent_daily_wapes: list[float],
    baseline_val_wape: float,
) -> dict[str, Any]:
    """Evaluate covariate drift and recent error drift against retraining thresholds."""
    features: dict[str, dict[str, Any]] = {}
    max_psi = 0.0
    for name, ref_arr in ref_df.items():
        cur_arr = cur_df.get(name, np.array([]))
        psi_val = population_stability_index(ref_arr, cur_arr)
        ks_val = ks_statistic(ref_arr, cur_arr)
        status = "stable" if psi_val < 0.1 else ("moderate" if psi_val <= config.DRIFT_PSI_THRESHOLD else "major")
        features[name] = {"psi": psi_val, "ks": ks_val, "status": status}
        max_psi = max(max_psi, psi_val)

    wape_limit = baseline_val_wape * config.RETRAIN_WAPE_MULTIPLIER
    consecutive_breach = len(recent_daily_wapes) >= 3 and all(
        w > wape_limit for w in recent_daily_wapes[-3:]
    )
    retrain_recommended = consecutive_breach or (
        max_psi > config.DRIFT_PSI_THRESHOLD
        and len(recent_daily_wapes) > 0
        and recent_daily_wapes[-1] > baseline_val_wape
    )

    return {
        "features": features,
        "max_psi": max_psi,
        "recent_wape_breach": consecutive_breach,
        "retrain_recommended": bool(retrain_recommended),
    }
