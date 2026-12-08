import re
from datetime import date
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from app.core.security import require_role
from app.schemas.anomaly import Anomaly, AnomalyDetail, AnomalyList, Feedback, FeedbackIn
from app.core import config
from app.services.anomaly_api import AnomalyService

router = APIRouter(prefix="/api/v1/anomalies", tags=["anomalies"])
auth = require_role("operator")

def norm_meter(value: str):
    value = value.strip().upper()
    if not re.fullmatch(r"M\d{6}", value): raise HTTPException(422, "Invalid meter_id")
    return value

def _ready(request):
    # The local candidate worker updates champion.txt atomically. Reload the
    # model and score snapshot together when that pointer changes.
    try:
        from app.repositories.model_store import load_champion
        pointer = config.MODEL_DIR / "champion.txt"
        champion = pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else None
        current = getattr(request.app.state, "model_info", None) or {}
        if champion and current.get("model_version") != champion:
            model, info = load_champion()
            from app.repositories.scores_repo import ScoresRepository
            scores, features = ScoresRepository().latest()
            request.app.state.model, request.app.state.model_info = model, info
            request.app.state.scores, request.app.state.features = scores, features
    except Exception:
        # Keep the last known good model if candidate artifacts are incomplete.
        pass
    if getattr(request.app.state, "scores", None) is None or getattr(request.app.state, "model", None) is None:
        raise HTTPException(503, "service not ready")

@router.get("", response_model=AnomalyList, summary="Rank suspicious meters", description="Returns the latest scored run, optionally filtered by feeder and limited to inspection capacity.")
def list_anomalies(request: Request, feeder_id: str | None = Query(None, pattern=r"^F\d{2}$"),
                   top_k: int = Query(config.INSPECTION_CAPACITY, ge=1, le=600), since: date | None = None,
                   _: dict = Depends(auth)):
    _ready(request)
    return AnomalyService(request.app.state.scores, request.app.state.features).listing(feeder_id, top_k, since)

@router.get("/{meter_id}", response_model=AnomalyDetail, summary="Meter history and peer comparison")
def anomaly_detail(meter_id: Annotated[str, Path(pattern=r"^\s*[mM]\d{6}\s*$")], request: Request, _: dict = Depends(auth)):
    _ready(request); meter_id = norm_meter(meter_id)
    result = AnomalyService(request.app.state.scores, request.app.state.features).detail(meter_id)
    if result is None: raise HTTPException(404, "Unknown meter")
    return result

@router.post("/{meter_id}/feedback", response_model=Feedback, status_code=201, summary="Record an inspection outcome", description="Idempotent feedback write. Repeated submissions return status already_recorded.")
def feedback(meter_id: Annotated[str, Path(pattern=r"^\s*[mM]\d{6}\s*$")], body: FeedbackIn, request: Request, idempotency_key: str | None = Header(None, alias="Idempotency-Key"), claims: dict = Depends(auth)):
    _ready(request); meter_id = norm_meter(meter_id)
    result = AnomalyService(request.app.state.scores, request.app.state.features).feedback(meter_id, body, request.state.request_id, idempotency_key, claims["sub"])
    if result is None: raise HTTPException(404, "Unknown meter")
    inspection_id, status = result
    return {"inspection_id":inspection_id,"status":status}
