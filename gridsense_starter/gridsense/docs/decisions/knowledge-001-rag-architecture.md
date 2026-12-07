# Decision record

**Title:** Hybrid FAISS + BM25 Index, Structure-Aware Chunking, and Verification Gate for Knowledge Service  
**Squad / author:** Knowledge & Agent (Member D)  
**Status:** accepted

## Context
The Knowledge service must answer operator and field-engineer questions from nine GridSense operating documents (`data/raw/documents/*.pdf`, including one superseded document `SOP-02 v1.0`), cite exact `(document, section, page)`, and refuse when evidence is weak, out-of-scope, or adversarial. Platform's current `infra/compose.yaml` runs `postgres:16.16-alpine3.24` without the `pgvector` extension.

## Options considered
1. **pgvector + PostgreSQL full-text search** inside the shared Postgres container.
2. **Dense-only FAISS** without lexical search or reranking.
3. **Structure-aware chunking + FAISS (`IndexFlatIP`) + BM25 (`rank_bm25`) + RRF ($k=60$) + Cross-Encoder reranker (`ms-marco-MiniLM-L-6-v2`)**, behind a repository interface (`HybridIndexStore`).

## Decision
We chose **Option 3** with local `BAAI/bge-small-en-v1.5` L2-normalized embeddings, `400`-token cap (`50`-token overlap) structure-aware chunking, GroqCloud (`llama-3.3-70b-versatile`) for grounded JSON generation (with a clearly labelled deterministic stub for offline CI), and a deterministic post-generation citation/grounding verification gate.

Measured on our 45-question evaluation set (`services/knowledge/eval/questions_45.jsonl`):
- **Chunking (200 / 400 / 800 tokens):** Because splitting respects numbered section headings first and SOP sections are concise (<120 tokens), all three caps yield 41 atomic section chunks (Hit@3 = 1.00, MRR = 0.9595). We keep 400/50 so longer future regulatory PDFs split safely without diluting embeddings.
- **Retrieval ablation (37 answerable questions):**
  - `bm25_only`: Hit@1 = 0.9189, Hit@3 = 0.9730, MRR = 0.9527 (0.8 ms)
  - `dense_only`: Hit@1 = 0.9189, Hit@3 = 1.0000, MRR = 0.9595 (25.4 ms)
  - `hybrid_rrf`: Hit@1 = 0.9189, Hit@3 = 1.0000, MRR = 0.9595 (24.0 ms)
  - `hybrid_rerank`: **Hit@1 = 0.9459**, **Hit@3 = 1.0000**, **MRR = 0.9685** (184.8 ms)
- **Safety & Refusal (45 questions incl. 5 superseded traps, 6 out-of-corpus, 2 prompt injections):** Refusal accuracy = **1.0000**, Superseded leaks = **0**.

## Consequences
- **Easier:** Zero dependency on modifying Platform's Postgres image; exact cosine similarity (`IndexFlatIP`) with zero ANN recall loss; sub-second startup and offline CI testing.
- **Harder / Trade-off:** Cross-encoder reranking adds ~160 ms per query on CPU (configurable via `USE_RERANKER`).
- **When to revisit:** If the corpus grows beyond ~10,000 chunks or requires multi-replica shared writes, swap only `app/repositories/index_store.py` to `pgvector` (HNSW) + PostgreSQL `tsvector` without changing retrieval, verification, or API code.
