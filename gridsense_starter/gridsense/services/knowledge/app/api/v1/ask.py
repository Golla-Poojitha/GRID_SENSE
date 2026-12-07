"""RAG query endpoints: POST /api/v1/ask and GET /api/v1/ask/stream."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.core.security import require_role
from app.schemas.knowledge import AnswerOut, QuestionIn
from app.services.rag_pipeline import answer_question, stream_answer_sse

router = APIRouter(tags=["knowledge"])


@router.post("/ask", response_model=AnswerOut)
def ask_question(
    body: QuestionIn,
    request: Request,
    _user: dict = Depends(require_role("engineer", "operator")),
):
    """Return a grounded, cited answer from current GridSense documents, or an explicit refusal."""
    store = getattr(request.app.state, "index_store", None)
    llm = getattr(request.app.state, "llm_client", None)
    reranker = getattr(request.app.state, "reranker", None)
    if store is None or not store.is_ready or llm is None:
        raise HTTPException(status_code=503, detail="Knowledge index is not ready")

    return answer_question(
        store=store,
        llm=llm,
        question=body.question,
        filters=body.filters,
        reranker=reranker,
    )


@router.get("/ask/stream")
def ask_stream(
    request: Request,
    question: Annotated[str, Query(min_length=2, max_length=2000)],
    doc_type: Annotated[str | None, Query(max_length=32)] = None,
    _user: dict = Depends(require_role("engineer", "operator")),
):
    """Stream a verified answer over Server-Sent Events (never streams unverified claims)."""
    store = getattr(request.app.state, "index_store", None)
    llm = getattr(request.app.state, "llm_client", None)
    reranker = getattr(request.app.state, "reranker", None)
    if store is None or not store.is_ready or llm is None:
        raise HTTPException(status_code=503, detail="Knowledge index is not ready")

    filters = {"doc_type": doc_type} if doc_type else {}
    return StreamingResponse(
        stream_answer_sse(
            store=store,
            llm=llm,
            question=question,
            filters=filters,
            reranker=reranker,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
