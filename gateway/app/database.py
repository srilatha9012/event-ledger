from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).parent.parent / "data" / "events.db"


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                type TEXT NOT NULL,
                amount REAL NOT NULL,
                currency TEXT NOT NULL,
                event_timestamp TEXT NOT NULL,
                metadata TEXT,
                status TEXT NOT NULL DEFAULT 'PROCESSED',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_events_account_ts
                ON events(account_id, event_timestamp);
            """
        )
        conn.commit()


@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def check_connectivity() -> bool:
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1")
        return True
    except sqlite3.Error:
        return False


def insert_event(event: dict[str, Any], status: str = "PROCESSED") -> dict[str, Any]:
    metadata = event.get("metadata")
    metadata_json = json.dumps(metadata) if metadata else None
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO events
                (event_id, account_id, type, amount, currency, event_timestamp, metadata, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event["eventId"],
                event["accountId"],
                event["type"],
                event["amount"],
                event["currency"],
                event["eventTimestamp"],
                metadata_json,
                status,
            ),
        )
        conn.commit()
    return get_event_by_id(event["eventId"])


def get_event_by_id(event_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM events WHERE event_id = ?", (event_id,)).fetchone()
    if not row:
        return None
    return _row_to_event(row)


def list_events_by_account(account_id: str) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM events
            WHERE account_id = ?
            ORDER BY event_timestamp ASC, event_id ASC
            """,
            (account_id,),
        ).fetchall()
    return [_row_to_event(r) for r in rows]


def _row_to_event(row: sqlite3.Row) -> dict[str, Any]:
    metadata = json.loads(row["metadata"]) if row["metadata"] else None
    return {
        "eventId": row["event_id"],
        "accountId": row["account_id"],
        "type": row["type"],
        "amount": row["amount"],
        "currency": row["currency"],
        "eventTimestamp": row["event_timestamp"],
        "metadata": metadata,
        "status": row["status"],
        "createdAt": row["created_at"],
    }
