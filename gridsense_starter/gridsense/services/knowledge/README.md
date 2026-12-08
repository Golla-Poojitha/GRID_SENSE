# services/knowledge — GridSense Knowledge (GenAI & Hybrid RAG)

Grounded retrieval-augmented generation service over GridSense operating procedures, standards, and maintenance guides (`data/raw/documents/*.pdf`) plus maintained Agentic Operations, Q&A, and Safety Markdown guides (`services/knowledge/docs/*.md`).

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
- **Agentic skills (`app/api/v1/ask.py`, `app/services/skill_runtime.py`, `console/src/features/knowledge/AgenticSkillsPanel.tsx`):** a permission-filtered skill catalog calls named Forecast, Anomaly, Platform, and Operations APIs. Operations triage asks for a clear issue and resolvable meter/area when missing; review loads current API evidence, and approve/reject requires a separate run-specific yes/no confirmation. Admin and Operator permissions come from the signed-in JWT and are rechecked by the gateway. The LLM may explain retrieved evidence and API results, but it cannot choose arbitrary tools, upload a local path, or bypass a service permission.
- **Dataset ingestion:** admins with `rawdata:manage` upload `meter_readings_raw_*.csv[.gz]` through the existing Platform multipart API. Platform performs content-hash deduplication, stores Bronze data, and queues challenger training; this is separate from indexing a CSV as a Knowledge document.
- **Reports:** the model report joins live Forecast summary/model metadata and Anomaly findings/model metadata. Results retain each source model version and include a caution that anomaly ranks are inspection signals, not proof of theft.
- **Operations:** triage creates a reviewable Agent run. Ticket creation or rejection remains a separate explicit decision request, checked against the signed-in actor and recorded by the Agent service.
- **Maintained Agentic guides:** `docs/AGENTIC-OPS-01.md` documents skill commands, required triage details, review, approval, rejection, and deletion. `docs/AGENTIC-OPS-QA-01.md` supplies reviewed Q&A on triage quality, decisions, tickets, natural-language replies, and index updates. `docs/AGENTIC-SAFE-01.md` defines strict RBAC, grounding, approval, prompt-injection, and secret-handling guardrails. Startup seeds all three current docs into the persistent hybrid index.
- **Triage deletion:** Admins and Operators can soft-delete a run from the Operations UI. The run leaves active views, while audit history and any existing ticket remain.
- **Chat:** `/app/repositories/chat_store.py` stores each account's transcript in SQLite under the persistent `knowledge-index` volume. History is isolated by JWT subject, survives sign-out/restart, and can be deleted by that account.
- **Q&A updates:** reviewed Q&A is indexed for retrieval. Admins can ingest more reviewed material through Knowledge & Agentic → Document corpus → Ingest / Amend Document or `POST /api/v1/documents`. This updates the hybrid index, not model weights; unreviewed chat is never automatically learned.

## Quickstart (Windows PowerShell, from `services/knowledge`)

```powershell
python -m pip install -r requirements-dev.txt
python scripts/ingest.py                                      # index 9 PDFs + 3 curated Agentic guides -> services/knowledge/index/
python -m pytest -q                                           # unit, API, guardrail & contract tests
python eval/run_eval.py --backend sentence_transformers --use-reranker --llm stub
python -m uvicorn app.main:app --reload --port 8003           # Swagger UI at http://127.0.0.1:8003/docs
python scripts/make_dev_token.py --role engineer              # local dev JWT (reads JWT_SECRET from .env)
```

## Environment Variables (`gridsense/.env`, never committed)
- `JWT_SECRET` — HS256 secret (32+ chars) shared with Platform
- `GROQ_API_KEY` — GroqCloud API key used for plain-text answers to general questions
- `KNOWLEDGE_LLM_PROVIDER` — `groq` by default; without a key the service uses the local deterministic fallback
- `LLM_API_KEY` — optional backwards-compatible key name
- `LLM_BASE_URL` — `https://api.groq.com/openai/v1`
- `LLM_MODEL` — `openai/gpt-oss-20b`
- `EMBEDDING_MODEL` — `BAAI/bge-small-en-v1.5`
- `RERANKER_MODEL` — `cross-encoder/ms-marco-MiniLM-L-6-v2`
- `USE_RERANKER` — `true` (default) or `false`

For Compose, set `GROQ_API_KEY` in the repository `.env`, then recreate the Knowledge service so it receives the key: from the `gridsense` directory run `docker compose -f infra/compose.yaml --profile apps up -d --build knowledge-api gateway`. Chat history is stored in the persistent `knowledge-index` volume and retains the latest 500 messages per user.

## Endpoints
- `POST /api/v1/ask` and `GET /api/v1/ask/stream?question=...` (accounts with `knowledge:ask`) — grounded cited answer or verified SSE stream
- `POST /api/v1/chat` — conversational answer; general questions use Groq, GridSense topics use guarded RAG
- `GET` and `DELETE /api/v1/chat/history` — read or clear only the signed-in account's persistent transcript
- `POST /api/v1/chat/events` — persist readable results from permission-checked skills
- `GET /api/v1/skills` (signed-in accounts with assistant permissions) — returns only skills allowed by effective RBAC permissions, including custom roles
- `GET /api/v1/reports/models` (accounts with both forecast and anomaly read scopes) — live model-aware forecast/anomaly report
- Existing `/api/v1/forecast/*`, `/api/v1/anomalies`, `/api/v1/triage`, `/api/v1/runs/*`, and `/api/v1/platform/datasets*` APIs — skill actions; Platform/Agent recheck permissions and approval rules
- `GET /api/v1/documents` (`engineer`, `admin`) — list indexed documents with lifecycle status
- `POST /api/v1/documents` (`admin`) — idempotently ingest a new document or amendment (supersedes older versions)
- `GET /health`, `GET /ready`, `GET /model-info`, `GET /index-info`, `GET /metrics` (public operational routes)

## Known Limits
- The 9 supplied PDFs are synthetic fictional training documents; numbers are not real regulatory standards.
- Exact FAISS `IndexFlatIP` + in-memory BM25 is ideal for small-to-medium SOP corpora (<10k chunks); scaling to 100k+ documents would swap only `app/repositories/index_store.py` to `pgvector` (HNSW) + PostgreSQL `tsvector`.
