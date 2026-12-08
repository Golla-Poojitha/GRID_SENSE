from fastapi import APIRouter, Request, HTTPException, Response
from app.core.logging import render_prometheus_metrics
from app.schemas.anomaly import Health, ModelInfo

router = APIRouter(tags=["service health"])

@router.get("/health", response_model=Health)
def health(): return {"status":"ok"}

@router.get("/ready", response_model=Health)
def ready(request: Request):
    missing = []
    if getattr(request.app.state, "scores", None) is None:
        missing.append("anomaly_scores")
    if getattr(request.app.state, "model", None) is None:
        missing.append("configured model artifact")
    if missing:
        raise HTTPException(503, "Missing dependency: " + ", ".join(missing))
    return {"status": "ready"}

@router.get("/model-info", response_model=ModelInfo)
def model_info(request: Request):
    if getattr(request.app.state,"model_info",None) is None or getattr(request.app.state,"scores",None) is None:
        raise HTTPException(503, "service not ready")
    info=dict(request.app.state.model_info)
    info["model_version"] = info.get("model_version", info.get("version", "unknown"))
    info.setdefault("features", info.get("scoring_features", []))
    info["run_id"] = str(request.app.state.scores.run_id.iloc[0])
    info["scored_at"] = request.app.state.scores.scored_at.iloc[0]
    return info


@router.get("/metrics", include_in_schema=False)
def metrics(request: Request) -> Response:
    info = getattr(request.app.state, "model_info", None) or {}
    version = str(info.get("model_version", info.get("version", "none")))
    return Response(
        content=render_prometheus_metrics(model_version=version),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
