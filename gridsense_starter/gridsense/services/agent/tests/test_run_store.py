import sqlite3

from app.repositories.run_store import RunStore


def test_existing_run_store_adds_soft_delete_columns(tmp_path) -> None:
    path = tmp_path / "existing-agent.db"
    with sqlite3.connect(path) as connection:
        connection.execute("""
            CREATE TABLE agent_runs (
              run_id TEXT PRIMARY KEY, complaint_id TEXT, status TEXT NOT NULL, priority_score REAL,
              priority_breakdown TEXT, plan TEXT, model_version TEXT, created_at TEXT NOT NULL,
              complaint TEXT, feeder TEXT, escalation_reason TEXT, decided_by TEXT, decided_at TEXT,
              decision_notes TEXT, updated_at TEXT)
        """)

    RunStore(path)
    with sqlite3.connect(path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(agent_runs)")}
    assert {"deleted_at", "deleted_by"} <= columns


def test_decide_run_allows_escalated_runs(tmp_path) -> None:
    store = RunStore(tmp_path / "agent.db")
    run_id = store.create_run({"text": "Meter M000105 damaged", "channel": "assistant"})
    store.update_run(run_id, status="escalated", escalation_reason="complaint is unclear - a human must read it")
    assert store.decide_run(run_id, "approved", "admin-1", "Approved after manual review") is True
    updated = store.get_run(run_id)
    assert updated["status"] == "approved"
    assert updated["decided_by"] == "admin-1"
