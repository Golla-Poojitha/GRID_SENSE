from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatQuestionIn(BaseModel):
    message: str = Field(min_length=2, max_length=2000)
    active_skills: list[str] = Field(default_factory=list, max_length=8)


class ChatEventIn(BaseModel):
    skill_id: Literal[
        "forecast_assessment", "anomaly_assessment", "model_report",
        "operations_triage", "operations_approve", "csv_ingestion",
    ]
    user_message: str = Field(min_length=1, max_length=1000)
    assistant_message: str = Field(min_length=1, max_length=10000)


class ChatMessage(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    source: str
    created_at: str


class ChatHistory(BaseModel):
    messages: list[ChatMessage]


class ChatExchange(BaseModel):
    messages: list[ChatMessage]
