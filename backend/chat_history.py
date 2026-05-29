import json
import logging
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class Message:
    id: str
    conversation_id: str
    role: str
    content: str
    sources: list[dict]
    created_at: str


@dataclass
class ConversationSummary:
    id: str
    title: str
    created_at: str
    message_count: int


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                sources TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
        """)


def create_conversation(db_path: Path, title: str = "New Chat") -> str:
    cid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT INTO conversations (id, title, created_at) VALUES (?, ?, ?)",
            (cid, title, now),
        )
    return cid


def rename_conversation(db_path: Path, conversation_id: str, title: str) -> None:
    with _connect(db_path) as conn:
        conn.execute("UPDATE conversations SET title = ? WHERE id = ?", (title, conversation_id))


def save_message(
    db_path: Path,
    conversation_id: str,
    role: str,
    content: str,
    sources: list[dict] | None = None,
) -> str:
    mid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT INTO messages (id, conversation_id, role, content, sources, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (mid, conversation_id, role, content, json.dumps(sources or []), now),
        )
    return mid


def get_messages(db_path: Path, conversation_id: str) -> list[Message]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at",
            (conversation_id,),
        ).fetchall()
    return [
        Message(
            id=row["id"],
            conversation_id=row["conversation_id"],
            role=row["role"],
            content=row["content"],
            sources=json.loads(row["sources"]),
            created_at=row["created_at"],
        )
        for row in rows
    ]


def list_conversations(db_path: Path) -> list[ConversationSummary]:
    with _connect(db_path) as conn:
        rows = conn.execute("""
            SELECT c.id, c.title, c.created_at,
                   COUNT(m.id) AS message_count
            FROM conversations c
            LEFT JOIN messages m ON m.conversation_id = c.id
            GROUP BY c.id
            ORDER BY c.created_at DESC
        """).fetchall()
    return [
        ConversationSummary(
            id=row["id"],
            title=row["title"],
            created_at=row["created_at"],
            message_count=row["message_count"],
        )
        for row in rows
    ]


def delete_conversation(db_path: Path, conversation_id: str) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
