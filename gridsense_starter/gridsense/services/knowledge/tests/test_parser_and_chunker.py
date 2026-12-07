"""Unit tests for PDF parsing, table preservation, metadata extraction, and structure-aware chunking."""
from __future__ import annotations

from app.core import config
from app.services.chunker import chunk_document
from app.services.parser import parse_documents_dir


def test_parse_all_nine_corpus_pdfs() -> None:
    docs = parse_documents_dir(config.DOCS_DIR)
    assert len(docs) == 9

    by_key = {(d.doc_id, d.version): d for d in docs}
    assert ("SOP-02", "1.0") in by_key
    assert ("SOP-02", "2.0") in by_key

    # Lifecycle check: SOP-02 v1.0 MUST be superseded; v2.0 MUST be current
    assert by_key[("SOP-02", "1.0")].status == "superseded"
    assert by_key[("SOP-02", "2.0")].status == "current"

    # All other 7 documents are current
    current_docs = [d for d in docs if d.status == "current"]
    assert len(current_docs) == 8

    # Headers & footers must be stripped from every page
    for d in docs:
        for p in d.pages:
            assert "GridSense Distribution Co." not in p.text
            assert "Fictional training document." not in p.text


def test_guide_01_preserves_markdown_table() -> None:
    docs = parse_documents_dir(config.DOCS_DIR)
    guide = next(d for d in docs if d.doc_id == "GUIDE-01")
    full_text = "\n".join(p.text for p in guide.pages)
    assert "Low oil level" in full_text
    assert "Silica gel saturated" in full_text
    assert "Hot connection" in full_text
    assert "5 ohms" in full_text


def test_structure_aware_chunking_preserves_sections_and_pages() -> None:
    docs = parse_documents_dir(config.DOCS_DIR)
    sop02_v2 = next(d for d in docs if d.doc_id == "SOP-02" and d.version == "2.0")
    chunks = chunk_document(sop02_v2, target_tokens=200, overlap_tokens=30)
    assert len(chunks) >= 4
    sections = {c.section for c in chunks}
    assert any("Immediate actions" in s for s in sections)
    assert any("Re-energisation" in s for s in sections)
    assert all(c.page >= 1 for c in chunks)
    assert all(c.status == "current" for c in chunks)
    assert all("superseded" not in c.document.lower() for c in chunks)
