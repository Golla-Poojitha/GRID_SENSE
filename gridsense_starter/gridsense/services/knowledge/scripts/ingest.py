"""Ingest operating PDFs and curated Agentic Markdown guides into the FAISS + BM25 hybrid index."""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running directly as `python scripts/ingest.py`
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import config
from app.repositories.embedder import build_embedder
from app.repositories.index_store import HybridIndexStore
from app.services.curated_docs import seed_curated_documents


def main() -> None:
    embedder = build_embedder()
    store = HybridIndexStore(
        embedder=embedder,
        index_dir=config.INDEX_DIR,
        index_version=config.INDEX_VERSION,
        chunk_target_tokens=config.CHUNK_TARGET_TOKENS,
        chunk_overlap_tokens=config.CHUNK_OVERLAP_TOKENS,
    )
    store.build_from_dir(config.DOCS_DIR)
    seed_curated_documents(store)
    store.save()
    print(
        json.dumps(
            {
                "status": "indexed",
                "docs_dir": str(config.DOCS_DIR),
                "index_dir": str(config.INDEX_DIR),
                "embedding_model": embedder.model_name,
                **store.summary(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
