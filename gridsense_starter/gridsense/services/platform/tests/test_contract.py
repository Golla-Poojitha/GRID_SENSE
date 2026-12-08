"""Contract tests verifying Platform API OpenAPI schema matches contracts/api/platform.yaml."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACT_PATH = REPO_ROOT / "contracts" / "api" / "platform.yaml"


def test_platform_contract_paths_are_implemented() -> None:
    pytest.importorskip("psycopg")
    from app.main import app

    spec = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    live_paths = set(app.openapi()["paths"].keys())
    for contract_path in spec["paths"]:
        assert contract_path in live_paths, f"Missing contract path in Platform app: {contract_path}"


def test_platform_contract_spec_is_valid_openapi() -> None:
    spec = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    assert spec.get("openapi", "").startswith("3.0.")
    assert "Error" in spec["components"]["schemas"]
    error_required = set(spec["components"]["schemas"]["Error"]["required"])
    assert {"code", "message", "request_id"} <= error_required
