"""SSRF protection helpers for outbound URL fetches (JD Reader)."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from app.core.exceptions import AppError


class UnsafeURLError(AppError):
    def __init__(self, message: str, *, details: object = None) -> None:
        super().__init__(
            message,
            status_code=400,
            code="unsafe_url",
            details=details,
        )


def _is_public_ip(ip: ipaddress._BaseAddress) -> bool:
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _reject_literal_private_host(hostname: str) -> None:
    """Reject hostnames that are IP literals pointing at non-public ranges."""
    cleaned = hostname.strip("[]")
    # Decimal-encoded IPv4 (e.g. 2130706433 == 127.0.0.1)
    if cleaned.isdigit():
        try:
            packed = int(cleaned)
            if 0 <= packed <= 0xFFFFFFFF:
                ip = ipaddress.IPv4Address(packed)
                if not _is_public_ip(ip):
                    raise UnsafeURLError(
                        "URL host resolves to a non-public IP address.",
                        details={"host": hostname, "ip": str(ip)},
                    )
        except (ValueError, UnsafeURLError) as exc:
            if isinstance(exc, UnsafeURLError):
                raise
    # Leading-zero octal-style IPv4 is handled by ip_address when possible
    try:
        ip = ipaddress.ip_address(cleaned)
    except ValueError:
        return
    if not _is_public_ip(ip):
        raise UnsafeURLError(
            "URL host is a non-public IP address.",
            details={"host": hostname, "ip": str(ip)},
        )


def resolve_public_addresses(hostname: str, port: int | None = None) -> list[str]:
    """Resolve hostname and ensure every address is publicly routable.

    Returns the list of resolved IP strings. Callers should re-resolve
    immediately before connecting to mitigate DNS rebinding.
    """
    _reject_literal_private_host(hostname)
    try:
        addrinfos = socket.getaddrinfo(hostname, port or 0)
    except socket.gaierror as exc:
        raise UnsafeURLError(
            "Unable to resolve URL hostname.",
            details={"host": hostname, "error": str(exc)},
        ) from exc
    if not addrinfos:
        raise UnsafeURLError("Unable to resolve URL hostname.", details={"host": hostname})
    ips: list[str] = []
    for info in addrinfos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if not _is_public_ip(ip):
            raise UnsafeURLError(
                "URL host resolves to a non-public IP address.",
                details={"host": hostname, "ip": str(ip)},
            )
        ips.append(ip_str)
    if not ips:
        raise UnsafeURLError("Unable to resolve URL hostname.", details={"host": hostname})
    return ips


def assert_public_http_url(url: str, *, allow_http: bool = True) -> str:
    """
    Validate that *url* is an absolute http(s) URL whose host resolves only to
    globally routable addresses. Re-check after redirects using the same helper.
    """
    if not url or not isinstance(url, str):
        raise UnsafeURLError("URL is required.")

    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("https", "http"):
        raise UnsafeURLError("Only http and https URLs are allowed.")
    if scheme == "http" and not allow_http:
        raise UnsafeURLError("Only https URLs are allowed.")
    if not parsed.hostname:
        raise UnsafeURLError("URL must include a hostname.")
    if parsed.username or parsed.password:
        raise UnsafeURLError("URLs with embedded credentials are not allowed.")

    hostname = parsed.hostname
    port = parsed.port or (443 if scheme == "https" else 80)
    resolve_public_addresses(hostname, port)
    return url.strip()
