"""All settings for the anomaly service in one place.

Values can be overridden with environment variables (for Docker), e.g. INSPECTION_CAPACITY=30.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

_HERE = Path(__file__).resolve()
# On a laptop this file is gridsense/services/anomaly/app/core/config.py (repo root = 4 levels up).
# In Docker it is /app/app/core/config.py, which is not that deep: then use /app and rely on env vars.
REPO_DIR = _HERE.parents[4] if len(_HERE.parents) > 4 else _HERE.parents[2]

# Read settings from gridsense/.env (git-ignored) when running locally.
# In Docker the same names come from Compose, so nothing changes there.
load_dotenv(REPO_DIR / ".env")

# ---------------------------------------------------------------- paths
# ---------------------------------------------------------------- paths
# This file is gridsense/services/anomaly/app/core/config.py, so parents[4] is the gridsense folder.

DATA_RAW = Path(os.getenv("DATA_RAW", REPO_DIR / "data" / "raw"))          # read only, never edited
READINGS_DIR = DATA_RAW / "meter_readings"
CLEAN_DIR = Path(os.getenv("CLEAN_DIR", REPO_DIR / "clean"))              # cleaned tables (Parquet)
MODEL_DIR = Path(os.getenv("MODEL_DIR", REPO_DIR / "services" / "anomaly" / "models"))
ANOMALY_MODEL_VERSION = os.getenv("ANOMALY_MODEL_VERSION", "").strip()

# ---------------------------------------------------------------- time
LOCAL_TZ = "Asia/Kolkata"   # times without a zone in the raw files are IST

# ---------------------------------------------------------------- cleaning rules
MAX_FILL_HOURS = 2               # gaps of 1-2 hours are filled and marked is_estimated
METER_LIMIT_X_SANCTIONED = 3.0   # above 3 x sanctioned_kw in one hour = impossible
ENERGY_TO_KWH = {"kWh": 1.0, "Wh": 0.001}
INSPECTION_OUTCOMES = {"confirmed", "false_positive", "no_issue", "access_denied"}

# ---------------------------------------------------------------- model
INSPECTION_CAPACITY = int(os.getenv("INSPECTION_CAPACITY", 40))  # k: meters the crew can inspect per week
JWT_SECRET = os.getenv("JWT_SECRET")
MODEL_VERSION = os.getenv("MODEL_VERSION", "anomaly-v0.1")
RANDOM_SEED = 42                 # same input -> same model -> same ranking

# ---------------------------------------------------------------- database (used later)
DATABASE_URL = os.getenv("DATABASE_URL", "")  # empty = use Parquet files in CLEAN_DIR
FEEDER_LIMIT_X_RATED = 2.0                  # feeder load above 2 x rated_kw = impossible
POWER_TO_KW = {"kW": 1.0, "MW": 1000.0}     # MW values x 1000 -> kW
TEMP_C_MIN, TEMP_C_MAX = -10.0, 50.0        # plausible temperature range in deg C
