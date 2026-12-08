"""Prometheus metrics for the Knowledge (RAG) service."""
from __future__ import annotations

from prometheus_client import Counter, Histogram

ASK_REQUESTS = Counter(
    "knowledge_ask_requests_total",
    "Total RAG /ask requests by outcome",
    ["outcome"],  # "answered" | "refused" | "error"
)
ASK_LATENCY = Histogram(
    "knowledge_ask_latency_seconds",
    "Latency of RAG /ask pipeline",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
)
REFUSAL_REASONS = Counter(
    "knowledge_refusals_total",
    "Total RAG refusals grouped by reason code",
    ["reason"],
)
INGEST_REQUESTS = Counter(
    "knowledge_ingest_documents_total",
    "Total documents ingested via POST /documents",
)
