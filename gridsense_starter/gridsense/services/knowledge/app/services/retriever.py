"""Hybrid retrieval (FAISS dense + BM25 lexical) with RRF fusion and Cross-Encoder reranking."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.core import config
from app.repositories.embedder import Reranker
from app.repositories.index_store import HybridIndexStore
from app.services.chunker import DocumentChunk, estimate_tokens


@dataclass(frozen=True)
class RetrievedPassage:
    chunk: DocumentChunk
    dense_score: float | None
    bm25_score: float | None
    rrf_score: float
    rerank_score: float | None
    final_score: float


def _jaccard(a: str, b: str) -> float:
    sa = set(re.findall(r"[a-z0-9]+", a.lower()))
    sb = set(re.findall(r"[a-z0-9]+", b.lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def reciprocal_rank_fusion(
    dense_hits: list[tuple[DocumentChunk, float]],
    bm25_hits: list[tuple[DocumentChunk, float]],
    k: int = config.RRF_K,
) -> list[RetrievedPassage]:
    """Fuse dense and BM25 rankings using Reciprocal Rank Fusion (1 / (k + rank))."""
    by_id: dict[str, DocumentChunk] = {}
    dense_map: dict[str, float] = {}
    bm25_map: dict[str, float] = {}
    rrf_map: dict[str, float] = {}

    for rank, (chunk, score) in enumerate(dense_hits, start=1):
        by_id[chunk.chunk_id] = chunk
        dense_map[chunk.chunk_id] = score
        rrf_map[chunk.chunk_id] = rrf_map.get(chunk.chunk_id, 0.0) + 1.0 / (k + rank)

    for rank, (chunk, score) in enumerate(bm25_hits, start=1):
        by_id[chunk.chunk_id] = chunk
        bm25_map[chunk.chunk_id] = score
        rrf_map[chunk.chunk_id] = rrf_map.get(chunk.chunk_id, 0.0) + 1.0 / (k + rank)

    fused = [
        RetrievedPassage(
            chunk=by_id[cid],
            dense_score=dense_map.get(cid),
            bm25_score=bm25_map.get(cid),
            rrf_score=rrf_score,
            rerank_score=None,
            final_score=rrf_score,
        )
        for cid, rrf_score in rrf_map.items()
    ]
    fused.sort(key=lambda p: (p.rrf_score, p.dense_score or -1.0), reverse=True)
    return fused


def retrieve(
    store: HybridIndexStore,
    query: str,
    filters: dict[str, Any] | None = None,
    reranker: Reranker | None = None,
    mode: str = "hybrid_rerank",
    top_k: int = config.CONTEXT_TOP_K,
    token_budget: int = config.CONTEXT_TOKEN_BUDGET,
) -> list[RetrievedPassage]:
    """Retrieve, fuse, optionally rerank, deduplicate, and pack passages within token_budget.

    Modes supported for ablation experiments:
      - "dense": dense FAISS only
      - "bm25": BM25 lexical only
      - "hybrid": FAISS + BM25 fused via RRF
      - "hybrid_rerank": FAISS + BM25 + RRF + CrossEncoder reranker (default)
    """
    dense_hits = (
        store.search_dense(query, top_k=config.DENSE_TOP_K, filters=filters)
        if mode in {"dense", "hybrid", "hybrid_rerank"}
        else []
    )
    bm25_hits = (
        store.search_bm25(query, top_k=config.BM25_TOP_K, filters=filters)
        if mode in {"bm25", "hybrid", "hybrid_rerank"}
        else []
    )

    if mode == "dense":
        candidates = [
            RetrievedPassage(
                chunk=c,
                dense_score=s,
                bm25_score=None,
                rrf_score=0.0,
                rerank_score=None,
                final_score=s,
            )
            for c, s in dense_hits
        ]
    elif mode == "bm25":
        candidates = [
            RetrievedPassage(
                chunk=c,
                dense_score=None,
                bm25_score=s,
                rrf_score=0.0,
                rerank_score=None,
                final_score=s,
            )
            for c, s in bm25_hits
        ]
    else:
        candidates = reciprocal_rank_fusion(dense_hits, bm25_hits, k=config.RRF_K)

    if not candidates:
        return []

    shortlist = candidates[: config.RERANK_CANDIDATES]
    if mode == "hybrid_rerank" and reranker is not None:
        rerank_scores = reranker.score(query, [p.chunk.text for p in shortlist])
        shortlist = [
            RetrievedPassage(
                chunk=p.chunk,
                dense_score=p.dense_score,
                bm25_score=p.bm25_score,
                rrf_score=p.rrf_score,
                rerank_score=rs,
                final_score=rs,
            )
            for p, rs in zip(shortlist, rerank_scores)
        ]
        shortlist.sort(key=lambda p: p.rerank_score if p.rerank_score is not None else -1e9, reverse=True)

    # Deduplicate near-identical chunks and enforce token budget
    selected: list[RetrievedPassage] = []
    used_tokens = 0
    for item in shortlist:
        if len(selected) >= top_k:
            break
        if any(_jaccard(item.chunk.text, prev.chunk.text) > 0.85 for prev in selected):
            continue
        tok = estimate_tokens(item.chunk.text)
        if selected and used_tokens + tok > token_budget:
            continue
        selected.append(item)
        used_tokens += tok

    return selected
