"""Train and evaluate baselines and PyTorch DL models on identical rolling-origin folds.

Works identically on local CPU and Colab/Kaggle GPU (--device cuda).
Examples:
  python -m scripts.run_train --mode baselines --promote
  python -m scripts.run_train --mode all --models gru residual_skip_gru --device cuda --promote
"""
import argparse
import json
import subprocess
import time
from typing import Any

import numpy as np
import pandas as pd

from app.core import config
from app.repositories.clean_repo import CleanDataRepository, resolve_as_of
from app.repositories.model_store import log_bundle_to_mlflow, save_bundle
from app.services.baselines import (
    RidgeForecaster,
    predict_same_hour_last_week,
    predict_same_hour_yesterday,
)
from app.services.evaluation import (
    compute_metrics,
    compute_slice_breakdown,
    default_rolling_cutoffs,
    skill_score,
    summarize_rolling_results,
)
from app.services.features import build_hourly_panel
from app.services.windows import (
    FUTURE_BASE_FEATURE_NAMES,
    PAST_FEATURE_NAMES,
    FeederScaler,
    build_supervised_windows,
    future_feature_names,
)


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def _build_dl_for_name(
    name: str,
    num_feeders: int,
    future_dim: int,
    hidden_size: int,
    num_outputs: int = 1,
):
    from app.services.models_dl import GlobalRNNForecaster, TemporalConvForecaster

    past_dim = len(PAST_FEATURE_NAMES)
    if name == "gru":
        return GlobalRNNForecaster(
            past_dim=past_dim, future_dim=future_dim, num_feeders=num_feeders,
            hidden_size=hidden_size, rnn_type="gru", residual_skip=False, num_outputs=num_outputs,
        )
    if name == "lstm":
        return GlobalRNNForecaster(
            past_dim=past_dim, future_dim=future_dim, num_feeders=num_feeders,
            hidden_size=hidden_size, rnn_type="lstm", residual_skip=False, num_outputs=num_outputs,
        )
    if name == "residual_skip_gru":
        return GlobalRNNForecaster(
            past_dim=past_dim, future_dim=future_dim, num_feeders=num_feeders,
            hidden_size=hidden_size, rnn_type="gru", residual_skip=True, num_outputs=num_outputs,
        )
    if name == "tcn":
        return TemporalConvForecaster(
            past_dim=past_dim, future_dim=future_dim, num_feeders=num_feeders,
            channels=max(32, hidden_size // 2), num_outputs=num_outputs,
        )
    raise ValueError(f"Unknown DL model name: {name!r}")


def run_rolling_experiment(
    panel: pd.DataFrame,
    dl_names: list[str],
    weather_mode: str = "none",
    val_days: int = 21,
    test_days: int = 28,
    epochs: int = 25,
    hidden_size: int = 64,
    device: str = "cpu",
    stride_train: int = 1,
) -> dict[str, Any]:
    """Run expanding-window rolling-origin evaluation across baselines and DL models."""
    cutoffs = default_rolling_cutoffs(panel)
    fold_records: list[dict[str, Any]] = []
    last_fold_slices: dict[str, Any] = {}

    for fold_idx, test_start in enumerate(cutoffs):
        val_start = test_start - pd.Timedelta(days=val_days)
        test_end = test_start + pd.Timedelta(days=test_days)

        # Fit scaler strictly on training rows (ts_start < val_start)
        train_raw = panel[panel["ts_start"] < val_start]
        scaler = FeederScaler.fit(train_raw)
        scaled_panel = scaler.transform_panel(panel[panel["ts_start"] < test_end])

        train_ds = build_supervised_windows(
            scaled_panel, scaler, weather_mode=weather_mode, stride=stride_train,
            max_origin_ts=val_start - pd.Timedelta(hours=config.HORIZON_HOURS + 1),
        )
        val_ds = build_supervised_windows(
            scaled_panel, scaler, weather_mode=weather_mode, stride=1,
            min_origin_ts=val_start,
            max_origin_ts=test_start - pd.Timedelta(hours=config.HORIZON_HOURS + 1),
        )
        test_ds = build_supervised_windows(
            scaled_panel, scaler, weather_mode=weather_mode, stride=1,
            min_origin_ts=test_start,
            max_origin_ts=test_end - pd.Timedelta(hours=config.HORIZON_HOURS + 1),
        )
        if len(test_ds["feeder_idx"]) == 0 or len(train_ds["feeder_idx"]) == 0:
            continue

        test_fids = test_ds["meta"]["feeder_id"].to_numpy()
        num_feeders = len(scaler.feeder_to_idx)

        # 1. Naive baselines
        pred_yest = predict_same_hour_yesterday(test_ds["X_past"], scaler, test_fids)
        m_yest = compute_metrics(test_ds["y_raw"], pred_yest, test_ds["y_mask"])
        fold_records.append({"fold": fold_idx, "cutoff": test_start.isoformat(), "model": "naive_yesterday", **m_yest})

        pred_week = predict_same_hour_last_week(test_ds["X_past"], scaler, test_fids)
        m_week = compute_metrics(test_ds["y_raw"], pred_week, test_ds["y_mask"])
        fold_records.append({"fold": fold_idx, "cutoff": test_start.isoformat(), "model": "naive_last_week", **m_week})

        # 2. Ridge regression baseline (fit on train + val or train only; fit on train for strict comparison)
        ridge = RidgeForecaster(alpha=50.0, num_feeders=num_feeders).fit(
            train_ds["X_past"], train_ds["X_future"], train_ds["feeder_idx"],
            train_ds["static_feats"], train_ds["y_norm"], train_ds["y_mask"],
        )
        t_r = time.perf_counter()
        pred_ridge = ridge.predict_kw(
            test_ds["X_past"], test_ds["X_future"], test_ds["feeder_idx"],
            test_ds["static_feats"], scaler, test_fids,
        )
        ridge_ms = (time.perf_counter() - t_r) * 1000.0
        m_ridge = compute_metrics(test_ds["y_raw"], pred_ridge, test_ds["y_mask"])
        fold_records.append({
            "fold": fold_idx, "cutoff": test_start.isoformat(), "model": "ridge",
            "infer_ms": round(ridge_ms, 2), **m_ridge,
        })
        last_fold_slices["ridge"] = compute_slice_breakdown(
            test_ds["y_raw"], pred_ridge, test_ds["y_mask"], test_ds["meta"], scaled_panel
        )

        # 3. Deep Learning models
        if dl_names:
            from app.services.training import predict_dl, train_dl_model

            fut_dim = len(future_feature_names(weather_mode))
            for dl_name in dl_names:
                dl_model = _build_dl_for_name(dl_name, num_feeders, fut_dim, hidden_size=hidden_size)
                dl_model, train_info = train_dl_model(
                    dl_model, train_ds, val_ds, scaler,
                    epochs=epochs, device=device, seed=config.RANDOM_SEED,
                )
                t_d = time.perf_counter()
                dl_out = predict_dl(dl_model, test_ds, scaler, device="cpu")
                dl_ms = (time.perf_counter() - t_d) * 1000.0
                m_dl = compute_metrics(test_ds["y_raw"], dl_out["pred_kw"], test_ds["y_mask"])
                fold_records.append({
                    "fold": fold_idx, "cutoff": test_start.isoformat(), "model": dl_name,
                    "infer_ms": round(dl_ms, 2), "train_s": train_info["train_seconds"], **m_dl,
                })
                last_fold_slices[dl_name] = compute_slice_breakdown(
                    test_ds["y_raw"], dl_out["pred_kw"], test_ds["y_mask"], test_ds["meta"], scaled_panel
                )

    summary = summarize_rolling_results(fold_records)
    week_mae = summary.get("naive_last_week", {}).get("mae_mean", 1.0)
    for name, stats in summary.items():
        stats["skill_vs_last_week"] = skill_score(stats["mae_mean"], week_mae)

    return {
        "weather_mode": weather_mode,
        "cutoffs": [c.isoformat() for c in cutoffs],
        "folds": fold_records,
        "summary": summary,
        "last_fold_slices": last_fold_slices,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Train & evaluate GridSense forecast models")
    parser.add_argument("--mode", choices=["baselines", "dl", "all"], default="all")
    parser.add_argument("--models", nargs="+", default=["gru", "residual_skip_gru"])
    parser.add_argument("--weather-ablation", action="store_true")
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--hidden-size", type=int, default=64)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--version", default=config.MODEL_VERSION)
    parser.add_argument("--promote", action="store_true")
    args = parser.parse_args()

    repo = CleanDataRepository()
    tables = repo.load_all()
    as_of = resolve_as_of(tables["clean_load"])
    panel = build_hourly_panel(
        feeders=tables["feeders"],
        clean_load=tables["clean_load"],
        weather=tables["weather"],
        outage_events=tables["outage_events"],
        holidays=tables["holidays"],
        end_ts=as_of - pd.Timedelta(hours=1),
    )

    dl_list = [] if args.mode == "baselines" else args.models
    report = run_rolling_experiment(
        panel=panel, dl_names=dl_list, weather_mode="none",
        epochs=args.epochs, hidden_size=args.hidden_size, device=args.device,
    )

    if args.weather_ablation and dl_list:
        report["oracle_weather_ablation"] = run_rolling_experiment(
            panel=panel, dl_names=[dl_list[0]], weather_mode="oracle",
            epochs=args.epochs, hidden_size=args.hidden_size, device=args.device,
        )["summary"]

    summary = report["summary"]
    print("\n=== Rolling-Origin Summary (weather_mode=none) ===")
    for m_name, stats in sorted(summary.items(), key=lambda kv: kv[1]["wape_mean"]):
        print(
            f"  {m_name:<20} WAPE={stats['wape_mean']:.4f}±{stats['wape_std']:.4f} "
            f"MAE={stats['mae_mean']:.2f} RMSE={stats['rmse_mean']:.2f} "
            f"Skill_vs_Week={stats['skill_vs_last_week']:+.3f}"
        )

    # Honest winner selection: DL wins only if it beats Ridge by >= GATE_MIN_REL_IMPROVEMENT
    ridge_wape = summary["ridge"]["wape_mean"]
    chosen_name = "ridge"
    best_dl_name = None
    best_dl_wape = float("inf")
    for name in dl_list:
        w = summary.get(name, {}).get("wape_mean", float("inf"))
        if w < best_dl_wape:
            best_dl_wape = w
            best_dl_name = name

    if best_dl_name is not None:
        rel_gain = (ridge_wape - best_dl_wape) / max(ridge_wape, 1e-9)
        if rel_gain >= config.GATE_MIN_REL_IMPROVEMENT:
            chosen_name = best_dl_name
            print(f"\n[Gate] DL model '{chosen_name}' beat Ridge by {rel_gain*100:.2f}% -> selected.")
        else:
            print(
                f"\n[Gate] Best DL '{best_dl_name}' gain vs Ridge is {rel_gain*100:.2f}% "
                f"(< {config.GATE_MIN_REL_IMPROVEMENT*100:.1f}% threshold) -> shipping 'ridge'."
            )

    # Final refit on all available data up to as_of (strictly train-only scaler for DL early stopping)
    if chosen_name == "ridge":
        final_scaler = FeederScaler.fit(panel)
        scaled_full = final_scaler.transform_panel(panel)
        full_ds = build_supervised_windows(scaled_full, final_scaler, weather_mode="none")
        final_model: Any = RidgeForecaster(
            alpha=50.0, num_feeders=len(final_scaler.feeder_to_idx)
        ).fit(
            full_ds["X_past"], full_ds["X_future"], full_ds["feeder_idx"],
            full_ds["static_feats"], full_ds["y_norm"], full_ds["y_mask"],
        )
    else:
        from app.services.training import train_dl_model

        val_cut = (as_of - pd.Timedelta(days=14))
        # Fit scaler strictly on training timestamps (< val_cut) so early-stopping val slice never leaks
        final_scaler = FeederScaler.fit(panel[panel["ts_start"] < val_cut])
        scaled_full = final_scaler.transform_panel(panel)
        tr_ds = build_supervised_windows(
            scaled_full, final_scaler, weather_mode="none",
            max_origin_ts=val_cut - pd.Timedelta(hours=config.HORIZON_HOURS + 1),
        )
        va_ds = build_supervised_windows(
            scaled_full, final_scaler, weather_mode="none", min_origin_ts=val_cut,
        )
        final_model = _build_dl_for_name(
            chosen_name, len(final_scaler.feeder_to_idx),
            len(FUTURE_BASE_FEATURE_NAMES), hidden_size=args.hidden_size,
        )
        final_model, _ = train_dl_model(
            final_model, tr_ds, va_ds, final_scaler, epochs=args.epochs, device=args.device,
        )

    from app.services.training import evaluate_promotion_gate

    gate_result = evaluate_promotion_gate(
        challenger_wape=float(summary[chosen_name]["wape_mean"]),
        champion_wape=float(ridge_wape),
        latency_ms=50.0,
    )
    info = {
        "architecture": chosen_name,
        "data_cutoff": as_of.isoformat(),
        "context_hours": config.CONTEXT_HOURS,
        "horizon_hours": config.HORIZON_HOURS,
        "weather_mode": "none",
        "seed": config.RANDOM_SEED,
        "git_commit": _git_sha(),
        "metrics": summary.get(chosen_name, {}),
        "gate": gate_result,
    }
    allow_promote = bool(args.promote and (chosen_name == "ridge" or gate_result["approved"]))
    bundle_dir = save_bundle(
        version=args.version,
        model=final_model,
        architecture=chosen_name,
        scaler_state=final_scaler.to_dict(),
        info=info,
        eval_report=report,
        make_champion=allow_promote,
    )
    print(f"Saved bundle to {bundle_dir} (promote={allow_promote}, gate_approved={gate_result['approved']})")

    mlflow_run = log_bundle_to_mlflow(
        version=args.version,
        info=info,
        metrics={
            "wape_mean": summary[chosen_name]["wape_mean"],
            "mae_mean": summary[chosen_name]["mae_mean"],
            "rmse_mean": summary[chosen_name]["rmse_mean"],
            "ridge_wape_mean": ridge_wape,
        },
        bundle_dir=bundle_dir,
    )
    if mlflow_run:
        print(f"Logged run to MLflow: {mlflow_run}")


if __name__ == "__main__":
    main()
