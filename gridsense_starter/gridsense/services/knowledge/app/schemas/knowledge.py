"""Pydantic v2 request and response contracts aligned with contracts/api/knowledge.yaml.

Additive fields (version, status on Citation; source_path, content_base64, text on DocIn;
prompt_version, retrieval_mode on Answer) preserve full backward compatibility.
"""
from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class QuestionIn(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    filters: dict[str, Any] = Field(default_factory=dict)


class CitationOut(BaseModel):
    document: str
    section: str
    page: int = Field(..., ge=1)
    score: float
    snippet: str
    # Additive provenance fields (Playbook v5 Section 8.1)
    doc_id: str | None = None
    version: str | None = None
    status: str | None = None


class AnswerOut(BaseModel):
    answer: str
    refused: bool
    reason: str = ""
    citations: list[CitationOut] = Field(default_factory=list)
    index_version: str
    # Additive provenance fields
    prompt_version: str | None = None
    model: str | None = None
    retrieval_mode: str | None = None


class DocOut(BaseModel):
    doc_id: str
    title: str
    version: str
    effective: str
    status: str
    # Additive metadata
    doc_type: str | None = None
    pages: int | None = None
    chunk_count: int | None = None
    checksum: str | None = None


class DocListOut(BaseModel):
    items: list[DocOut]


class DocIn(BaseModel):
    title: str = Field(..., min_length=2, max_length=300)
    version: str = Field(..., min_length=1, max_length=40)
    effective: str = Field(..., min_length=4, max_length=40)
    # Additive fields (Playbook v5 Section 8.1)
    doc_id: str | None = Field(default=None, max_length=64)
    doc_type: str = Field(default="SOP", max_length=32)
    status: str = Field(default="current", pattern="^(current|superseded)$")
    source_path: str | None = Field(default=None, max_length=500)
    content_base64: str | None = Field(default=None)
    csv_base64: str | None = Field(default=None)
    csv_filename: str | None = Field(default=None, max_length=200)
    text: str | None = Field(default=None, max_length=200_000)


class IndexInfoOut(BaseModel):
    index_version: str
    prompt_version: str
    embedding_model: str
    reranker_model: str | None
    llm_provider: str
    llm_model: str
    total_documents: int
    current_documents: int
    superseded_documents: int
    total_chunks: int
    chunk_target_tokens: int
    chunk_overlap_tokens: int
