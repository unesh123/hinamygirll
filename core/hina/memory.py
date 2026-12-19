"""Long-term memory and chat history in one SQLite file. Survives restarts."""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
  id TEXT PRIMARY KEY,
  fact TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'fact',
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL DEFAULT 'New chat',
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, id);
"""

MAX_MEMORIES_IN_PROMPT = 60


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.db.commit()

    # ---- memories -------------------------------------------------------
    def remember(self, fact: str, kind: str = "fact") -> dict[str, Any]:
        fact = " ".join(fact.split())
        if not fact:
            raise ValueError("fact is empty")
        existing = self.db.execute("SELECT id FROM memories WHERE lower(fact) = lower(?)", (fact,)).fetchone()
        now = time.time()
        if existing:
            self.db.execute("UPDATE memories SET updated_at=? WHERE id=?", (now, existing["id"]))
            self.db.commit()
            return {"id": existing["id"], "fact": fact, "duplicate": True}
        mid = "mem_" + uuid.uuid4().hex[:8]
        self.db.execute("INSERT INTO memories VALUES (?,?,?,?,?)", (mid, fact, kind, now, now))
        self.db.commit()
        return {"id": mid, "fact": fact, "duplicate": False}

    def update_memory(self, mid: str, fact: str) -> bool:
        cur = self.db.execute("UPDATE memories SET fact=?, updated_at=? WHERE id=?", (" ".join(fact.split()), time.time(), mid))
        self.db.commit()
        return cur.rowcount > 0

    def forget(self, mid: str) -> bool:
        cur = self.db.execute("DELETE FROM memories WHERE id=?", (mid,))
        self.db.commit()
        return cur.rowcount > 0

    def memories(self, query: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        if query:
            words = [w for w in query.lower().split() if len(w) > 2] or [query.lower()]
            clause = " OR ".join("lower(fact) LIKE ?" for _ in words)
            rows = self.db.execute(f"SELECT * FROM memories WHERE {clause} ORDER BY updated_at DESC LIMIT ?", [*(f"%{w}%" for w in words), limit]).fetchall()
        else:
            rows = self.db.execute("SELECT * FROM memories ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def memory_block(self) -> str:
        rows = self.memories(limit=MAX_MEMORIES_IN_PROMPT)
        if not rows:
            return "(nothing saved yet)"
        return "\n".join(f"- [{r['id']}] {r['fact']}" for r in rows)

    # ---- conversations --------------------------------------------------
    def new_conversation(self, title: str = "New chat") -> str:
        cid = "conv_" + uuid.uuid4().hex[:10]
        now = time.time()
        self.db.execute("INSERT INTO conversations VALUES (?,?,?,?)", (cid, title[:80], now, now))
        self.db.commit()
        return cid

    def conversation_exists(self, cid: str) -> bool:
        return self.db.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone() is not None

    def conversations(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.execute("SELECT * FROM conversations ORDER BY updated_at DESC LIMIT 200").fetchall()]

    def rename(self, cid: str, title: str) -> None:
        self.db.execute("UPDATE conversations SET title=? WHERE id=?", (title[:80], cid))
        self.db.commit()

    def delete_conversation(self, cid: str) -> bool:
        cur = self.db.execute("DELETE FROM conversations WHERE id=?", (cid,))
        self.db.commit()
        return cur.rowcount > 0

    def add_message(self, cid: str, message: dict[str, Any]) -> None:
        now = time.time()
        self.db.execute("INSERT INTO messages (conversation_id, role, payload, created_at) VALUES (?,?,?,?)", (cid, message["role"], json.dumps(message, ensure_ascii=False), now))
        self.db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now, cid))
        self.db.commit()

    def messages(self, cid: str) -> list[dict[str, Any]]:
        rows = self.db.execute("SELECT payload FROM messages WHERE conversation_id=? ORDER BY id", (cid,)).fetchall()
        return [json.loads(r["payload"]) for r in rows]
