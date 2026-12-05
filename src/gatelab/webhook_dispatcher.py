"""Webhook delivery dispatcher with target address validation."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

MAX_RESPONSE_BYTES = 65536


class WebhookDispatchError(Exception):
    """Raised when webhook target validation or delivery fails."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class DispatchResult:
    """Outcome of a webhook HTTP POST delivery."""

    status_code: int
    body: bytes
    truncated: bool = False


def _is_disallowed_ip(ip_str: str) -> bool:
    addr = ipaddress.ip_address(ip_str)
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def _default_resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


class SafeWebhookDispatcher:
    """Dispatches signed JSON webhook payloads to validated external endpoints."""

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Callable[[str, int], list[str]] | None = None,
        timeout: float = 5.0,
    ) -> None:
        self._transport = transport
        self._resolver = resolver or _default_resolve
        self._timeout = timeout

    def _validate_target(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise WebhookDispatchError(
                "Webhook URL must use http or https with a valid hostname",
                code="INVALID_URL",
            )
        host = parsed.hostname
        port = parsed.port or (443 if parsed.scheme == "https" else 80)

        try:
            ipaddress.ip_address(host)
            ips = [host]
        except ValueError:
            try:
                ips = self._resolver(host, port)
            except OSError as exc:
                raise WebhookDispatchError(
                    f"DNS resolution failed for {host}",
                    code="DNS_ERROR",
                ) from exc

        if not ips:
            raise WebhookDispatchError(
                f"No addresses resolved for {host}",
                code="DNS_ERROR",
            )

        for ip_str in ips:
            if _is_disallowed_ip(ip_str):
                raise WebhookDispatchError(
                    f"Target IP {ip_str} is blocked by egress policy",
                    code="BLOCKED_TARGET_IP",
                )

    async def dispatch(self, url: str, payload: dict[str, Any]) -> DispatchResult:
        """Validate target URL and deliver webhook JSON payload."""
        self._validate_target(url)
        async with httpx.AsyncClient(
            timeout=self._timeout,
            follow_redirects=True,
            transport=self._transport,
        ) as client:
            resp = await client.post(url, json=payload)
            body = await resp.aread()
            return DispatchResult(
                status_code=resp.status_code,
                body=body,
                truncated=False,
            )
