"""Shared test setup. Tests never need a real LLM key, real services or the real agent.db:
  - LLM key forced empty  -> deterministic offline stub
  - every HTTP call       -> a fake (fake_services) or a 'down' function
  - each test             -> its own temporary SQLite file
"""
import os
import time
import urllib.error

import jwt
import pytest

TEST_SECRET = "test-secret-for-agent-tests-at-least-32-chars"
os.environ["JWT_SECRET"] = TEST_SECRET
os.environ["AGENT_LLM_API_KEY"] = ""

from app.core import config  # noqa: E402  (env must be set first)

config.JWT_SECRET = TEST_SECRET
config.AGENT_LLM_API_KEY = ""

from app.repositories.reference_data import load_reference_data  # noqa: E402
from app.repositories.run_store import RunStore  # noqa: E402
from app.services.agent import TriageAgent  # noqa: E402
from app.services.feeder_resolution import FeederResolver  # noqa: E402


def fake_services(method, url, token, request_id, body=None):
    """Stand-in for the Forecast, Anomaly and Knowledge services."""
    if "forecast/summary" in url:
        return {"model_version": "fc-test", "items": [{"feeder_id": "F03", "peak_kw": 150.0}]}
    if "forecast" in url:
        return {"model_version": "fc-test", "points": [{"target_ts": "t", "predicted_kw": 80.0}]}
    if "anomalies" in url:
        return {"model_version": "an-test", "items": [{"meter_id": "M000441", "rank": 1, "score": 0.9, "reasons": ["x"]}]}
    return {"answer": "Keep everyone 10 metres away [1]", "refused": False, "reason": None,
            "citations": [{"document": "SOP-03 v1.1", "section": "2.1", "page": 1}], "index_version": "kb-test"}


def services_down(*args, **kwargs):
    raise urllib.error.URLError("connection refused")


def make_token(sub="op1", role="operator", exp_s=3600, secret=TEST_SECRET):
    return jwt.encode({"sub": sub, "role": role, "exp": int(time.time()) + exp_s}, secret, algorithm="HS256")


def auth(**kwargs):
    return {"Authorization": f"Bearer {make_token(**kwargs)}"}


@pytest.fixture(scope="session")
def ref():
    return load_reference_data()


@pytest.fixture(scope="session")
def resolver(ref):
    return FeederResolver(ref)


@pytest.fixture
def store(tmp_path):
    return RunStore(tmp_path / "agent_test.db")


@pytest.fixture
def agent(ref, store, resolver):
    return TriageAgent(ref, store, resolver, http=fake_services)


@pytest.fixture
def client(tmp_path, monkeypatch, ref, resolver):
    """API client with a temporary store and fake services."""
    from fastapi.testclient import TestClient

    import app.api.v1.agent as routes
    from app.main import app

    monkeypatch.setattr(config, "AGENT_DB_PATH", tmp_path / "api_test.db")
    monkeypatch.setattr(routes, "_http_json", fake_services)
    with TestClient(app) as c:
        app.state.store = RunStore(tmp_path / "api_test.db")
        app.state.agent = TriageAgent(ref, app.state.store, resolver, http=fake_services)
        yield c
