from __future__ import annotations

import sqlite3
from typing import Any

from app.database import get_connection


def ensure_account(account_id: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO accounts (account_id) VALUES (?)",
            (account_id,),
        )
        conn.commit()


def transaction_exists(event_id: str) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM transactions WHERE event_id = ?",
            (event_id,),
        ).fetchone()
        return row is not None


def apply_transaction(
    account_id: str,
    event_id: str,
    tx_type: str,
    amount: float,
    currency: str,
    event_timestamp: str,
) -> dict[str, Any] | None:
    """Returns None if duplicate event_id (already applied)."""
    ensure_account(account_id)
    with get_connection() as conn:
        try:
            conn.execute(
                """
                INSERT INTO transactions
                    (account_id, event_id, type, amount, currency, event_timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (account_id, event_id, tx_type, amount, currency, event_timestamp),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            return None

    return get_transaction_by_event_id(event_id)


def get_transaction_by_event_id(event_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT account_id, event_id, type, amount, currency, event_timestamp
            FROM transactions WHERE event_id = ?
            """,
            (event_id,),
        ).fetchone()
        if not row:
            return None
        return dict(row)


def compute_balance(account_id: str) -> float:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT type, amount FROM transactions WHERE account_id = ?
            """,
            (account_id,),
        ).fetchall()
    balance = 0.0
    for row in rows:
        if row["type"] == "CREDIT":
            balance += row["amount"]
        else:
            balance -= row["amount"]
    return round(balance, 2)


def get_recent_transactions(account_id: str, limit: int = 20) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT event_id, type, amount, currency, event_timestamp
            FROM transactions
            WHERE account_id = ?
            ORDER BY event_timestamp ASC, event_id ASC
            LIMIT ?
            """,
            (account_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def account_exists(account_id: str) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM accounts WHERE account_id = ?",
            (account_id,),
        ).fetchone()
        if row:
            return True
        # Account may exist only via transactions
        row = conn.execute(
            "SELECT 1 FROM transactions WHERE account_id = ? LIMIT 1",
            (account_id,),
        ).fetchone()
        return row is not None
