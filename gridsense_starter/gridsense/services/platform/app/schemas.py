"""Request and response schemas for the Platform API contract."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: str | None = None
    role_name: str | None = None


class UserResponse(BaseModel):
    username: str
    role: str
    role_name: str | None = None
    permissions: list[str] = Field(default_factory=list)


class RegistrationRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.@-]*$")
    password: str = Field(min_length=12, max_length=256)


class UserCreateRequest(RegistrationRequest):
    role_name: str = Field(min_length=3, max_length=32)


class ManagedUser(BaseModel):
    username: str
    role_name: str
    role: str
    is_active: bool
    created_at: str


class UserListResponse(BaseModel):
    users: list[ManagedUser]


class RoleCreateRequest(BaseModel):
    name: str = Field(min_length=3, max_length=32, pattern=r"^[a-z][a-z0-9_-]*$")
    base_role: Literal["admin", "operator", "planner", "engineer"]
    permissions: list[str]


class RoleResponse(BaseModel):
    name: str
    base_role: str
    permissions: list[str]
    is_builtin: bool
    created_at: str | None = None


class RoleListResponse(BaseModel):
    roles: list[RoleResponse]
    available_permissions: list[str]


class RoleDeleteResponse(BaseModel):
    name: str
    deleted: bool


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
