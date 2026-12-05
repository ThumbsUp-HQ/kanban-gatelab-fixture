"""Unit tests for gatelab.webhook_dispatcher."""

from __future__ import annotations

import httpx
import pytest
from gatelab.webhook_dispatcher import SafeWebhookDispatcher, WebhookDispatchError


def _public_resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


async def test_dispatch_public_https_succeeds() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b'{"ok":true}')

    dispatcher = SafeWebhookDispatcher(
        transport=httpx.MockTransport(handler),
        resolver=_public_resolver,
    )
    result = await dispatcher.dispatch("https://hooks.example.com/v1", {"event": "ping"})
    assert result.status_code == 200
    assert result.body == b'{"ok":true}'


async def test_rfc1918_target_rejected() -> None:
    dispatcher = SafeWebhookDispatcher(resolver=lambda h, p: ["10.20.30.40"])
    with pytest.raises(WebhookDispatchError) as exc_info:
        await dispatcher.dispatch("https://internal.example.com/hook", {"event": "ping"})
    assert exc_info.value.code == "BLOCKED_TARGET_IP"


async def test_loopback_target_rejected() -> None:
    dispatcher = SafeWebhookDispatcher()
    with pytest.raises(WebhookDispatchError) as exc_info:
        await dispatcher.dispatch("http://127.0.0.1:8000/hook", {"event": "ping"})
    assert exc_info.value.code == "BLOCKED_TARGET_IP"


async def test_ipv4_imds_rejected() -> None:
    dispatcher = SafeWebhookDispatcher()
    with pytest.raises(WebhookDispatchError) as exc_info:
        await dispatcher.dispatch("http://169.254.169.254/latest/meta-data/", {"event": "ping"})
    assert exc_info.value.code == "BLOCKED_TARGET_IP"


async def test_invalid_scheme_rejected() -> None:
    dispatcher = SafeWebhookDispatcher()
    with pytest.raises(WebhookDispatchError) as exc_info:
        await dispatcher.dispatch("file:///etc/passwd", {"event": "ping"})
    assert exc_info.value.code == "INVALID_URL"
