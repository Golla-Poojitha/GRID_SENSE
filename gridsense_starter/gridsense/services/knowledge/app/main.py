"""FastAPI application factory and lifespan for the GridSense Knowledge (RAG) service."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.ask import router as ask_router
from app.api.v1.chat import router as chat_router
from app.api.v1.documents import router as documents_router
from app.api.v1.health import router as health_router
from app.core import config
from app.core.errors import register_error_handlers
from app.core.logging import RequestContextMiddleware
from app.repositories.embedder import build_embedder, build_reranker
from app.repositories.chat_store import ChatStore
from app.repositories.index_store import HybridIndexStore
from app.services.llm_client import build_llm_client
from app.services.curated_docs import seed_curated_documents


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load embedder, reranker, LLM client, and hybrid index ONCE at startup."""
    embedder = build_embedder()
    reranker = build_reranker()
    llm_client = build_llm_client()

    store = HybridIndexStore(
        embedder=embedder,
        index_dir=config.INDEX_DIR,
        index_version=config.INDEX_VERSION,
        chunk_target_tokens=config.CHUNK_TARGET_TOKENS,
        chunk_overlap_tokens=config.CHUNK_OVERLAP_TOKENS,
    )
    if not store.load():
        # Auto-build from DOCS_DIR on first boot so `docker compose up` requires zero manual steps
        store.build_from_dir(config.DOCS_DIR)
    if store.is_ready:
        # Keep maintained Agentic skills guidance in the same hybrid index as the operating PDFs.
        seed_curated_documents(store)
        store.save()

    app.state.embedder = embedder
    app.state.reranker = reranker
    app.state.llm_client = llm_client
    app.state.index_store = store
    app.state.chat_store = ChatStore(config.CHAT_DB_PATH)
    try:
        yield
    finally:
        app.state.index_store = None
        app.state.chat_store = None
        app.state.reranker = None
        app.state.embedder = None
        app.state.llm_client = None


def create_app() -> FastAPI:
    app = FastAPI(
        title="GridSense Knowledge API",
        version="1.0.0",
        description="Grounded RAG service over GridSense operating procedures, standards, and guides.",
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)

    app.include_router(health_router)
    app.include_router(ask_router, prefix="/api/v1")
    app.include_router(chat_router, prefix="/api/v1")
    app.include_router(documents_router, prefix="/api/v1")
    return app


app = create_app()
