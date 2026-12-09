from datetime import date, datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, ConfigDict

class Error(BaseModel):
    code: str
    message: str
    request_id: str

class Anomaly(BaseModel):
    meter_id: str
    score: float = Field(ge=0, le=1)
    rank: int = Field(ge=1)
    reasons: list[str]
    model_version: str
    run_id: str
    scored_at: datetime
    feeder_id: str
    category: str
    flagged: bool

class AnomalyList(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"items": [{"meter_id": "M000123", "score": 0.91, "rank": 1, "reasons": ["Near zero for 30 hours in a row"], "model_version": "anomaly-v0.1", "run_id": "anomaly-v0.1-20240901T0000", "scored_at": "2024-09-01T00:00:00Z", "feeder_id": "F01", "category": "residential", "flagged": True}], "model_version": "anomaly-v0.1"}]})
    items: list[Anomaly]
    model_version: str

class FeedbackRecord(BaseModel):
    inspection_id: str
    outcome: Literal["confirmed", "false_positive", "no_issue", "access_denied"]
    inspector: str
    inspected_on: date
    notes: str | None = None
    created_at: datetime | None = None

class AnomalyDetail(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"meter_id":"M000123","feeder_id":"F01","category":"residential","history_kwh":[1.2],"peer_band_kwh":[1.5],"features":{"load_factor":0.42,"coverage":0.96},"history_ts":["2024-08-31"],"peer_band_low_kwh":[0.8],"peer_band_high_kwh":[2.1],"score":0.91,"rank":1,"reasons":["Unusually low use"],"model_version":"anomaly-v0.1"}]})
    meter_id: str
    feeder_id: str
    category: str
    history_kwh: list[float | None]
    peer_band_kwh: list[float | None]
    features: dict[str, Any]
    history_ts: list[date]
    peer_band_low_kwh: list[float | None]
    peer_band_high_kwh: list[float | None]
    score: float
    rank: int
    reasons: list[str]
    model_version: str
    feedback_history: list[FeedbackRecord] = Field(default_factory=list)

class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"outcome": "confirmed", "inspector": "A Person", "notes": "Seal needs inspection"}]})
    outcome: Literal["confirmed", "false_positive", "no_issue", "access_denied"]
    inspector: str = Field(min_length=1, max_length=50)
    notes: str | None = Field(default=None, max_length=500)

class Feedback(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"inspection_id":"FB-12ab34cd56ef7890","status":"created"}]})
    inspection_id: str
    status: Literal["created", "already_recorded"]

class ModelInfo(BaseModel):
    model_config = ConfigDict(extra="allow")
    model_version: str
    run_id: str
    scored_at: datetime

class Health(BaseModel):
    status: str
