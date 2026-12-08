"""PDF parsing, header/footer removal, table extraction, and metadata extraction.

Pure functions operating on PDF files or raw bytes/text (no FastAPI imports).
Preserves page numbers, section headings, clause boundaries, and tables.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import pymupdf as fitz  # PyMuPDF

HEADER_PATTERNS = (
    re.compile(r"^GridSense Distribution Co\.\s*\|.*$", re.IGNORECASE),
)
FOOTER_PATTERNS = (
    re.compile(r"^Fictional training document\..*$", re.IGNORECASE),
    re.compile(r"^Page\s+\d+\s*(of\s+\d+)?$", re.IGNORECASE),
)
METADATA_BANNER_RE = re.compile(
    r"Document\s+(?P<doc_id>[A-Z]+-\d+)\s*\|\s*Version\s+(?P<version>[\d.]+)\s*\|\s*"
    r"Effective\s+(?P<effective>\d{4}-\d{2}-\d{2})\s*\|\s*Status:\s*(?P<status>.+)",
    re.IGNORECASE,
)
FILENAME_META_RE = re.compile(
    r"^(?P<doc_id>[A-Z]+-\d+)_(?P<slug>.+?)(?:_v(?P<version>[\d.]+))?(?:_(?P<superseded>SUPERSEDED))?\.pdf$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedPage:
    page_number: int
    text: str


@dataclass(frozen=True)
class ParsedDocument:
    doc_id: str
    title: str
    version: str
    effective: str
    status: str  # "current" | "superseded"
    doc_type: str  # "SOP" | "STD" | "GUIDE" | ...
    source_file: str
    checksum: str
    pages: list[ParsedPage] = field(default_factory=list)

    @property
    def display_document(self) -> str:
        """Canonical document identifier used in citations (never leaks 'superseded' on current)."""
        return f"{self.doc_id} {self.title} (v{self.version})"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _repair_hyphenation(text: str) -> str:
    """Rejoin words split across lines with a trailing hyphen."""
    return re.sub(r"([A-Za-z])-\n([A-Za-z])", r"\1\2", text)


def _clean_page_lines(raw_text: str) -> str:
    """Remove repeated headers/footers and normalise whitespace while keeping line structure."""
    text = _repair_hyphenation(raw_text.replace("\r\n", "\n"))
    cleaned: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if any(p.match(stripped) for p in HEADER_PATTERNS):
            continue
        if any(p.match(stripped) for p in FOOTER_PATTERNS):
            continue
        cleaned.append(stripped)
    return "\n".join(cleaned)


def _format_table_markdown(rows: list[list[str | None]]) -> str:
    """Convert extracted PDF table cells into a compact Markdown table."""
    clean_rows: list[list[str]] = []
    for row in rows:
        cells = [re.sub(r"\s+", " ", (c or "").strip()) for c in row]
        if any(cells):
            clean_rows.append(cells)
    if len(clean_rows) < 2:
        return ""
    header = clean_rows[0]
    sep = ["---"] * len(header)
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for r in clean_rows[1:]:
        padded = r + [""] * max(0, len(header) - len(r))
        lines.append("| " + " | ".join(padded[: len(header)]) + " |")
    return "\n".join(lines)


def _extract_page_text_with_tables(page: fitz.Page) -> str:
    """Extract clean page text, replacing detected table regions with Markdown tables."""
    tables_md: list[str] = []
    table_rects: list[fitz.Rect] = []
    try:
        found = page.find_tables()
        for tbl in found.tables:
            md = _format_table_markdown(tbl.extract())
            if md:
                tables_md.append(md)
                table_rects.append(fitz.Rect(tbl.bbox))
    except Exception:
        # Table extraction is best-effort; fall back to standard text extraction.
        tables_md = []
        table_rects = []

    if not table_rects:
        return _clean_page_lines(page.get_text("text"))

    # Keep non-table text blocks in reading order, then splice tables cleanly.
    blocks = page.get_text("blocks")
    blocks.sort(key=lambda b: (round(b[1], 1), round(b[0], 1)))
    parts: list[str] = []
    inserted_tables: set[int] = set()
    for blk in blocks:
        blk_rect = fitz.Rect(blk[:4])
        blk_text = blk[4] if len(blk) > 4 else ""
        overlapping_idx = None
        for idx, trect in enumerate(table_rects):
            if blk_rect.intersects(trect):
                overlapping_idx = idx
                break
        if overlapping_idx is not None:
            if overlapping_idx not in inserted_tables:
                parts.append(tables_md[overlapping_idx])
                inserted_tables.add(overlapping_idx)
            continue
        cleaned = _clean_page_lines(blk_text)
        if cleaned:
            parts.append(cleaned)

    for idx, md in enumerate(tables_md):
        if idx not in inserted_tables:
            parts.append(md)

    return "\n".join(parts)


def _infer_metadata(
    first_page_text: str,
    filename: str,
    overrides: dict[str, str] | None = None,
) -> tuple[str, str, str, str, str, str]:
    """Extract (doc_id, title, version, effective, status, doc_type) from banner + filename."""
    overrides = overrides or {}
    lines = [ln.strip() for ln in first_page_text.split("\n") if ln.strip()]

    doc_id = ""
    title = ""
    version = "1.0"
    effective = "2024-01-01"
    status = "current"

    # 1) Try banner line inside PDF
    for i, line in enumerate(lines[:6]):
        m = METADATA_BANNER_RE.search(line)
        if m:
            doc_id = m.group("doc_id").upper()
            version = m.group("version").strip()
            effective = m.group("effective").strip()
            raw_status = m.group("status").strip().lower()
            status = "superseded" if ("superseded" in raw_status or "withdrawn" in raw_status) else "current"
            if i > 0 and not lines[i - 1].startswith("1."):
                title = lines[i - 1].strip()
            break

    # 2) Fall back to filename conventions
    fm = FILENAME_META_RE.match(Path(filename).name)
    if fm:
        doc_id = doc_id or fm.group("doc_id").upper()
        if not title:
            title = fm.group("slug").replace("_", " ").title()
        if fm.group("version") and version == "1.0":
            version = fm.group("version")
        if fm.group("superseded"):
            status = "superseded"

    doc_id = (overrides.get("doc_id") or doc_id or Path(filename).stem.upper()).strip()
    title = (overrides.get("title") or title or Path(filename).stem.replace("_", " ").title()).strip()
    version = (overrides.get("version") or version).strip().lstrip("vV")
    effective = (overrides.get("effective") or effective).strip()
    status = (overrides.get("status") or status).strip().lower()
    if status not in {"current", "superseded"}:
        status = "current"

    doc_type = overrides.get("doc_type") or (doc_id.split("-")[0] if "-" in doc_id else "DOC")
    return doc_id, title, version, effective, status, doc_type.upper()


def parse_pdf_bytes(
    pdf_bytes: bytes,
    source_name: str,
    overrides: dict[str, str] | None = None,
) -> ParsedDocument:
    """Parse a PDF from raw bytes into a structured ParsedDocument."""
    checksum = _sha256_bytes(pdf_bytes)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        pages: list[ParsedPage] = []
        for idx, page in enumerate(doc, start=1):
            text = _extract_page_text_with_tables(page)
            if text.strip():
                pages.append(ParsedPage(page_number=idx, text=text))
    finally:
        doc.close()

    first_text = pages[0].text if pages else ""
    doc_id, title, version, effective, status, doc_type = _infer_metadata(
        first_text, source_name, overrides=overrides
    )

    # Strip the title & banner line from page 1 body so chunks focus on clauses
    cleaned_pages: list[ParsedPage] = []
    for p in pages:
        body = p.text
        if p.page_number == 1:
            body_lines = [
                ln for ln in body.split("\n")
                if not METADATA_BANNER_RE.search(ln)
            ]
            body = "\n".join(body_lines).strip()
        cleaned_pages.append(ParsedPage(page_number=p.page_number, text=body))

    return ParsedDocument(
        doc_id=doc_id,
        title=title,
        version=version,
        effective=effective,
        status=status,
        doc_type=doc_type,
        source_file=Path(source_name).name,
        checksum=checksum,
        pages=cleaned_pages,
    )


def parse_pdf_file(path: Path, overrides: dict[str, str] | None = None) -> ParsedDocument:
    """Read and parse a single PDF file from disk (read-only)."""
    return parse_pdf_bytes(path.read_bytes(), source_name=path.name, overrides=overrides)


def parse_plain_text(
    text: str,
    doc_id: str,
    title: str,
    version: str,
    effective: str,
    status: str = "current",
    doc_type: str = "SOP",
) -> ParsedDocument:
    """Wrap raw plain text (e.g. from POST /documents) as a ParsedDocument."""
    raw = text.strip().encode("utf-8")
    return ParsedDocument(
        doc_id=doc_id.upper(),
        title=title.strip(),
        version=version.strip().lstrip("vV"),
        effective=effective.strip(),
        status=status.lower(),
        doc_type=doc_type.upper(),
        source_file=f"{doc_id.upper()}_v{version}.txt",
        checksum=_sha256_bytes(raw),
        pages=[ParsedPage(page_number=1, text=_clean_page_lines(text))],
    )


def parse_documents_dir(docs_dir: Path) -> list[ParsedDocument]:
    """Parse all PDFs in a directory in deterministic sorted order."""
    if not docs_dir.exists():
        return []
    pdfs: Iterable[Path] = sorted(docs_dir.glob("*.pdf"))
    return [parse_pdf_file(p) for p in pdfs]
