"""Service health, readiness, model-info, and Prometheus metrics endpoints (no auth)."""
from fastapi import APIRouter, HTTPException, Request, Response

from app.core.logging import render_prometheus_metrics
from app.schemas.forecast import HealthOut, ModelInfoOut

router = APIRouter(tags=["service health"])


@router.get("/health", response_model=HealthOut)
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@router.get("/ready", response_model=HealthOut)
def ready(request: Request) -> dict[str, str]:
    """Readiness probe: verifies champion model bundle and persisted forecasts exist."""
    missing: list[str] = []
    if getattr(request.app.state, "bundle", None) is None:
        missing.append("champion_model")
    if getattr(request.app.state, "feeders_df", None) is None:
        missing.append("feeders")
    forecasts_df = getattr(request.app.state, "forecasts_df", None)
    if forecasts_df is None or forecasts_df.empty:
        missing.append("forecasts")
    if missing:
        raise HTTPException(status_code=503, detail="Missing dependency: " + ", ".join(missing))
    return {"status": "ready"}


@router.get("/model-info", response_model=ModelInfoOut)
def model_info(request: Request) -> dict:
    """Return champion model metadata and training summary."""
    bundle = getattr(request.app.state, "bundle", None)
    if bundle is None:
        raise HTTPException(status_code=503, detail="Model not loaded")
    info = dict(bundle.get("info", {}))
    return {
        "model_version": info.get("model_version", "unknown"),
        "architecture": info.get("architecture", "unknown"),
        "saved_at": info.get("saved_at"),
        "data_cutoff": info.get("data_cutoff"),
        "context_hours": info.get("context_hours"),
        "horizon_hours": info.get("horizon_hours"),
        "weather_mode": info.get("weather_mode"),
        "metrics": info.get("metrics", {}),
    }


@router.get("/metrics")
def metrics(request: Request) -> Response:
    """Prometheus scrape endpoint."""
    bundle = getattr(request.app.state, "bundle", None)
    version = bundle["info"].get("model_version", "unknown") if bundle else "none"
    body = render_prometheus_metrics(model_version=version)
    return Response(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")
