"""Persistent per-user chat history in the Knowledge service's mounted state volume."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


class ChatStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'chat',
                    created_at TEXT NOT NULL
                )
            """)
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_chat_messages_user_id_id ON chat_messages(user_id, id)"
            )
            connection.execute("""
                CREATE TABLE IF NOT EXISTS chat_workflows (
                    user_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=10000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _message(row: sqlite3.Row) -> dict[str, Any]:
        return {key: row[key] for key in ("id", "role", "content", "source", "created_at")}

    def list_messages(self, user_id: str, limit: int = 500) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, role, content, source, created_at FROM chat_messages "
                "WHERE user_id=? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [self._message(row) for row in reversed(rows)]

    def recent_context(self, user_id: str, limit: int = 12) -> list[dict[str, Any]]:
        return self.list_messages(user_id, limit)

    def append(self, user_id: str, role: str, content: str, source: str = "chat") -> dict[str, Any]:
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO chat_messages(user_id, role, content, source, created_at) VALUES(?,?,?,?,?)",
                (user_id, role, content, source, timestamp),
            )
            message_id = cursor.lastrowid
            connection.execute("""
                DELETE FROM chat_messages WHERE user_id=? AND id NOT IN
                  (SELECT id FROM chat_messages WHERE user_id=? ORDER BY id DESC LIMIT 500)
            """, (user_id, user_id))
        return {"id": message_id, "role": role, "content": content, "source": source, "created_at": timestamp}

    def append_exchange(self, user_id: str, user_text: str, assistant_text: str,
                        source: str = "chat") -> list[dict[str, Any]]:
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                "INSERT INTO chat_messages(user_id, role, content, source, created_at) VALUES(?,?,?,?,?)",
                (user_id, "user", user_text, source, timestamp),
            )
            user_message_id = cursor.lastrowid
            cursor.execute(
                "INSERT INTO chat_messages(user_id, role, content, source, created_at) VALUES(?,?,?,?,?)",
                (user_id, "assistant", assistant_text, source, datetime.now(timezone.utc).isoformat()),
            )
            assistant_id = cursor.lastrowid
            connection.execute("""
                DELETE FROM chat_messages WHERE user_id=? AND id NOT IN
                  (SELECT id FROM chat_messages WHERE user_id=? ORDER BY id DESC LIMIT 500)
            """, (user_id, user_id))
            rows = connection.execute(
                "SELECT id, role, content, source, created_at FROM chat_messages WHERE id IN (?,?) ORDER BY id",
                (user_message_id, assistant_id),
            ).fetchall()
        return [self._message(row) for row in rows]

    def clear(self, user_id: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM chat_messages WHERE user_id=?", (user_id,))
            connection.execute("DELETE FROM chat_workflows WHERE user_id=?", (user_id,))

    def get_workflow(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM chat_workflows WHERE user_id=?", (user_id,)
            ).fetchone()
        return json.loads(row["payload"]) if row else None

    def set_workflow(self, user_id: str, payload: dict[str, Any]) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO chat_workflows(user_id, payload, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at",
                (user_id, json.dumps(payload, ensure_ascii=False), datetime.now(timezone.utc).isoformat()),
            )

    def clear_workflow(self, user_id: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM chat_workflows WHERE user_id=?", (user_id,))
