"""Contract tests: everything in contracts/api/agent.yaml must exist in our app (additive changes only)."""
from pathlib import Path

import pytest
import yaml

from app.core import config
from app.main import app
from app.schemas.agent import Briefing, Decision, Run, RunDetail, RunList

CONTRACT = config.REPO_DIR / "contracts" / "api" / "agent.yaml"
pytestmark = pytest.mark.skipif(not CONTRACT.exists(), reason="contracts/api/agent.yaml not found")


@pytest.fixture(scope="module")
def contract():
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


def test_every_contract_path_and_method_exists(contract):
    ours = app.openapi()["paths"]
    for path, methods in contract["paths"].items():
        for method in methods:
            assert path in ours and method in ours[path], f"missing {method.upper()} {path}"


@pytest.mark.parametrize("schema_name, model", [("Run", Run), ("RunList", RunList), ("RunDetail", RunDetail),
                                                ("Decision", Decision), ("Briefing", Briefing)])
def test_contract_fields_are_kept(contract, schema_name, model):
    fields = set(contract["components"]["schemas"][schema_name]["properties"])
    assert fields <= set(model.model_fields), f"{schema_name} lost {fields - set(model.model_fields)}"


def test_status_enum_matches(contract):
    contract_enum = set(contract["components"]["schemas"]["Run"]["properties"]["status"]["enum"])
    assert contract_enum == set(Run.model_fields["status"].annotation.__args__)


def test_triage_returns_202(contract):
    assert "202" in contract["paths"]["/api/v1/triage"]["post"]["responses"]
    assert "202" in app.openapi()["paths"]["/api/v1/triage"]["post"]["responses"]
