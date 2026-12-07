"""FAISS (dense) + BM25 (lexical) hybrid index repository with persistence.

Encapsulates all storage details behind a clean repository interface so storage
can move to pgvector + Postgres FTS without changing retrieval/RAG logic.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from rank_bm25 import BM25Okapi

from app.core import config
from app.repositories.embedder import Embedder
from app.services.chunker import DocumentChunk, chunk_document
from app.services.parser import ParsedDocument, parse_documents_dir

TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def tokenize_lexical(text: str) -> list[str]:
    """Tokenize text while preserving decimal clause/version identifiers like 2.1 or v2.0."""
    return TOKEN_RE.findall(text.lower())


class HybridIndexStore:
    """In-memory + disk-persisted FAISS IndexFlatIP + BM25Okapi + document manifest."""

    def __init__(
        self,
        embedder: Embedder,
        index_dir: Path = config.INDEX_DIR,
        index_version: str = config.INDEX_VERSION,
        chunk_target_tokens: int = config.CHUNK_TARGET_TOKENS,
        chunk_overlap_tokens: int = config.CHUNK_OVERLAP_TOKENS,
    ) -> None:
        self.embedder = embedder
        self.index_dir = Path(index_dir)
        self.index_version = index_version
        self.chunk_target_tokens = chunk_target_tokens
        self.chunk_overlap_tokens = chunk_overlap_tokens

        self.documents: list[dict[str, Any]] = []
        self.chunks: list[DocumentChunk] = []
        self._embeddings: np.ndarray = np.zeros((0, embedder.dim), dtype=np.float32)
        self._faiss_index: faiss.IndexFlatIP = faiss.IndexFlatIP(embedder.dim)
        self._bm25: BM25Okapi | None = None

    @property
    def is_ready(self) -> bool:
        return len(self.chunks) > 0 and self._bm25 is not None

    def _rebuild_search_structures(self) -> None:
        dim = self.embedder.dim
        self._faiss_index = faiss.IndexFlatIP(dim)
        if not self.chunks:
            self._embeddings = np.zeros((0, dim), dtype=np.float32)
            self._bm25 = None
            return

        texts = [c.text for c in self.chunks]
        self._embeddings = self.embedder.embed(texts)
        self._faiss_index.add(self._embeddings)
        corpus_tokens = [tokenize_lexical(t) for t in texts]
        self._bm25 = BM25Okapi(corpus_tokens)

    def build_from_documents(self, docs: list[ParsedDocument]) -> None:
        """Index a full list of ParsedDocuments from scratch."""
        self.documents = []
        self.chunks = []
        for doc in docs:
            doc_chunks = chunk_document(
                doc,
                target_tokens=self.chunk_target_tokens,
                overlap_tokens=self.chunk_overlap_tokens,
            )
            self.documents.append(
                {
                    "doc_id": doc.doc_id,
                    "title": doc.title,
                    "version": doc.version,
                    "effective": doc.effective,
                    "status": doc.status,
                    "doc_type": doc.doc_type,
                    "source_file": doc.source_file,
                    "pages": len(doc.pages),
                    "chunk_count": len(doc_chunks),
                    "checksum": doc.checksum,
                }
            )
            self.chunks.extend(doc_chunks)
        self._rebuild_search_structures()

    def build_from_dir(self, docs_dir: Path = config.DOCS_DIR) -> None:
        """Parse all PDFs in docs_dir and build the hybrid index."""
        docs = parse_documents_dir(docs_dir)
        self.build_from_documents(docs)

    def add_or_amend_document(self, doc: ParsedDocument) -> dict[str, Any]:
        """Ingest a new document or newer version, marking older versions of doc_id superseded."""
        # Idempotency check: same (doc_id, version, checksum) already indexed -> return existing
        for existing in self.documents:
            if (
                existing["doc_id"] == doc.doc_id
                and existing["version"] == doc.version
                and existing["checksum"] == doc.checksum
            ):
                return existing

        # If adding a current version of an existing doc_id, mark older current versions superseded
        if doc.status == "current":
            for existing in self.documents:
                if existing["doc_id"] == doc.doc_id and existing["version"] != doc.version:
                    existing["status"] = "superseded"
            self.chunks = [
                DocumentChunk(**{**asdict(c), "status": "superseded"})
                if (c.doc_id == doc.doc_id and c.version != doc.version)
                else c
                for c in self.chunks
            ]

        # Replace any prior chunks with same (doc_id, version)
        self.documents = [
            d for d in self.documents
            if not (d["doc_id"] == doc.doc_id and d["version"] == doc.version)
        ]
        self.chunks = [
            c for c in self.chunks
            if not (c.doc_id == doc.doc_id and c.version == doc.version)
        ]

        new_chunks = chunk_document(
            doc,
            target_tokens=self.chunk_target_tokens,
            overlap_tokens=self.chunk_overlap_tokens,
        )
        record = {
            "doc_id": doc.doc_id,
            "title": doc.title,
            "version": doc.version,
            "effective": doc.effective,
            "status": doc.status,
            "doc_type": doc.doc_type,
            "source_file": doc.source_file,
            "pages": len(doc.pages),
            "chunk_count": len(new_chunks),
            "checksum": doc.checksum,
        }
        self.documents.append(record)
        self.chunks.extend(new_chunks)
        self._rebuild_search_structures()
        self.save()
        return record

    def save(self) -> None:
        """Persist FAISS index, chunks, embeddings, and manifest to index_dir."""
        self.index_dir.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self._faiss_index, str(self.index_dir / "vectors.faiss"))
        np.save(str(self.index_dir / "embeddings.npy"), self._embeddings)
        meta = {
            "index_version": self.index_version,
            "embedding_model": self.embedder.model_name,
            "embedding_dim": self.embedder.dim,
            "chunk_target_tokens": self.chunk_target_tokens,
            "chunk_overlap_tokens": self.chunk_overlap_tokens,
            "documents": self.documents,
            "chunks": [asdict(c) for c in self.chunks],
        }
        (self.index_dir / "manifest.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def load(self) -> bool:
        """Load persisted index from index_dir if compatible with current embedder."""
        manifest_path = self.index_dir / "manifest.json"
        faiss_path = self.index_dir / "vectors.faiss"
        emb_path = self.index_dir / "embeddings.npy"
        if not (manifest_path.exists() and faiss_path.exists() and emb_path.exists()):
            return False

        meta = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (
            meta.get("embedding_model") != self.embedder.model_name
            or int(meta.get("embedding_dim", -1)) != self.embedder.dim
        ):
            return False

        self.index_version = meta.get("index_version", self.index_version)
        self.chunk_target_tokens = int(meta.get("chunk_target_tokens", self.chunk_target_tokens))
        self.chunk_overlap_tokens = int(meta.get("chunk_overlap_tokens", self.chunk_overlap_tokens))
        self.documents = meta.get("documents", [])
        self.chunks = [DocumentChunk(**c) for c in meta.get("chunks", [])]
        self._faiss_index = faiss.read_index(str(faiss_path))
        self._embeddings = np.load(str(emb_path))
        if self.chunks:
            self._bm25 = BM25Okapi([tokenize_lexical(c.text) for c in self.chunks])
        return self.is_ready

    def _matches_filters(self, chunk: DocumentChunk, filters: dict[str, Any] | None) -> bool:
        filters = filters or {}
        include_superseded = bool(filters.get("include_superseded", False))
        if not include_superseded and chunk.status != "current":
            return False
        if filters.get("doc_id") and chunk.doc_id.upper() != str(filters["doc_id"]).upper():
            return False
        if filters.get("doc_type") and chunk.doc_type.upper() != str(filters["doc_type"]).upper():
            return False
        if filters.get("version") and chunk.version != str(filters["version"]).lstrip("vV"):
            return False
        return True

    def search_dense(
        self,
        query: str,
        top_k: int = config.DENSE_TOP_K,
        filters: dict[str, Any] | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """Exact cosine similarity search over FAISS IndexFlatIP with metadata pre-filtering."""
        if not self.chunks:
            return []
        q_vec = self.embedder.embed([query])
        # Search all chunks (tiny corpus) or top_k*4 then filter strictly by lifecycle/metadata
        fetch_k = min(len(self.chunks), max(top_k * 4, 40))
        scores, indices = self._faiss_index.search(q_vec, fetch_k)
        results: list[tuple[DocumentChunk, float]] = []
        for idx, score in zip(indices[0], scores[0]):
            if idx < 0 or idx >= len(self.chunks):
                continue
            chunk = self.chunks[int(idx)]
            if self._matches_filters(chunk, filters):
                results.append((chunk, float(score)))
                if len(results) >= top_k:
                    break
        return results

    def search_bm25(
        self,
        query: str,
        top_k: int = config.BM25_TOP_K,
        filters: dict[str, Any] | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """BM25 keyword search with lifecycle/metadata filtering."""
        if not self.chunks or self._bm25 is None:
            return []
        q_tokens = tokenize_lexical(query)
        if not q_tokens:
            return []
        raw_scores = self._bm25.get_scores(q_tokens)
        ranked = sorted(
            (
                (self.chunks[i], float(raw_scores[i]))
                for i in range(len(self.chunks))
                if raw_scores[i] > 0.0 and self._matches_filters(self.chunks[i], filters)
            ),
            key=lambda x: x[1],
            reverse=True,
        )
        return ranked[:top_k]

    def summary(self) -> dict[str, int]:
        current = sum(1 for d in self.documents if d.get("status") == "current")
        superseded = sum(1 for d in self.documents if d.get("status") == "superseded")
        return {
            "total_documents": len(self.documents),
            "current_documents": current,
            "superseded_documents": superseded,
            "total_chunks": len(self.chunks),
        }
