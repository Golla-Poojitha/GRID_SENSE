"""Save the trained model with its version and details, and load it back.

Files written to MODEL_DIR (gridsense/services/anomaly/models/):
  <version>/supervised.joblib   the trained supervised model
  <version>/model_info.json     version, date, features, weights, training counts
  champion.txt                  the version the API should use
"""
import json

import joblib
import pandas as pd

from app.core import config


def save_model(model, info: dict, make_champion: bool = False) -> str:
    """Save one trained model under its version. Never auto-promotes unless explicitly requested."""
    folder = config.MODEL_DIR / config.MODEL_VERSION
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, folder / "supervised.joblib")
    info = {"model_version": config.MODEL_VERSION,
            "saved_at": pd.Timestamp.now(tz="UTC").isoformat(), **info}
    (folder / "model_info.json").write_text(json.dumps(info, indent=2, default=str))
    if make_champion:
        (config.MODEL_DIR / "champion.txt").write_text(config.MODEL_VERSION)
    return str(folder)


def champion_version() -> str:
    """The version currently marked as champion (the one in use)."""
    path = config.MODEL_DIR / "champion.txt"
    if not path.exists():
        raise FileNotFoundError("No champion model yet. Run: python -m app.services.scoring")
    return path.read_text().strip()


def load_champion():
    """Load the champion model and its info, e.g. once when the API starts."""
    return load_version(champion_version())


def load_version(version: str):
    """Load one explicitly selected model bundle without changing champion.txt."""
    if not version or version in {".", ".."} or "/" in version or "\\" in version:
        raise ValueError("Invalid model version")
    folder = config.MODEL_DIR / version
    model = joblib.load(folder / "supervised.joblib")
    info = json.loads((folder / "model_info.json").read_text())
    if info.get("model_version", info.get("version")) != version:
        raise ValueError(f"Model metadata does not match selected version: {version}")
    return model, info
