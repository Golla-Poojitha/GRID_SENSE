"""Pydantic v2 request and response schemas aligned with contracts/api/forecast.yaml."""
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class HourPoint(BaseModel):
    """Single hourly demand forecast point (plus additive actual/interval fields)."""
    target_ts: datetime
    predicted_kw: float = Field(ge=0)
    actual_kw: float | None = Field(default=None, ge=0)
    p10_kw: float | None = Field(default=None, ge=0)
    p90_kw: float | None = Field(default=None, ge=0)


class ActualPoint(BaseModel):
    """Observed hourly load for the historical portion of the chart."""
    target_ts: datetime
    actual_kw: float | None = Field(default=None, ge=0)


class ForecastOut(BaseModel):
    """Response contract for GET /api/v1/forecast/{feeder_id}."""
    feeder_id: str
    model_version: str
    as_of: datetime | None = None
    is_stale: bool = False
    points: list[HourPoint]
    actuals: list[ActualPoint] = Field(default_factory=list)


class ForecastSummaryItem(BaseModel):
    """Single feeder summary row for tomorrow's peak and total energy."""
    feeder_id: str
    peak_kw: float = Field(ge=0)
    peak_ts: datetime
    energy_kwh: float = Field(ge=0)
    rated_kw: float | None = Field(default=None, ge=0)
    peak_utilization_pct: float | None = Field(default=None, ge=0)


class ForecastSummaryOut(BaseModel):
    """Response contract for GET /api/v1/forecast/summary."""
    items: list[ForecastSummaryItem]
    model_version: str
    as_of: datetime | None = None
    is_stale: bool = False


class AccuracyOut(BaseModel):
    """Response contract for GET /api/v1/forecast/{feeder_id}/accuracy."""
    feeder_id: str
    window: str
    wape: float = Field(ge=0)
    rmse: float = Field(ge=0)
    mae: float | None = Field(default=None, ge=0)
    baselines: dict[str, dict[str, float]] = Field(default_factory=dict)
    slices: dict[str, dict[str, float]] | None = None
    model_version: str


class HealthOut(BaseModel):
    """Response contract for /health and /ready."""
    status: str


class ModelInfoOut(BaseModel):
    """Response contract for /model-info."""
    model_version: str
    architecture: str = "unknown"
    saved_at: str | None = None
    data_cutoff: str | None = None
    context_hours: int | None = None
    horizon_hours: int | None = None
    weather_mode: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
