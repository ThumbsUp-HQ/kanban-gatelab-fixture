"""Admin webhook target validation and test-delivery endpoint logic."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

_BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


class WebhookAdminError(Exception):
    """Raised when webhook authorization or target validation fails."""

    def __init__(self, message: str, *, status_code: int, code: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class CallerContext:
    """Authenticated caller security context."""

    user_id: str
    is_authenticated: bool
    is_admin: bool
    aal_level: int


def require_authenticated(caller: CallerContext) -> None:
    """Ensure the caller holds an active authenticated session."""
    if not caller.is_authenticated:
        raise WebhookAdminError(
            "Authentication required",
            status_code=401,
            code="UNAUTHENTICATED",
        )


def require_admin_aal2(caller: CallerContext) -> None:
    """Ensure the caller is an administrator with AAL2 step-up authentication."""
    require_authenticated(caller)
    if not caller.is_admin or caller.aal_level < 2:
        raise WebhookAdminError(
            "Admin AAL2 privileges required",
            status_code=403,
            code="ADMIN_AAL2_REQUIRED",
        )


def _is_blocked_ip(ip_str: str) -> bool:
    addr = ipaddress.ip_address(ip_str)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast:
        return True
    if addr.is_reserved or addr.is_unspecified:
        return True
    return any(addr in net for net in _BLOCKED_NETWORKS)


def _default_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def _validate_url_target(
    url: str,
    *,
    resolver: Callable[[str, int], list[str]] | None = None,
) -> tuple[str, list[str]]:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise WebhookAdminError(
            "Webhook URL must use http or https with a valid hostname",
            status_code=400,
            code="INVALID_WEBHOOK_URL",
        )
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    try:
        ipaddress.ip_address(host)
        resolved_ips = [host]
    except ValueError:
        resolve_fn = resolver or _default_resolver
        try:
            resolved_ips = resolve_fn(host, port)
        except OSError as exc:
            raise WebhookAdminError(
                f"Unable to resolve webhook host: {host}",
                status_code=400,
                code="DNS_RESOLUTION_FAILED",
            ) from exc

    if not resolved_ips:
        raise WebhookAdminError(
            f"No addresses resolved for webhook host: {host}",
            status_code=400,
            code="DNS_RESOLUTION_FAILED",
        )

    for ip_str in resolved_ips:
        if _is_blocked_ip(ip_str):
            raise WebhookAdminError(
                f"Webhook target IP {ip_str} is not permitted",
                status_code=400,
                code="BLOCKED_WEBHOOK_TARGET",
            )

    return url, resolved_ips


def validate_webhook_target(
    caller: CallerContext,
    url: str,
    *,
    resolver: Callable[[str, int], list[str]] | None = None,
) -> dict[str, Any]:
    """Validate that an admin AAL2 caller may register the given webhook URL."""
    require_admin_aal2(caller)
    normalized_url, resolved_ips = _validate_url_target(url, resolver=resolver)
    return {
        "valid": True,
        "url": normalized_url,
        "resolved_ips": resolved_ips,
    }


async def trigger_test_delivery(
    caller: CallerContext,
    webhook_id: str,
    url: str,
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    resolver: Callable[[str, int], list[str]] | None = None,
) -> dict[str, Any]:
    """Send a test webhook ping after validating the target URL."""
    require_authenticated(caller)
    _validate_url_target(url, resolver=resolver)

    async with httpx.AsyncClient(
        timeout=5.0,
        follow_redirects=False,
        transport=transport,
    ) as client:
        resp = await client.post(
            url,
            json={"webhook_id": webhook_id, "event": "webhook.test"},
        )
    return {
        "webhook_id": webhook_id,
        "status_code": resp.status_code,
        "delivered": 200 <= resp.status_code < 300,
    }
