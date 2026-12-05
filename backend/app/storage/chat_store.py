"""SQLite persistence for chat sessions and OpenAI-compatible message history."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ChatStore:
    def __init__(self, database_path: str | None = None) -> None:
        self.path = Path(database_path or os.getenv("ASSISTANT_DB_PATH", "./data/assistant.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT,
                    tool_calls_json TEXT,
                    tool_call_id TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_session
                    ON messages(session_id, id);
            """)

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT id, title, created_at, updated_at FROM sessions ORDER BY updated_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def create_session(self, title: str = "新对话") -> str:
        session_id = str(uuid.uuid4())
        now = _now()
        with self._connect() as db:
            db.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (session_id, title[:80], now, now),
            )
        return session_id

    def ensure_session(self, session_id: str | None, title: str) -> str:
        if session_id:
            with self._connect() as db:
                row = db.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if row:
                return session_id
        return self.create_session(title or "新对话")

    def append_message(self, session_id: str, message: dict[str, Any]) -> None:
        now = _now()
        with self._connect() as db:
            db.execute(
                """INSERT INTO messages
                   (session_id, role, content, tool_calls_json, tool_call_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    session_id,
                    message["role"],
                    message.get("content"),
                    json.dumps(message["tool_calls"], ensure_ascii=False)
                    if message.get("tool_calls") else None,
                    message.get("tool_call_id"),
                    now,
                ),
            )
            db.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))

    def get_messages(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                """SELECT role, content, tool_calls_json, tool_call_id
                   FROM messages WHERE session_id = ? ORDER BY id""",
                (session_id,),
            ).fetchall()
        messages = []
        for row in rows:
            item: dict[str, Any] = {"role": row["role"], "content": row["content"]}
            if row["tool_calls_json"]:
                item["tool_calls"] = json.loads(row["tool_calls_json"])
            if row["tool_call_id"]:
                item["tool_call_id"] = row["tool_call_id"]
            messages.append(item)
        return messages

    def delete_session(self, session_id: str) -> bool:
        with self._connect() as db:
            db.execute("PRAGMA foreign_keys = ON")
            cursor = db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            return cursor.rowcount > 0
