"""Seed maintained Markdown guides into the persistent hybrid index."""
from __future__ import annotations

from app.core import config
from app.repositories.index_store import HybridIndexStore
from app.services.parser import parse_plain_text

CURATED_DOCUMENTS = {
    "AGENTIC-OPS-01.md": ("AGENTIC-OPS-01", "GridSense Agentic Operations Skills Runbook", "GUIDE"),
    "AGENTIC-OPS-QA-01.md": ("AGENTIC-OPS-QA-01", "GridSense Operations Agentic Q&A", "GUIDE"),
    "AGENTIC-SAFE-01.md": ("AGENTIC-SAFE-01", "GridSense Agentic AI Safety and Security Guardrails", "GUARDRAIL"),
}


def seed_curated_documents(store: HybridIndexStore) -> int:
    """Add or update the checked-in skills runbook and guardrails; return the number found."""
    count = 0
    for filename, (doc_id, title, doc_type) in CURATED_DOCUMENTS.items():
        path = config.CURATED_DOCS_DIR / filename
        if not path.is_file():
            continue
        parsed = parse_plain_text(
            text=path.read_text(encoding="utf-8"),
            doc_id=doc_id,
            title=title,
            version="1.0",
            effective="2026-12-09",
            status="current",
            doc_type=doc_type,
        )
        store.add_or_amend_document(parsed)
        count += 1
    return count
