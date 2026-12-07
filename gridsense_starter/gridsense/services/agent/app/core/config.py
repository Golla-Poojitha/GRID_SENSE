"""All settings for the Operations Agent in one place. Every value can be overridden by an env var."""
import os
from pathlib import Path

from dotenv import load_dotenv

_HERE = Path(__file__).resolve()
# Laptop: gridsense/gridsense/services/agent/app/core/config.py (repo root = 4 levels up). Docker: /app/app/core/config.py.
REPO_DIR = _HERE.parents[4] if len(_HERE.parents) > 4 else _HERE.parents[2]
load_dotenv(REPO_DIR / ".env")

# ---------------------------------------------------------------- data (read only)
DATA_RAW = Path(os.getenv("DATA_RAW", REPO_DIR / "data" / "raw"))
LOCAL_TZ = "Asia/Kolkata"                       # naive timestamps in the raw files are IST

# ---------------------------------------------------------------- agent's own store (runs, steps, tickets, audit)
AGENT_DB_PATH = Path(os.getenv("AGENT_DB_PATH", REPO_DIR / "services" / "agent" / "agent.db"))

# ---------------------------------------------------------------- other GridSense services (tools)
ANOMALY_API_URL = os.getenv("ANOMALY_API_URL", "http://127.0.0.1:8001")
FORECAST_API_URL = os.getenv("FORECAST_API_URL", "http://127.0.0.1:8003")
KNOWLEDGE_API_URL = os.getenv("KNOWLEDGE_API_URL", "http://127.0.0.1:8002")
TOOL_TIMEOUT_S = float(os.getenv("TOOL_TIMEOUT_S", 5))       # one tool call may take at most this long

# ---------------------------------------------------------------- agent budgets
MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", 6))             # at most this many tool calls per run
RUN_TIMEOUT_S = float(os.getenv("AGENT_RUN_TIMEOUT_S", 45))   # wall-clock limit for one run
CLUSTER_MIN_COMPLAINTS = 5                                  # SOP-01 Â§4.1: 5+ complaints ...
CLUSTER_WINDOW_MIN = 20                                     # ... from one feeder area within 20 minutes

# ---------------------------------------------------------------- LLM (Groq, OpenAI-compatible). Empty key -> offline stub
AGENT_LLM_BASE_URL = os.getenv("AGENT_LLM_BASE_URL", "https://api.groq.com/openai/v1")
AGENT_LLM_API_KEY = os.getenv("AGENT_LLM_API_KEY", "")
AGENT_LLM_MODEL = os.getenv("AGENT_LLM_MODEL", "openai/gpt-oss-20b")
AGENT_LLM_TIMEOUT_S = float(os.getenv("AGENT_LLM_TIMEOUT_S", 20))

# ---------------------------------------------------------------- versions and security
MODEL_VERSION = "agent-v0.1"
JWT_SECRET = os.getenv("JWT_SECRET", "")
