"""Contract tests verifying services/knowledge matches contracts/api/knowledge.yaml."""
from __future__ import annotations

from pathlib import Path
import yaml

from app.core import config
from tests.conftest import auth_headers


def test_all_contract_paths_exist_in_openapi(client) -> None:
    contract_path = config.REPO_DIR / "contracts" / "api" / "knowledge.yaml"
    contract = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    live_openapi = client.get("/openapi.json").json()

    for path, methods in contract["paths"].items():
        assert path in live_openapi["paths"], f"Missing contract path: {path}"
        for method in methods:
            assert method in live_openapi["paths"][path], f"Missing {method.upper()} {path}"


def test_answer_schema_preserves_required_contract_fields(client) -> None:
    r = client.post(
        "/api/v1/ask",
        json={"question": "What is the earthing resistance limit for distribution transformers?"},
        headers=auth_headers(role="engineer"),
    )
    assert r.status_code == 200
    body = r.json()
    for field in ("answer", "refused", "reason", "citations", "index_version"):
        assert field in body
    for citation in body["citations"]:
        for cfield in ("document", "section", "page", "score", "snippet"):
            assert cfield in citation
