"""SQLite-backed audit ledger repository with keyset cursor pagination."""

from __future__ import annotations

import base64
import json
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class AuditEvent:
    """Single immutable audit ledger record."""

    event_id: str
    workspace_id: str
    actor_id: str
    action: str
    created_at: int


@dataclass(frozen=True)
class AuditCursor:
    """Opaque keyset cursor representing (created_at, event_id)."""

    created_at: int
    event_id: str

    def encode(self) -> str:
        """Encode cursor into a URL-safe base64 token."""
        raw = json.dumps({"ts": self.created_at, "id": self.event_id}).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii")

    @classmethod
    def decode(cls, token: str) -> AuditCursor:
        """Decode an opaque cursor token back into an AuditCursor."""
        try:
            raw = base64.urlsafe_b64decode(token.encode("ascii"))
            data = json.loads(raw.decode("utf-8"))
            return cls(created_at=int(data["ts"]), event_id=str(data["id"]))
        except Exception as exc:
            raise ValueError("Invalid audit pagination cursor") from exc


@dataclass(frozen=True)
class AuditPage:
    """Paginated slice of audit events with optional next cursor."""

    items: list[AuditEvent]
    next_cursor: str | None


class AuditRepository:
    """Repository for persisting and querying workspace audit events."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def ensure_schema(self) -> None:
        """Create the audit_events table and keyset index if absent."""
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                event_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                action TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """
        )
        self._conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_audit_ws_ts_id
            ON audit_events (workspace_id, created_at DESC, event_id DESC)
            """
        )
        self._conn.commit()

    def record_event(self, event: AuditEvent) -> None:
        """Insert a single audit event into the ledger."""
        self._conn.execute(
            """
            INSERT INTO audit_events (event_id, workspace_id, actor_id, action, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                event.event_id,
                event.workspace_id,
                event.actor_id,
                event.action,
                event.created_at,
            ),
        )
        self._conn.commit()

    async def list_events(
        self,
        workspace_id: str,
        *,
        cursor: AuditCursor | None = None,
        limit: int = 50,
    ) -> AuditPage:
        """Fetch a page of audit events ordered by (created_at DESC, event_id DESC)."""
        if limit <= 0 or limit > 200:
            raise ValueError("limit must be between 1 and 200")

        fetch_limit = limit + 1
        if cursor is None:
            rows = self._conn.execute(
                """
                SELECT event_id, workspace_id, actor_id, action, created_at
                FROM audit_events
                WHERE workspace_id = ?
                ORDER BY created_at DESC, event_id DESC
                LIMIT ?
                """,
                (workspace_id, fetch_limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT event_id, workspace_id, actor_id, action, created_at
                FROM audit_events
                WHERE workspace_id = ? AND created_at < ?
                ORDER BY created_at DESC, event_id DESC
                LIMIT ?
                """,
                (workspace_id, cursor.created_at, fetch_limit),
            ).fetchall()

        has_more = len(rows) > limit
        page_rows = rows[:limit]
        items = [
            AuditEvent(
                event_id=str(row[0]),
                workspace_id=str(row[1]),
                actor_id=str(row[2]),
                action=str(row[3]),
                created_at=int(row[4]),
            )
            for row in page_rows
        ]
        next_cursor = None
        if has_more and items:
            last = items[-1]
            next_cursor = AuditCursor(
                created_at=last.created_at,
                event_id=last.event_id,
            ).encode()

        return AuditPage(items=items, next_cursor=next_cursor)
