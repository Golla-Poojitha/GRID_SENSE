# Model, index or prompt card

**Name and version:** `knowledge-idx-v1` / `rag-prompt-v1.0`  
**Squad:** Knowledge (Member D)  
**Purpose and intended users:** Provide control-room operators, field engineers, and the Operations Agent with fast, page-cited answers from current GridSense SOPs, standards, and maintenance guides, refusing whenever evidence is insufficient.

## Data
- **Sources:** 9 fictional PDF documents in `data/raw/documents/` (`SOP-01`, `SOP-02 v1.0 SUPERSEDED`, `SOP-02 v2.0`, `SOP-03 v1.1`, `SOP-04`, `SOP-05`, `SOP-06`, `STD-01`, `GUIDE-01`) plus three checked-in Agentic Markdown guides in `services/knowledge/docs/` (Operations Skills Runbook, Operations Q&A, and Safety Guardrails).
- **Cleaning:** PyMuPDF page extraction; repeated headers/footers stripped; hyphenation repaired; tables preserved as Markdown (`GUIDE-01`); lifecycle metadata (`status = current | superseded`) extracted from document banner and filename.
- **Known limits (from `data/DATA_CARD.md`):** Documents are fictional training texts; numerical standards are not real utility regulations.

## Method
- **Chunking:** Structure-aware split by numbered section headings with a 400-token cap and 50-token overlap. The existing retrieval evaluation below covers the original 9 PDFs; the three curated Agentic guides are indexed at startup and do not change those evaluation results.
- **Retrieval:** Hybrid dense (`BAAI/bge-small-en-v1.5`, L2-normalized, FAISS `IndexFlatIP`) + lexical (`BM25Okapi`) fused via RRF ($k=60$), reranked with `cross-encoder/ms-marco-MiniLM-L-6-v2`. Superseded documents are excluded before retrieval by default.
- **Generation & Verification:** GroqCloud (`openai/gpt-oss-20b`, `temperature=0.0`) instructed via XML-delimited `<untrusted_evidence>` blocks, followed by a deterministic Python verification gate checking citation existence, lifecycle status, secret-leakage patterns, and lexical grounding.

## Evaluation
Measured on `services/knowledge/eval/questions_45.jsonl` (37 answerable across exact-clause, paraphrase, multi-hop, and superseded-trap buckets; 8 unanswerable across out-of-corpus and prompt-injection buckets):
- **Hybrid + Rerank Retrieval:** Hit@1 = **0.9459**, Hit@3 = **1.0000**, Hit@5 = **1.0000**, MRR = **0.9685** (beats `bm25_only` MRR 0.9527 and `dense_only` MRR 0.9595).
- **End-to-End (offline deterministic stub baseline):** Refusal accuracy = **1.0000** (45/45), Citation correctness = **0.9730** (36/37), Superseded leaks = **0**.
- **Failure analysis:** The single miss (`Q26`, multi-hop across `SOP-01` and `SOP-03`) was a **generation limitation** of the offline extractive stub selecting only one passage; retrieval had both passages in top-3.

## Limits and failure modes
- Must never be used as operational dispatch authorization; it provides cited procedure text only.
- Cannot answer questions outside the ingested corpus (e.g., tariffs, live telemetry, personnel data) and intentionally refuses them.
- Cross-encoder reranking is English-centric; mixed-language queries rely more heavily on dense/keyword overlap.

## Operation
- **Versioning:** `INDEX_VERSION` and `PROMPT_VERSION` are returned on every `/ask` response and on `/model-info`.
- **Amendments:** `POST /api/v1/documents` (admin-only) idempotently ingests new versions and marks older versions of the same `doc_id` as `superseded`.
- **Monitoring & Rollback:** `/health`, `/ready`, `/metrics` (request outcomes, refusal reasons, latency). Rollback by restoring the prior persisted `index/` snapshot and restarting the container.
