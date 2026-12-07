"""Structure-aware chunking by document section/clause with token cap and overlap.

Preserves exact section_path and page number on every chunk so citations are verifiable.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.services.parser import ParsedDocument

# Matches top-level section headings like "1. Purpose", "2. Immediate actions", "3. Defects and actions"
SECTION_HEADING_RE = re.compile(r"^(?P<num>\d+)\.\s+(?P<heading>[A-Z][^\n]{1,90})$")
# Matches sub-clauses like "1.1 ...", "2.2 ..."
CLAUSE_RE = re.compile(r"^(?P<num>\d+\.\d+)\s+")


@dataclass(frozen=True)
class DocumentChunk:
    chunk_id: str
    doc_id: str
    document: str  # Human-readable citation label (e.g. "SOP-02 Feeder Trip Response (v2.0)")
    title: str
    version: str
    effective: str
    status: str  # "current" | "superseded"
    doc_type: str
    section: str  # Section heading / path (e.g. "2. Immediate actions")
    page: int
    text: str
    token_count: int
    checksum: str


def estimate_tokens(text: str) -> int:
    """Fast whitespace/punctuation token estimator (~1.3 tokens per word)."""
    words = re.findall(r"\w+|[^\w\s]", text)
    return len(words)


def _split_oversized_section(
    section_text: str,
    target_tokens: int,
    overlap_tokens: int,
) -> list[str]:
    """Split a long section on clause/line boundaries respecting target_tokens and overlap."""
    if estimate_tokens(section_text) <= target_tokens:
        return [section_text.strip()]

    lines = [ln.strip() for ln in section_text.split("\n") if ln.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0

    for line in lines:
        line_tokens = estimate_tokens(line)
        # If a single line exceeds target_tokens, split it by sentences.
        if line_tokens > target_tokens:
            sentences = re.split(r"(?<=[.!?])\s+", line)
            for sent in sentences:
                s_tok = estimate_tokens(sent)
                if current and current_tokens + s_tok > target_tokens:
                    chunks.append("\n".join(current).strip())
                    # Carry overlap from tail of previous chunk
                    overlap_buf: list[str] = []
                    ov_tok = 0
                    for prev in reversed(current):
                        pt = estimate_tokens(prev)
                        if ov_tok + pt <= overlap_tokens:
                            overlap_buf.insert(0, prev)
                            ov_tok += pt
                        else:
                            break
                    current = overlap_buf
                    current_tokens = ov_tok
                current.append(sent)
                current_tokens += s_tok
            continue

        if current and current_tokens + line_tokens > target_tokens:
            chunks.append("\n".join(current).strip())
            overlap_buf = []
            ov_tok = 0
            for prev in reversed(current):
                pt = estimate_tokens(prev)
                if ov_tok + pt <= overlap_tokens:
                    overlap_buf.insert(0, prev)
                    ov_tok += pt
                else:
                    break
            current = overlap_buf
            current_tokens = ov_tok

        current.append(line)
        current_tokens += line_tokens

    if current:
        chunks.append("\n".join(current).strip())

    return [c for c in chunks if c]


def chunk_document(
    doc: ParsedDocument,
    target_tokens: int = 400,
    overlap_tokens: int = 50,
) -> list[DocumentChunk]:
    """Split a ParsedDocument into structure-aware chunks keeping section_path and page."""
    chunks: list[DocumentChunk] = []
    current_section = "General"

    for page in doc.pages:
        lines = [ln.strip() for ln in page.text.split("\n") if ln.strip()]
        # Group lines on this page into (section_name, body_lines)
        sections: list[tuple[str, list[str]]] = []
        buf_lines: list[str] = []
        buf_section = current_section

        for line in lines:
            # Skip standalone title repeated at top of page 1
            if page.page_number == 1 and line.lower() == doc.title.lower():
                continue
            m = SECTION_HEADING_RE.match(line)
            if m and not CLAUSE_RE.match(line):
                if buf_lines:
                    sections.append((buf_section, buf_lines))
                    buf_lines = []
                buf_section = f"{m.group('num')}. {m.group('heading').strip()}"
                current_section = buf_section
                buf_lines.append(buf_section)
            else:
                buf_lines.append(line)

        if buf_lines:
            sections.append((buf_section, buf_lines))

        for sec_name, sec_lines in sections:
            raw_sec = "\n".join(sec_lines).strip()
            if not raw_sec:
                continue
            pieces = _split_oversized_section(
                raw_sec,
                target_tokens=target_tokens,
                overlap_tokens=overlap_tokens,
            )
            for idx, piece in enumerate(pieces):
                # Prefix with document + section context so embeddings capture full provenance
                enriched = f"[{doc.doc_id} v{doc.version} | {doc.title} | {sec_name}]\n{piece}"
                cid_src = f"{doc.doc_id}:{doc.version}:{page.page_number}:{sec_name}:{idx}:{piece}"
                chunk_id = hashlib.sha256(cid_src.encode("utf-8")).hexdigest()[:16]
                chunks.append(
                    DocumentChunk(
                        chunk_id=chunk_id,
                        doc_id=doc.doc_id,
                        document=doc.display_document,
                        title=doc.title,
                        version=doc.version,
                        effective=doc.effective,
                        status=doc.status,
                        doc_type=doc.doc_type,
                        section=sec_name,
                        page=page.page_number,
                        text=enriched,
                        token_count=estimate_tokens(enriched),
                        checksum=doc.checksum,
                    )
                )

    return chunks
