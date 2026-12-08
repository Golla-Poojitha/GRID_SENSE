"""Shared pytest fixtures for fast, deterministic offline Knowledge API tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core import config
from app.main import create_app

TEST_SECRET = "gridsense-knowledge-test-secret-key-32bytes-minimum!"


def make_token(role: str = "engineer", sub: str = "test-user", expired: bool = False,
               permissions: list[str] | None = None) -> str:
    delta = timedelta(hours=-1) if expired else timedelta(hours=2)
    payload = {
        "sub": sub,
        "role": role,
        "exp": datetime.now(timezone.utc) + delta,
    }
    if permissions is not None:
        payload["permissions"] = permissions
    return jwt.encode(payload, TEST_SECRET, algorithm="HS256")


def auth_headers(role: str = "engineer", sub: str = "test-user") -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(role=role, sub=sub)}"}


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """TestClient backed by real 9 PDFs, deterministic hash embedder, and deterministic stub LLM."""
    monkeypatch.setattr(config, "JWT_SECRET", TEST_SECRET)
    monkeypatch.setattr(config, "INDEX_DIR", tmp_path / "index")
    monkeypatch.setattr(config, "CURATED_DOCS_DIR", tmp_path / "no-curated-docs")
    monkeypatch.setattr(config, "EMBEDDING_BACKEND", "hash")
    monkeypatch.setattr(config, "USE_RERANKER", False)
    monkeypatch.setattr(config, "LLM_PROVIDER", "stub")
    monkeypatch.setattr(config, "LLM_API_KEY", "")

    app = create_app()
    with TestClient(app) as tc:
        yield tc
