"""The agent's own store: runs, tool steps, tickets and the audit log (tables from contracts/tables.sql).

SQLite = one file, built into Python, no server. Same table shapes as tables.sql, so moving to the
Platform Postgres later only means replacing this file.
Additive columns (allowed by the contract): agent_runs.complaint / feeder / escalation_reason /
decided_by / decided_at / decision_notes / updated_at / deleted_at / deleted_by, and UNIQUE(run_id) on tickets.
"""
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app.core import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_runs (
  run_id TEXT PRIMARY KEY, complaint_id TEXT, status TEXT NOT NULL, priority_score REAL,
  priority_breakdown TEXT, plan TEXT, model_version TEXT, created_at TEXT NOT NULL,
  complaint TEXT, feeder TEXT, escalation_reason TEXT,
  decided_by TEXT, decided_at TEXT, decision_notes TEXT, updated_at TEXT,
  deleted_at TEXT, deleted_by TEXT);
CREATE TABLE IF NOT EXISTS agent_steps (
  run_id TEXT NOT NULL REFERENCES agent_runs(run_id), step_no INTEGER NOT NULL, tool TEXT NOT NULL,
  args TEXT, result TEXT, ts TEXT NOT NULL, PRIMARY KEY (run_id, step_no));
CREATE TABLE IF NOT EXISTS tickets (
  ticket_id TEXT PRIMARY KEY, run_id TEXT UNIQUE, priority REAL, status TEXT NOT NULL,
  approved_by TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, action TEXT NOT NULL, object TEXT,
  ts TEXT NOT NULL, request_id TEXT, detail TEXT);
