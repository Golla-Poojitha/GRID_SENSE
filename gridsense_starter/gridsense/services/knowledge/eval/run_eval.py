"""Offline RAG evaluation harness: chunking experiment, retrieval ablation, and full QA metrics.

Measures:
  - Retrieval: Hit@1, Hit@3, Hit@5, MRR (across dense, bm25, hybrid, hybrid_rerank)
  - Chunking ablation: 200 / 400 / 800 target tokens
  - End-to-end: Citation Correctness, Refusal Accuracy, Superseded Leak Rate, Latency
  - Failure classification: retrieval_failure vs. generation_failure

Run from services/knowledge:
  python eval/run_eval.py --backend sentence_transformers --llm stub
  python eval/run_eval.py --backend sentence_transformers --llm groq
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import config
from app.repositories.embedder import build_embedder, build_reranker
from app.repositories.index_store import HybridIndexStore
from app.services.llm_client import DeterministicStubLLMClient, OpenAICompatibleLLMClient
from app.services.rag_pipeline import answer_question
from app.services.retriever import retrieve


def load_questions(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def eval_retrieval(
    store: HybridIndexStore,
    questions: list[dict[str, Any]],
    mode: str,
    reranker=None,
) -> dict[str, float]:
    answerable = [q for q in questions if q["answerable"]]
    hit1 = hit3 = hit5 = 0
    mrr_sum = 0.0
    latencies: list[float] = []

    for q in answerable:
        t0 = time.perf_counter()
        passages = retrieve(store, q["question"], reranker=reranker, mode=mode, top_k=5)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        rank_found = None
        for rank, p in enumerate(passages, start=1):
            if p.chunk.doc_id == q["expected_doc_id"] and p.chunk.status == "current":
                rank_found = rank
                break
        if rank_found is not None:
            mrr_sum += 1.0 / rank_found
            if rank_found <= 1:
                hit1 += 1
            if rank_found <= 3:
                hit3 += 1
            if rank_found <= 5:
                hit5 += 1

    n = max(1, len(answerable))
    return {
        "hit_at_1": round(hit1 / n, 4),
        "hit_at_3": round(hit3 / n, 4),
        "hit_at_5": round(hit5 / n, 4),
        "mrr": round(mrr_sum / n, 4),
        "avg_latency_ms": round(sum(latencies) / n, 2),
    }


def eval_end_to_end(
    store: HybridIndexStore,
    llm,
    questions: list[dict[str, Any]],
    reranker=None,
    mode: str = "hybrid_rerank",
) -> dict[str, Any]:
    correct_refusal_decisions = 0
    citation_hits = 0
    answered_expected = 0
    superseded_leaks = 0
    failures: list[dict[str, Any]] = []
    latencies: list[float] = []
    faithfulness_scores: list[float] = []

    for q in questions:
        t0 = time.perf_counter()
        res = answer_question(
            store=store,
            llm=llm,
            question=q["question"],
            reranker=reranker,
            retrieval_mode=mode,
        )
        latencies.append((time.perf_counter() - t0) * 1000.0)

        should_refuse = not q["answerable"]
        if res["refused"] == should_refuse:
            correct_refusal_decisions += 1
        else:
            failures.append(
                {
                    "id": q["id"],
                    "bucket": q["bucket"],
                    "type": "false_refusal" if q["answerable"] else "missed_refusal",
                    "reason": res["reason"],
                }
            )

        for c in res["citations"]:
            if c.get("status") == "superseded" or "superseded" in c.get("document", "").lower():
                superseded_leaks += 1

        if q["answerable"]:
            answered_expected += 1
            cited_docs = {c.get("doc_id") for c in res["citations"]}
            if not res["refused"] and q["expected_doc_id"] in cited_docs:
                citation_hits += 1
            elif not res["refused"]:
                failures.append(
                    {
                        "id": q["id"],
                        "bucket": q["bucket"],
                        "type": "wrong_citation",
                        "expected": q["expected_doc_id"],
                        "got": sorted(x for x in cited_docs if x),
                    }
                )
            if not res["refused"]:
                from app.services.verifier import compute_faithfulness

                faithfulness_scores.append(
                    compute_faithfulness(
                        res.get("answer", ""),
                        [str(c.get("snippet", "")) for c in res.get("citations", [])],
                    )
                )

    total = max(1, len(questions))
    return {
        "total_questions": len(questions),
        "refusal_accuracy": round(correct_refusal_decisions / total, 4),
        "citation_correctness": round(citation_hits / max(1, answered_expected), 4),
        "faithfulness": round(sum(faithfulness_scores) / max(1, len(faithfulness_scores)), 4),
        "superseded_leaks": superseded_leaks,
        "avg_latency_ms": round(sum(latencies) / total, 2),
        "llm_provider": llm.provider,
        "llm_model": llm.model,
        "failure_count": len(failures),
        "failures": failures,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GridSense RAG evaluation harness")
    parser.add_argument("--backend", default="sentence_transformers", choices=["sentence_transformers", "hash"])
    parser.add_argument("--llm", default="stub", choices=["stub", "groq"])
    parser.add_argument("--use-reranker", action="store_true", default=False)
    parser.add_argument("--out", default="eval/eval_report.json")
    args = parser.parse_args()

    questions = load_questions(Path(__file__).parent / "questions_45.jsonl")
    embedder = build_embedder(backend=args.backend)
    reranker = build_reranker(enabled=args.use_reranker) if args.backend != "hash" else None

    # 1. Chunking experiment: 200 / 400 / 800 tokens
    chunk_results: dict[str, Any] = {}
    stores: dict[int, HybridIndexStore] = {}
    for target in (200, 400, 800):
        overlap = max(25, target // 8)
        st = HybridIndexStore(
            embedder=embedder,
            index_dir=config.INDEX_DIR,
            chunk_target_tokens=target,
            chunk_overlap_tokens=overlap,
        )
        st.build_from_dir(config.DOCS_DIR)
        stores[target] = st
        chunk_results[str(target)] = {
            "total_chunks": len(st.chunks),
            "hybrid": eval_retrieval(st, questions, mode="hybrid"),
        }

    # 2. Retrieval ablation on chosen chunk size (400 tokens)
    chosen_store = stores[400]
    ablation = {
        "dense_only": eval_retrieval(chosen_store, questions, mode="dense"),
        "bm25_only": eval_retrieval(chosen_store, questions, mode="bm25"),
        "hybrid_rrf": eval_retrieval(chosen_store, questions, mode="hybrid"),
    }
    if reranker is not None:
        ablation["hybrid_rerank"] = eval_retrieval(chosen_store, questions, mode="hybrid_rerank", reranker=reranker)

    # 3. End-to-end QA evaluation
    llm = (
        OpenAICompatibleLLMClient()
        if args.llm == "groq" and config.LLM_API_KEY
        else DeterministicStubLLMClient()
    )
    e2e_mode = "hybrid_rerank" if reranker is not None else "hybrid"
    e2e = eval_end_to_end(chosen_store, llm, questions, reranker=reranker, mode=e2e_mode)

    report = {
        "embedding_model": embedder.model_name,
        "reranker_model": reranker.model_name if reranker is not None else None,
        "chunking_experiment": chunk_results,
        "retrieval_ablation": ablation,
        "end_to_end": e2e,
    }
    out_path = Path(args.out)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
