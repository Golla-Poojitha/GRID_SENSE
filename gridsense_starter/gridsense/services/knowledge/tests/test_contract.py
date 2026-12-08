"""Contract tests verifying Knowledge API matches contracts/api/knowledge.yaml."""
from __future__ import annotations

from pathlib import Path

import yaml

from tests.conftest import auth_headers

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACT_PATH = REPO_ROOT / "contracts" / "api" / "knowledge.yaml"


def test_knowledge_contract_paths_are_implemented(client) -> None:
    spec = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    live_paths = set(client.get("/openapi.json").json()["paths"].keys())
    for contract_path in spec["paths"]:
        assert contract_path in live_paths, f"Missing contract path in Knowledge app: {contract_path}"


def test_knowledge_ask_and_documents_match_contract_fields(client) -> None:
    r_ask = client.post(
        "/api/v1/ask",
        json={"question": "What immediate actions does the feeder trip response procedure require?"},
        headers=auth_headers(role="engineer"),
    )
    assert r_ask.status_code == 200
    body = r_ask.json()
    for required in ("answer", "refused", "citations", "index_version"):
        assert required in body

    r_docs = client.get("/api/v1/documents", headers=auth_headers(role="engineer"))
    assert r_docs.status_code == 200
    docs = r_docs.json()["items"]
    assert isinstance(docs, list) and len(docs) > 0
    for required in ("doc_id", "title", "version", "effective", "status"):
        assert required in docs[0]
