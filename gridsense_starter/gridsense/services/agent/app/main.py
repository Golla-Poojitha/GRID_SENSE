"""FastAPI app for the Operations Agent. Run: uvicorn app.main:app --port 8004"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from app.api.v1.agent import router
from app.core import config
from app.core.errors import install_error_handlers
from app.core.logging import setup_logging
from app.core.middleware import METRICS, install_middleware
from app.repositories.reference_data import load_reference_data
from app.repositories.run_store import RunStore
from app.services import priority
from app.services.agent import TriageAgent
from app.services.feeder_resolution import FeederResolver
from app.services.tools import TOOLS


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    app.state.load_error = None
    try:
        app.state.ref = load_reference_data()
        app.state.store = RunStore()
        app.state.agent = TriageAgent(app.state.ref, app.state.store, FeederResolver(app.state.ref))
    except Exception as exc:                       # keep /health alive; /ready reports the problem
        app.state.load_error = f"{type(exc).__name__}: {exc}"
    yield


app = FastAPI(title="GridSense Operations Agent API", version="1.0.0", lifespan=lifespan)
install_middleware(app)
install_error_handlers(app)
app.include_router(router)


@app.get("/health")
def health() -> dict:
    return {"status": "alive"}


@app.get("/ready")
def ready(request: Request):
    problems = []
    if request.app.state.load_error:
        problems.append(request.app.state.load_error)
    if not config.JWT_SECRET:
        problems.append("JWT_SECRET not set")
    if problems:
        return JSONResponse({"status": "not_ready", "problems": problems}, status_code=503)
    return {"status": "ready"}


@app.get("/model-info")
def model_info() -> dict:
    return {
        "model_version": config.MODEL_VERSION,
        "llm": {"mode": "groq" if config.AGENT_LLM_API_KEY else "offline_stub", "model": config.AGENT_LLM_MODEL},
        "budgets": {"max_steps": config.MAX_STEPS, "run_timeout_s": config.RUN_TIMEOUT_S,
                    "tool_timeout_s": config.TOOL_TIMEOUT_S},
        "priority_weights": {"safety": priority.W_SAFETY, "critical_facility": priority.W_CRITICAL,
                             "customers_ln": priority.W_CUSTOMERS, "outage_hour": priority.W_AGE,
                             "age_cap_h": priority.AGE_CAP_H},
        "tools": {name: {"critical": spec.critical, "description": spec.description} for name, spec in TOOLS.items()},
    }


@app.get("/metrics", response_class=PlainTextResponse)
def metrics() -> str:
    return "\n".join(f"{k} {v}" for k, v in sorted(METRICS.items())) + "\n"
