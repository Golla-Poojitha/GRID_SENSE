"""Document inventory and ingestion endpoints: GET /api/v1/documents and POST /api/v1/documents."""
from __future__ import annotations

import base64
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core import config
from app.core.metrics import INGEST_REQUESTS
from app.core.security import require_role
from app.schemas.knowledge import DocIn, DocListOut, DocOut
from app.services.parser import parse_pdf_bytes, parse_pdf_file, parse_plain_text

router = APIRouter(prefix="/documents", tags=["documents"])


def _derive_doc_id(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", title.upper()).strip("-")
    return slug[:24] or "DOC-CUSTOM"


@router.get("", response_model=DocListOut)
def list_documents(
    request: Request,
    _user: dict = Depends(require_role("engineer", "admin")),
):
    """List all indexed documents with version, effective date, and lifecycle status."""
    store = getattr(request.app.state, "index_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Knowledge index is not ready")
    return {"items": [DocOut(**d) for d in store.documents]}


@router.post("", response_model=DocOut, status_code=201)
def ingest_document(
    body: DocIn,
    request: Request,
    _user: dict = Depends(require_role("admin")),
):
    """Ingest a new document or amendment (marks older versions of the same doc_id superseded)."""
    store = getattr(request.app.state, "index_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Knowledge index is not ready")

    doc_id = (body.doc_id or _derive_doc_id(body.title)).upper()
    overrides = {
        "doc_id": doc_id,
        "title": body.title,
        "version": body.version,
        "effective": body.effective,
        "status": body.status,
        "doc_type": body.doc_type,
    }

    if body.content_base64:
        try:
            raw_bytes = base64.b64decode(body.content_base64, validate=True)
        except Exception:
            raise HTTPException(status_code=422, detail="Invalid base64 content")
        parsed = parse_pdf_bytes(raw_bytes, source_name=f"{doc_id}_v{body.version}.pdf", overrides=overrides)
    elif body.source_path:
        # Restrict source_path strictly to DOCS_DIR to prevent path traversal
        candidate = (config.DOCS_DIR / Path(body.source_path).name).resolve()
        if not candidate.exists() or candidate.parent != config.DOCS_DIR.resolve():
            raise HTTPException(status_code=404, detail="Source document not found in corpus directory")
        parsed = parse_pdf_file(candidate, overrides=overrides)
    elif body.text:
        parsed = parse_plain_text(
            text=body.text,
            doc_id=doc_id,
            title=body.title,
            version=body.version,
            effective=body.effective,
            status=body.status,
            doc_type=body.doc_type,
        )
    else:
        # Allow metadata-only registration for contract compatibility when text is absent
        parsed = parse_plain_text(
            text=f"1. Summary\n1.1 {body.title} (version {body.version}, effective {body.effective}).",
            doc_id=doc_id,
            title=body.title,
            version=body.version,
            effective=body.effective,
            status=body.status,
            doc_type=body.doc_type,
        )

    record = store.add_or_amend_document(parsed)
    INGEST_REQUESTS.inc()
    return DocOut(**record)