"""
JSON_COLUMNS = {"priority_breakdown", "plan", "complaint", "feeder", "args", "result", "detail"}
UPDATABLE = {"status", "priority_score", "priority_breakdown", "plan", "feeder", "escalation_reason"}


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _encode(column: str, value):
    return json.dumps(value, default=str) if column in JSON_COLUMNS and value is not None else value


def _decode(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    out = dict(row)
    for k in JSON_COLUMNS & out.keys():
        if out[k] is not None:
            out[k] = json.loads(out[k])
    return out


class RunStore:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path or config.AGENT_DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(SCHEMA)
            columns = {row["name"] for row in con.execute("PRAGMA table_info(agent_runs)")}
            if "deleted_at" not in columns:
                con.execute("ALTER TABLE agent_runs ADD COLUMN deleted_at TEXT")
            if "deleted_by" not in columns:
                con.execute("ALTER TABLE agent_runs ADD COLUMN deleted_by TEXT")

    @contextmanager
    def _connect(self):
        """Open a connection, commit on success (roll back on error), and ALWAYS close it."""
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    # ------------------------------------------------------------------ runs
    def create_run(self, complaint: dict, complaint_id: str | None = None) -> str:
        run_id = new_id("RUN")
        ts = now_utc()
        with self._connect() as con:
            con.execute(
                "INSERT INTO agent_runs (run_id, complaint_id, status, model_version, created_at, complaint, updated_at)"
                " VALUES (?, ?, 'running', ?, ?, ?, ?)",
                (run_id, complaint_id, config.MODEL_VERSION, ts, _encode("complaint", complaint), ts),
            )
        return run_id

    def update_run(self, run_id: str, **fields) -> None:
        """Change allowed columns only (status, priority, plan, feeder, escalation_reason)."""
        bad = set(fields) - UPDATABLE
        if bad:
            raise ValueError(f"cannot update {sorted(bad)}")
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields) + ", updated_at = ?"
        values = [_encode(k, v) for k, v in fields.items()] + [now_utc(), run_id]
        with self._connect() as con:
            con.execute(f"UPDATE agent_runs SET {cols} WHERE run_id = ?", values)

    def get_run(self, run_id: str) -> dict | None:
        """One run with its full step trace (steps in order)."""
        with self._connect() as con:
            run = _decode(con.execute(
                "SELECT * FROM agent_runs WHERE run_id = ? AND deleted_at IS NULL", (run_id,)
            ).fetchone())
            if run is None:
                return None
            steps = con.execute("SELECT * FROM agent_steps WHERE run_id = ? ORDER BY step_no", (run_id,)).fetchall()
            ticket = con.execute("SELECT * FROM tickets WHERE run_id = ?", (run_id,)).fetchone()
        run["steps"] = [_decode(s) for s in steps]
        run["ticket"] = dict(ticket) if ticket else None
        return run

    def soft_delete_run(self, run_id: str, actor: str, request_id: str | None = None) -> bool:
        """Hide a triage from active lists while retaining its decision/ticket/audit history."""
        deleted_at = now_utc()
        with self._connect() as con:
            cur = con.execute(
                "UPDATE agent_runs SET deleted_at = ?, deleted_by = ?, updated_at = ? "
                "WHERE run_id = ? AND deleted_at IS NULL",
                (deleted_at, actor, deleted_at, run_id),
            )
            if cur.rowcount != 1:
                return False
            con.execute(
                "INSERT INTO audit_log (actor, action, object, ts, request_id, detail) VALUES (?, ?, ?, ?, ?, ?)",
                (actor, "triage_deleted", run_id, deleted_at, request_id,
                 _encode("detail", {"soft_deleted": True})),
            )
        return True

    def list_runs(self, status: str | None = None, limit: int = 100) -> list[dict]:
        sql = ("SELECT agent_runs.*, tickets.ticket_id AS ticket_id FROM agent_runs "
               "LEFT JOIN tickets ON tickets.run_id = agent_runs.run_id WHERE agent_runs.deleted_at IS NULL")
        args = []
        if status:
            sql, args = sql + " AND agent_runs.status = ?", [status]
        sql += " ORDER BY agent_runs.created_at DESC LIMIT ?"
        with self._connect() as con:
            return [_decode(r) for r in con.execute(sql, [*args, limit]).fetchall()]

    def decide_run(self, run_id: str, new_status: str, actor: str, notes: str | None) -> bool:
        """Move pending_approval or escalated -> approved/rejected in ONE statement. False = run was
        already decided (approved/rejected/etc.): the caller then returns the same answer or 409."""
        with self._connect() as con:
            cur = con.execute(
                "UPDATE agent_runs SET status = ?, decided_by = ?, decided_at = ?, decision_notes = ?, updated_at = ?"
                " WHERE run_id = ? AND status IN ('pending_approval', 'escalated')",
                (new_status, actor, now_utc(), notes, now_utc(), run_id),
            )
            return cur.rowcount == 1

    # ------------------------------------------------------------------ steps
    def add_step(self, run_id: str, step_no: int, tool: str, args: dict, result: dict) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT INTO agent_steps (run_id, step_no, tool, args, result, ts) VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, step_no, tool, _encode("args", args), _encode("result", result), now_utc()),
            )

    # ------------------------------------------------------------------ tickets
    def create_ticket_once(self, run_id: str, priority: float | None, approved_by: str) -> tuple[dict, bool]:
        """Create the ticket for a run. A second call returns the existing ticket: (ticket, created?)."""
        with self._connect() as con:
            cur = con.execute(
                "INSERT OR IGNORE INTO tickets (ticket_id, run_id, priority, status, approved_by, created_at)"
                " VALUES (?, ?, ?, 'open', ?, ?)",
                (new_id("TKT"), run_id, priority, approved_by, now_utc()),
            )
            ticket = dict(con.execute("SELECT * FROM tickets WHERE run_id = ?", (run_id,)).fetchone())
        return ticket, cur.rowcount == 1

    def list_tickets(self, status: str | None = None) -> list[dict]:
        sql = ("SELECT tickets.*, CASE WHEN agent_runs.deleted_at IS NULL THEN 1 ELSE 0 END AS run_available "
               "FROM tickets LEFT JOIN agent_runs ON agent_runs.run_id = tickets.run_id")
        args = []
        if status:
            sql, args = sql + " WHERE tickets.status = ?", [status]
        with self._connect() as con:
            return [dict(r) for r in con.execute(sql + " ORDER BY tickets.created_at DESC", args).fetchall()]

    # ------------------------------------------------------------------ audit
    def add_audit(self, actor: str, action: str, object_: str | None = None,
                  request_id: str | None = None, detail: dict | None = None) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT INTO audit_log (actor, action, object, ts, request_id, detail) VALUES (?, ?, ?, ?, ?, ?)",
                (actor, action, object_, now_utc(), request_id, _encode("detail", detail)),
            )

    def list_audit(self, object_: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM audit_log", []
        if object_:
            sql, args = sql + " WHERE object = ?", [object_]
        with self._connect() as con:
            return [_decode(r) for r in con.execute(sql + " ORDER BY id", args).fetchall()]
