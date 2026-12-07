"""Centralized configuration for the GridSense Forecast Service.

All settings can be overridden via environment variables (for Docker/CI/Colab).
"""
import os
from pathlib import Path
from dotenv import load_dotenv

_HERE = Path(__file__).resolve()
# Locally: gridsense/services/forecast/app/core/config.py -> repo root is 4 levels up.
# In Docker: /app/app/core/config.py -> use /app (2 levels up) and rely on env vars.
REPO_DIR = _HERE.parents[4] if len(_HERE.parents) > 4 else _HERE.parents[2]

load_dotenv(REPO_DIR / ".env")

# ---------------------------------------------------------------- paths
DATA_RAW = Path(os.getenv("DATA_RAW", REPO_DIR / "data" / "raw"))
CLEAN_DIR = Path(os.getenv("CLEAN_DIR", REPO_DIR / "clean"))
MODEL_DIR = Path(os.getenv("MODEL_DIR", REPO_DIR / "services" / "forecast" / "models"))

# ---------------------------------------------------------------- time & demo clock
LOCAL_TZ = "Asia/Kolkata"
# Optional ISO-8601 UTC override; if empty, inferred from latest clean_load ts_start + 1h.
DEMO_AS_OF = os.getenv("DEMO_AS_OF", "")
STALE_AFTER_HOURS = int(os.getenv("STALE_AFTER_HOURS", "24"))

# ---------------------------------------------------------------- windowing & training
CONTEXT_HOURS = int(os.getenv("CONTEXT_HOURS", "168"))   # 7 days lookback
HORIZON_HOURS = int(os.getenv("HORIZON_HOURS", "24"))    # next 24h forecast
MAX_FILL_HOURS = int(os.getenv("MAX_FILL_HOURS", "2"))   # causal 1-2h gap fill only
MAX_MISSING_IN_CONTEXT = int(os.getenv("MAX_MISSING_IN_CONTEXT", "6"))
RANDOM_SEED = int(os.getenv("RANDOM_SEED", "42"))

# ---------------------------------------------------------------- serving & auth
JWT_SECRET = os.getenv("JWT_SECRET", "")
MODEL_VERSION = os.getenv("MODEL_VERSION", "forecast-v0.1")
DATABASE_URL = os.getenv("DATABASE_URL", "")
MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "")

# ---------------------------------------------------------------- model gate & drift
DRIFT_PSI_THRESHOLD = float(os.getenv("DRIFT_PSI_THRESHOLD", "0.25"))
RETRAIN_WAPE_MULTIPLIER = float(os.getenv("RETRAIN_WAPE_MULTIPLIER", "1.25"))
GATE_MIN_REL_IMPROVEMENT = float(os.getenv("GATE_MIN_REL_IMPROVEMENT", "0.03"))
