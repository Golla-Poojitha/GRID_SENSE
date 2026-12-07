# services/knowledge — GridSense Knowledge (GenAI & Hybrid RAG)

Grounded retrieval-augmented generation service over GridSense operating procedures, standards, and maintenance guides (`data/raw/documents/*.pdf`).

## Architecture
- **Ingestion (`app/services/parser.py`, `app/services/chunker.py`):** PyMuPDF page-level extraction with repeated header/footer removal, hyphenation repair, Markdown table preservation (`GUIDE-01`), lifecycle metadata (`current` vs. `superseded`), and structure-aware section/clause chunking.
- **Hybrid Index (`app/repositories/index_store.py`, `app/repositories/embedder.py`):** Local L2-normalized `BAAI/bge-small-en-v1.5` embeddings in **FAISS `IndexFlatIP`** (exact cosine similarity) + **BM25 (`rank_bm25`)** lexical index, fused via **Reciprocal Rank Fusion ($k=60$)** and optionally reranked with **`cross-encoder/ms-marco-MiniLM-L-6-v2`**.
- **Guardrails & Verification (`app/services/verifier.py`, `app/services/rag_pipeline.py`):**
  - Pre-filters out `superseded` documents (`SOP-02 v1.0`) by default unless explicitly requested.
  - Detects direct prompt-injection / secret-exfiltration attempts before retrieval.
  - Enforces a retrieval confidence threshold (short-circuits to refusal when evidence is weak).
  - Wraps user question and retrieved passages in XML untrusted-data delimiters.
  - Deterministically verifies every citation resolves to a retrieved current passage and lexically supports the answer before returning or streaming via SSE.
- **LLM Abstraction (`app/services/llm_client.py`):** OpenAI-compatible client configured for **GroqCloud** (`openai/gpt-oss-20b`) with explicit timeouts and 429 backoff, plus a clearly labelled `DeterministicStubLLMClient` for offline CI tests.

## Quickstart (Windows PowerShell, from `services/knowledge`)

```powershell
python -m pip install -r requirements-dev.txt
python scripts/ingest.py                                      # parse 9 PDFs -> services/knowledge/index/
python -m pytest -q                                           # unit, API, guardrail & contract tests
python eval/run_eval.py --backend sentence_transformers --use-reranker --llm stub
python -m uvicorn app.main:app --reload --port 8003           # Swagger UI at http://127.0.0.1:8003/docs
python scripts/make_dev_token.py --role engineer              # local dev JWT (reads JWT_SECRET from .env)
```

## Environment Variables (`gridsense/.env`, never committed)
- `JWT_SECRET` — HS256 secret (32+ chars) shared with Platform
- `LLM_PROVIDER` — `groq` (default) or `stub`
- `LLM_API_KEY` — GroqCloud API key (`gsk_...`)
- `LLM_BASE_URL` — `https://api.groq.com/openai/v1`
- `LLM_MODEL` — `openai/gpt-oss-20b`
- `EMBEDDING_MODEL` — `BAAI/bge-small-en-v1.5`
- `RERANKER_MODEL` — `cross-encoder/ms-marco-MiniLM-L-6-v2`
- `USE_RERANKER` — `true` (default) or `false`

## Endpoints
- `POST /api/v1/ask` (`engineer`, `operator`) — grounded cited answer or explicit refusal
- `GET /api/v1/ask/stream?question=...` (`engineer`, `operator`) — verified SSE stream
- `GET /api/v1/documents` (`engineer`, `admin`) — list indexed documents with lifecycle status
- `POST /api/v1/documents` (`admin`) — idempotently ingest a new document or amendment (supersedes older versions)
- `GET /health`, `GET /ready`, `GET /model-info`, `GET /index-info`, `GET /metrics` (public operational routes)

## Known Limits
- The 9 supplied PDFs are synthetic fictional training documents; numbers are not real regulatory standards.
- Exact FAISS `IndexFlatIP` + in-memory BM25 is ideal for small-to-medium SOP corpora (<10k chunks); scaling to 100k+ documents would swap only `app/repositories/index_store.py` to `pgvector` (HNSW) + PostgreSQL `tsvector`.
