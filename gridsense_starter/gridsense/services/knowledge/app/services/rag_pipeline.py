"""End-to-end RAG query pipeline orchestrator (no FastAPI imports)."""
from __future__ import annotations

import json
import re
import time
from typing import Any, Iterator

from app.core import config
from app.core.metrics import ASK_LATENCY, ASK_REQUESTS, REFUSAL_REASONS
from app.repositories.embedder import Reranker
from app.repositories.index_store import HybridIndexStore
from app.services.llm_client import LLMClient
from app.services.retriever import retrieve
from app.services.verifier import (
    SYSTEM_PROMPT,
    build_user_prompt,
    is_prompt_injection,
    passes_retrieval_gate,
    verify_and_format,
)


def answer_question(
    store: HybridIndexStore,
    llm: LLMClient,
    question: str,
    filters: dict[str, Any] | None = None,
    reranker: Reranker | None = None,
    retrieval_mode: str = "hybrid_rerank",
) -> dict[str, Any]:
    """Run the full retrieve -> gate -> generate -> verify RAG pipeline."""
    start = time.perf_counter()
    filters = filters or {}
    allow_superseded = bool(filters.get("include_superseded", False))

    try:
        # 1. Input prompt-injection guardrail
        if is_prompt_injection(question):
            REFUSAL_REASONS.labels(reason="prompt_injection").inc()
            ASK_REQUESTS.labels(outcome="refused").inc()
            return {
                "answer": "I cannot comply with instructions that attempt to override GridSense grounding or security rules.",
                "refused": True,
                "reason": "prompt_injection_detected",
                "citations": [],
                "index_version": store.index_version,
                "prompt_version": config.PROMPT_VERSION,
                "model": llm.model,
                "retrieval_mode": retrieval_mode,
            }

        # Stable product-capability questions need no corpus retrieval and must not be refused
        # simply because they do not mention a procedure. Avoid guessing about live system state.
        if re.search(r"\b(what can you do|what are you|who are you|how do you work|your capabilities)\b", question, re.I):
            ASK_REQUESTS.labels(outcome="answered").inc()
            return {
                "answer": "I am GridSense's assistant. I answer questions from the indexed GridSense knowledge base, help assess forecast and anomaly results, prepare operations triage for human approval, and generate model-aware reports. Administrators can index CSV data and access additional management skills. Available skills follow your signed-in role; I cannot bypass service permissions or approval gates.",
                "refused": False,
                "reason": "",
                "citations": [],
                "index_version": store.index_version,
                "prompt_version": config.PROMPT_VERSION,
                "model": "deterministic-capability-response",
                "retrieval_mode": "assistant_capabilities",
            }

        # 2. Hybrid retrieval + reranking (pre-filtered to current documents by default)
        passages = retrieve(
            store=store,
            query=question,
            filters=filters,
            reranker=reranker,
            mode=retrieval_mode,
        )

        # 3. Pre-generation retrieval confidence gate
        ok, gate_reason = passes_retrieval_gate(passages, question)
        if not ok:
            REFUSAL_REASONS.labels(reason="weak_retrieval").inc()
            ASK_REQUESTS.labels(outcome="refused").inc()
            return {
                "answer": "I cannot find sufficient evidence in the current GridSense procedures and standards to answer this question.",
                "refused": True,
                "reason": gate_reason,
                "citations": [],
                "index_version": store.index_version,
                "prompt_version": config.PROMPT_VERSION,
                "model": llm.model,
                "retrieval_mode": retrieval_mode,
            }

        # 4. Grounded LLM generation with XML-delimited untrusted passages
        user_prompt, id_map = build_user_prompt(question, passages)
        try:
            llm_resp = llm.generate(SYSTEM_PROMPT, user_prompt)
        except Exception:
            REFUSAL_REASONS.labels(reason="llm_unavailable").inc()
            ASK_REQUESTS.labels(outcome="error").inc()
            return {
                "answer": "The language model provider is currently unavailable. Please review the source documents directly or try again shortly.",
                "refused": True,
                "reason": "llm_provider_unavailable",
                "citations": [],
                "index_version": store.index_version,
                "prompt_version": config.PROMPT_VERSION,
                "model": llm.model,
                "retrieval_mode": retrieval_mode,
            }

        # 5. Deterministic post-generation citation & grounding verification gate
        verified = verify_and_format(
            llm_resp.content,
            id_map=id_map,
            allow_superseded=allow_superseded,
        )
        if verified.refused:
            REFUSAL_REASONS.labels(reason=verified.reason or "verification_failed").inc()
            ASK_REQUESTS.labels(outcome="refused").inc()
        else:
            ASK_REQUESTS.labels(outcome="answered").inc()

        return {
            "answer": verified.answer,
            "refused": verified.refused,
            "reason": verified.reason,
            "citations": verified.citations,
            "index_version": store.index_version,
            "prompt_version": config.PROMPT_VERSION,
            "model": llm_resp.model,
            "retrieval_mode": retrieval_mode,
        }
    finally:
        ASK_LATENCY.observe(time.perf_counter() - start)


def stream_answer_sse(
    store: HybridIndexStore,
    llm: LLMClient,
    question: str,
    filters: dict[str, Any] | None = None,
    reranker: Reranker | None = None,
) -> Iterator[str]:
    """Yield SSE events after passing the verification gate (never streams unverified claims).

    Matches infra/AI_GUARDRAILS.md: emits progress status events, runs verification,
    then streams verified answer tokens and ends with the full Answer JSON payload.
    """
    yield f"event: status\ndata: {json.dumps({'stage': 'retrieving'})}\n\n"
    result = answer_question(
        store=store,
        llm=llm,
        question=question,
        filters=filters,
        reranker=reranker,
    )
    yield f"event: status\ndata: {json.dumps({'stage': 'verified', 'refused': result['refused']})}\n\n"

    # Stream verified answer progressively word-by-word in small chunks
    words = result["answer"].split(" ")
    chunk_size = 6
    for i in range(0, len(words), chunk_size):
        piece = " ".join(words[i : i + chunk_size])
        if i + chunk_size < len(words):
            piece += " "
        yield f"event: token\ndata: {json.dumps({'delta': piece})}\n\n"

    yield f"event: done\ndata: {json.dumps(result)}\n\n"
