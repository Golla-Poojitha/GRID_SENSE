"""Centralized configuration for the GridSense Knowledge (RAG) Service.

All settings can be overridden via environment variables (Docker/CI/local).
"""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

_HERE = Path(__file__).resolve()
# Locally: gridsense/services/knowledge/app/core/config.py -> repo root is 4 levels up.
# In Docker: /app/app/core/config.py -> use /app (2 levels up) and rely on env vars.
REPO_DIR = _HERE.parents[4] if len(_HERE.parents) > 4 else _HERE.parents[2]

load_dotenv(REPO_DIR / ".env")

# ---------------------------------------------------------------- paths
DOCS_DIR = Path(os.getenv("DOCS_DIR", REPO_DIR / "data" / "raw" / "documents"))
CURATED_DOCS_DIR = Path(os.getenv("CURATED_DOCS_DIR", REPO_DIR / "services" / "knowledge" / "docs"))
INDEX_DIR = Path(os.getenv("INDEX_DIR", REPO_DIR / "services" / "knowledge" / "index"))

# ---------------------------------------------------------------- auth & serving
JWT_SECRET = os.getenv("JWT_SECRET", "")
INDEX_VERSION = os.getenv("INDEX_VERSION", "knowledge-idx-v1")
PROMPT_VERSION = os.getenv("PROMPT_VERSION", "rag-prompt-v1.0")

# ---------------------------------------------------------------- chunking & retrieval
CHUNK_TARGET_TOKENS = int(os.getenv("CHUNK_TARGET_TOKENS", "400"))
CHUNK_OVERLAP_TOKENS = int(os.getenv("CHUNK_OVERLAP_TOKENS", "50"))
DENSE_TOP_K = int(os.getenv("DENSE_TOP_K", "15"))
BM25_TOP_K = int(os.getenv("BM25_TOP_K", "15"))
RRF_K = int(os.getenv("RRF_K", "60"))
RERANK_CANDIDATES = int(os.getenv("RERANK_CANDIDATES", "10"))
CONTEXT_TOP_K = int(os.getenv("CONTEXT_TOP_K", "5"))
CONTEXT_TOKEN_BUDGET = int(os.getenv("CONTEXT_TOKEN_BUDGET", "1800"))

# Retrieval confidence gate: below this score, refuse without calling the LLM.
# Calibrated separately for cross-encoder logits vs. RRF/cosine fallback.
MIN_RERANK_SCORE = float(os.getenv("MIN_RERANK_SCORE", "-1.5"))
MIN_HYBRID_COSINE = float(os.getenv("MIN_HYBRID_COSINE", "0.32"))
USE_RERANKER = os.getenv("USE_RERANKER", "true").lower() in {"1", "true", "yes"}

# ---------------------------------------------------------------- embeddings & LLM
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
# Backend: "sentence_transformers" (default) or "hash" (deterministic offline fallback for unit tests)
EMBEDDING_BACKEND = os.getenv("EMBEDDING_BACKEND", "sentence_transformers")

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq")  # "groq" | "openai" | "stub"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
LLM_API_KEY = os.getenv("LLM_API_KEY", "") or GROQ_API_KEY
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-20b")
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "25.0"))
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.0"))
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "600"))

# Internal GridSense APIs used by the authenticated model-report skill.
FORECAST_API_URL = os.getenv("FORECAST_API_URL", "http://127.0.0.1:8002")
ANOMALY_API_URL = os.getenv("ANOMALY_API_URL", "http://127.0.0.1:8005")
GATEWAY_API_URL = os.getenv("GATEWAY_API_URL", "http://127.0.0.1:8080")
CHAT_DB_PATH = Path(os.getenv("CHAT_DB_PATH", str(INDEX_DIR / "chat_history.sqlite3")))
