"""API handler for workspace audit event pagination."""

from __future__ import annotations

from typing import Any

from gatelab.audit_repo import AuditCursor, AuditRepository


async def get_workspace_audit_events(
    repo: AuditRepository,
    workspace_id: str,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Return paginated audit events for a workspace in API response format."""
    if not workspace_id:
        raise ValueError("workspace_id is required")

    decoded_cursor = AuditCursor.decode(cursor) if cursor is not None else None
    page = await repo.list_events(
        workspace_id,
        after_cursor=decoded_cursor,
        page_size=limit,
    )
    return {
        "workspace_id": workspace_id,
        "items": [
            {
                "event_id": item.event_id,
                "actor_id": item.actor_id,
                "action": item.action,
                "created_at": item.created_at,
            }
            for item in page.items
        ],
        "next_cursor": page.next_cursor,
    }
