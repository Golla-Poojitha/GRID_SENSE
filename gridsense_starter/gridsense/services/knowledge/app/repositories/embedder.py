"""Embedding and cross-encoder reranker adapters.

Vectors are always L2-normalized so inner product (FAISS IndexFlatIP) equals cosine similarity.
Includes a deterministic offline hash embedder for fast unit tests without model downloads.
"""
from __future__ import annotations

import hashlib
import re
from typing import Protocol, Sequence

import numpy as np

from app.core import config


class Embedder(Protocol):
    dim: int
    model_name: str

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        """Return float32 L2-normalized matrix of shape (len(texts), dim)."""
        ...


class Reranker(Protocol):
    model_name: str

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """Return relevance logits for each (query, passage) pair."""
        ...


def _l2_normalize(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return (mat / norms).astype(np.float32)


class SentenceTransformerEmbedder:
    """Local HuggingFace sentence-transformers embedder (CPU-friendly)."""

    def __init__(self, model_name: str = config.EMBEDDING_MODEL) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self._model = SentenceTransformer(model_name)
        self.dim = int(self._model.get_sentence_embedding_dimension())

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        vecs = self._model.encode(
            list(texts),
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.asarray(vecs, dtype=np.float32)


class DeterministicHashEmbedder:
    """Zero-dependency hashed bag-of-ngrams embedder for offline unit tests."""

    def __init__(self, dim: int = 256, model_name: str = "hash-ngram-256") -> None:
        self.dim = dim
        self.model_name = model_name

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        mat = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row_idx, text in enumerate(texts):
            tokens = re.findall(r"[a-z0-9]+", text.lower())
            # Unigrams + bigrams for better phrase recall
            feats = list(tokens) + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
            for feat in feats:
                digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
                h = int.from_bytes(digest, "little")
                bucket = h % self.dim
                sign = 1.0 if (h >> 63) == 0 else -1.0
                mat[row_idx, bucket] += sign
        return _l2_normalize(mat)


class CrossEncoderReranker:
    """Local cross-encoder that scores (query, passage) pairs jointly."""

    def __init__(self, model_name: str = config.RERANKER_MODEL) -> None:
        from sentence_transformers import CrossEncoder

        self.model_name = model_name
        self._model = CrossEncoder(model_name)

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        pairs = [(query, p) for p in passages]
        scores = self._model.predict(pairs, show_progress_bar=False)
        return [float(s) for s in scores]


def build_embedder(backend: str | None = None, model_name: str | None = None) -> Embedder:
    """Factory selecting sentence-transformers or deterministic hash backend."""
    chosen = (backend or config.EMBEDDING_BACKEND).lower()
    if chosen == "hash":
        return DeterministicHashEmbedder()
    return SentenceTransformerEmbedder(model_name or config.EMBEDDING_MODEL)


def build_reranker(enabled: bool | None = None, model_name: str | None = None) -> Reranker | None:
    """Factory returning a CrossEncoderReranker when enabled, else None."""
    use = config.USE_RERANKER if enabled is None else enabled
    if not use:
        return None
    if config.EMBEDDING_BACKEND.lower() == "hash":
        return None
    return CrossEncoderReranker(model_name or config.RERANKER_MODEL)
