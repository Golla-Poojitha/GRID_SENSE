"""Service root operational endpoints: /health, /ready, /model-info, /index-info, /metrics."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.core import config
from app.schemas.knowledge import IndexInfoOut

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness check (process is running)."""
    return {"status": "alive"}


@router.get("/ready")
def ready(request: Request) -> dict[str, str | int]:
    """Readiness check: 200 only when the hybrid index is loaded and queryable."""
    store = getattr(request.app.state, "index_store", None)
    if store is None or not store.is_ready:
        raise HTTPException(status_code=503, detail="Knowledge index is not ready")
    stats = store.summary()
    return {"status": "ready", **stats}


@router.get("/model-info", response_model=IndexInfoOut)
@router.get("/index-info", response_model=IndexInfoOut)
def model_info(request: Request) -> IndexInfoOut:
    """Expose index version, prompt version, embedding/reranker/LLM models, and corpus counts."""
    store = getattr(request.app.state, "index_store", None)
    llm = getattr(request.app.state, "llm_client", None)
    reranker = getattr(request.app.state, "reranker", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Knowledge index is not ready")
    stats = store.summary()
    return IndexInfoOut(
        index_version=store.index_version,
        prompt_version=config.PROMPT_VERSION,
        embedding_model=store.embedder.model_name,
        reranker_model=reranker.model_name if reranker is not None else None,
        llm_provider=llm.provider if llm is not None else config.LLM_PROVIDER,
        llm_model=llm.model if llm is not None else config.LLM_MODEL,
        total_documents=stats["total_documents"],
        current_documents=stats["current_documents"],
        superseded_documents=stats["superseded_documents"],
        total_chunks=stats["total_chunks"],
        chunk_target_tokens=store.chunk_target_tokens,
        chunk_overlap_tokens=store.chunk_overlap_tokens,
    )


@router.get("/metrics")
def metrics() -> Response:
    """Prometheus scrape endpoint."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
