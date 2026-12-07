"""Request and response schemas for the Platform API contract."""

from datetime import datetime

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserResponse(BaseModel):
    username: str
    role: str


class PipelineRun(BaseModel):
    run_id: str
    status: str
    started: datetime | None = None
    rows_in: int
    rows_quarantined: int


class PipelineStatusResponse(BaseModel):
    runs: list[PipelineRun]


class DriftItem(BaseModel):
    model: str
    feature: str
    psi: float
    status: str


class DriftResponse(BaseModel):
    items: list[DriftItem]


class ModelItem(BaseModel):
    name: str
    champion: str | None = None
    challenger: str | None = None
    metric: float | None = None


class ModelListResponse(BaseModel):
    models: list[ModelItem]
