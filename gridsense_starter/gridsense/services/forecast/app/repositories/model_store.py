"""Versioned model artifact persistence (Colab-portable CPU bundles + champion pointer)."""
import json
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from app.core import config


def champion_version() -> str:
    """Read active champion model version from champion.txt."""
    path = config.MODEL_DIR / "champion.txt"
    if not path.exists():
        raise FileNotFoundError(
            f"No champion forecast model found at {path}. Train and promote a model first."
        )
    return path.read_text(encoding="utf-8").strip()


def set_champion(version: str) -> None:
    """Explicitly move champion.txt pointer (used by gate or manual rollback)."""
    folder = config.MODEL_DIR / version
    if not folder.exists():
        raise FileNotFoundError(f"Cannot promote unknown model version: {version}")
    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    (config.MODEL_DIR / "champion.txt").write_text(version, encoding="utf-8")


def save_bundle(
    version: str,
    model: Any,
    architecture: str,
    scaler_state: dict[str, Any],
    info: dict[str, Any],
    eval_report: dict[str, Any] | None = None,
    make_champion: bool = False,
) -> Path:
    """Save a portable model bundle (PyTorch CPU state_dict or sklearn joblib) + metadata."""
    folder = config.MODEL_DIR / version
    folder.mkdir(parents=True, exist_ok=True)

    is_torch = hasattr(model, "state_dict") and hasattr(model, "config_dict")
    if is_torch:
        import torch

        cpu_state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
        torch.save({"state_dict": cpu_state, "model_config": model.config_dict()}, folder / "weights.pt")
        artifact_kind = "pytorch"
    else:
        joblib.dump(model, folder / "model.joblib")
        artifact_kind = "sklearn"

    (folder / "scaler.json").write_text(json.dumps(scaler_state, indent=2), encoding="utf-8")

    meta = {
        "model_version": version,
        "architecture": architecture,
        "artifact_kind": artifact_kind,
        "saved_at": pd.Timestamp.now(tz="UTC").isoformat(),
        **info,
    }
    (folder / "model_info.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")

    if eval_report is not None:
        (folder / "eval_report.json").write_text(
            json.dumps(eval_report, indent=2, default=str), encoding="utf-8"
        )

    if make_champion:
        set_champion(version)
    return folder


def load_bundle(version: str | None = None) -> dict[str, Any]:
    """Load a versioned model bundle (defaults to champion) onto CPU."""
    ver = version or champion_version()
    folder = config.MODEL_DIR / ver
    if not folder.exists():
        raise FileNotFoundError(f"Model bundle folder not found: {folder}")

    info = json.loads((folder / "model_info.json").read_text(encoding="utf-8"))
    scaler_state = json.loads((folder / "scaler.json").read_text(encoding="utf-8"))
    eval_path = folder / "eval_report.json"
    eval_report = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else {}

    artifact_kind = info.get("artifact_kind", "sklearn")
    if artifact_kind == "pytorch":
        import torch
        from app.services.models_dl import build_dl_model

        ckpt = torch.load(folder / "weights.pt", map_location="cpu", weights_only=False)
        model = build_dl_model(ckpt["model_config"])
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
    else:
        model = joblib.load(folder / "model.joblib")

    return {
        "model": model,
        "scaler_state": scaler_state,
        "info": info,
        "eval_report": eval_report,
    }


def log_bundle_to_mlflow(
    version: str,
    info: dict[str, Any],
    metrics: dict[str, float],
    bundle_dir: Path,
    experiment_name: str = "gridsense-forecast",
    registered_model_name: str = "gridsense-forecast",
) -> str | None:
    """Log run params, metrics, artifacts, and register as a challenger in MLflow Model Registry."""
    if not config.MLFLOW_TRACKING_URI:
        return None
    try:
        import mlflow
        from mlflow.tracking import MlflowClient
    except ImportError:
        return None

    mlflow.set_tracking_uri(config.MLFLOW_TRACKING_URI)
    mlflow.set_experiment(experiment_name)
    with mlflow.start_run(run_name=version) as run:
        flat_params = {
            k: str(v) for k, v in info.items() if isinstance(v, (str, int, float, bool))
        }
        mlflow.log_params(flat_params)
        clean_metrics = {k: float(v) for k, v in metrics.items() if pd.notna(v)}
        mlflow.log_metrics(clean_metrics)
        mlflow.log_artifacts(str(bundle_dir), artifact_path="bundle")
        try:
            mv = mlflow.register_model(f"runs:/{run.info.run_id}/bundle", registered_model_name)
            MlflowClient().set_registered_model_alias(registered_model_name, "challenger", mv.version)
        except Exception:
            # Tracking server may run without a model registry backend in minimal local setups.
            pass
        return run.info.run_id


def set_mlflow_alias(
    model_version: str,
    alias: str = "champion",
    registered_model_name: str = "gridsense-forecast",
) -> bool:
    """Explicitly move an MLflow Model Registry alias (used by gated promotion or rollback)."""
    if not config.MLFLOW_TRACKING_URI:
        return False
    try:
        import mlflow
        from mlflow.tracking import MlflowClient

        mlflow.set_tracking_uri(config.MLFLOW_TRACKING_URI)
        MlflowClient().set_registered_model_alias(registered_model_name, alias, str(model_version))
        return True
    except Exception:
        return False
