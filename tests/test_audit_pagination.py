"""Unit tests for gatelab.audit_repo and gatelab.audit_api."""

from __future__ import annotations

import sqlite3
from unittest.mock import AsyncMock

import pytest
from gatelab.audit_api import get_workspace_audit_events
from gatelab.audit_repo import AuditCursor, AuditEvent, AuditPage, AuditRepository


def _make_repo() -> AuditRepository:
    conn = sqlite3.connect(":memory:")
    repo = AuditRepository(conn)
    repo.ensure_schema()
    return repo


def _seed_events(repo: AuditRepository, timestamps: list[int], workspace: str = "ws-1") -> None:
    for idx, ts in enumerate(timestamps, start=1):
        repo.record_event(
            AuditEvent(
                event_id=f"{workspace}-evt-{idx:03d}",
                workspace_id=workspace,
                actor_id="usr-1",
                action="issue.updated",
                created_at=ts,
            )
        )


async def test_repo_paginates_three_pages_with_distinct_timestamps() -> None:
    repo = _make_repo()
    _seed_events(repo, [100, 200, 300, 400, 500])

    page1 = await repo.list_events("ws-1", limit=2)
    assert [e.created_at for e in page1.items] == [500, 400]
    assert page1.next_cursor is not None

    page2 = await repo.list_events("ws-1", cursor=AuditCursor.decode(page1.next_cursor), limit=2)
    assert [e.created_at for e in page2.items] == [300, 200]
    assert page2.next_cursor is not None

    page3 = await repo.list_events("ws-1", cursor=AuditCursor.decode(page2.next_cursor), limit=2)
    assert [e.created_at for e in page3.items] == [100]
    assert page3.next_cursor is None


async def test_repo_isolates_workspaces() -> None:
    repo = _make_repo()
    _seed_events(repo, [100, 200], workspace="ws-a")
    _seed_events(repo, [300], workspace="ws-b")

    page = await repo.list_events("ws-a", limit=10)
    assert len(page.items) == 2
    assert all(item.workspace_id == "ws-a" for item in page.items)


async def test_repo_empty_workspace_returns_empty_page() -> None:
    repo = _make_repo()
    page = await repo.list_events("ws-empty", limit=10)
    assert page.items == []
    assert page.next_cursor is None


async def test_repo_rejects_invalid_limit() -> None:
    repo = _make_repo()
    with pytest.raises(ValueError, match="limit"):
        await repo.list_events("ws-1", limit=0)
    with pytest.raises(ValueError, match="limit"):
        await repo.list_events("ws-1", limit=201)


def test_cursor_roundtrip_and_invalid_token() -> None:
    token = AuditCursor(created_at=1700000000, event_id="evt-99").encode()
    decoded = AuditCursor.decode(token)
    assert decoded == AuditCursor(created_at=1700000000, event_id="evt-99")

    with pytest.raises(ValueError, match="Invalid audit pagination cursor"):
        AuditCursor.decode("not-valid-base64!!!")


async def test_api_returns_serialized_events_without_cursor() -> None:
    repo = _make_repo()
    repo.list_events = AsyncMock(
        return_value=AuditPage(
            items=[
                AuditEvent(
                    event_id="evt-1",
                    workspace_id="ws-1",
                    actor_id="usr-1",
                    action="doc.created",
                    created_at=500,
                )
            ],
            next_cursor="tok-1",
        )
    )

    payload = await get_workspace_audit_events(repo, "ws-1", limit=25)
    assert payload["workspace_id"] == "ws-1"
    assert payload["next_cursor"] == "tok-1"
    assert payload["items"][0]["event_id"] == "evt-1"


async def test_api_passes_decoded_cursor_to_repository() -> None:
    repo = _make_repo()
    repo.list_events = AsyncMock(return_value=AuditPage(items=[], next_cursor=None))
    token = AuditCursor(created_at=400, event_id="evt-004").encode()

    payload = await get_workspace_audit_events(repo, "ws-1", cursor=token, limit=10)
    assert payload["items"] == []
    repo.list_events.assert_awaited_once()


async def test_api_requires_non_empty_workspace_id() -> None:
    repo = _make_repo()
    with pytest.raises(ValueError, match="workspace_id"):
        await get_workspace_audit_events(repo, "")


async def test_api_rejects_malformed_cursor() -> None:
    repo = _make_repo()
    with pytest.raises(ValueError, match="Invalid audit pagination cursor"):
        await get_workspace_audit_events(repo, "ws-1", cursor="bad-token")


async def test_repo_orders_same_timestamp_desc_on_first_page() -> None:
    repo = _make_repo()
    repo.record_event(
        AuditEvent(
            event_id="evt-a",
            workspace_id="ws-1",
            actor_id="usr-1",
            action="a",
            created_at=500,
        )
    )
    repo.record_event(
        AuditEvent(
            event_id="evt-b",
            workspace_id="ws-1",
            actor_id="usr-1",
            action="b",
            created_at=500,
        )
    )
    page = await repo.list_events("ws-1", limit=10)
    assert [e.event_id for e in page.items] == ["evt-b", "evt-a"]
