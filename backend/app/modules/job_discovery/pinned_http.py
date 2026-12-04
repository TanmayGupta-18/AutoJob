"""HTTP fetch with DNS-rebinding-resistant connection pinning.

Resolves the hostname to public IPs, opens a TCP connection to a chosen
validated IP, and (for HTTPS) performs TLS with server_hostname set to the
original hostname so certificate verification still uses the real name.
The HTTP Host header is also the original hostname.

If pinning cannot be completed safely, raises UnsafeURLError rather than
falling back to an unpinned client.get().
"""

from __future__ import annotations

import http.client
import socket
import ssl
from dataclasses import dataclass
from urllib.parse import urlparse, urlunparse

from app.modules.job_discovery.ssrf import UnsafeURLError, assert_public_http_url, resolve_public_addresses


@dataclass
class PinnedResponse:
    status_code: int
    headers: dict[str, str]
    content: bytes
    final_url: str
    pinned_ip: str


def _read_limited(resp: http.client.HTTPResponse, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = resp.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise UnsafeURLError(
                f"Response exceeded maximum allowed size ({max_bytes} bytes).",
                details={"max_bytes": max_bytes},
            )
        chunks.append(chunk)
    return b"".join(chunks)


def pinned_request(
    url: str,
    *,
    timeout: float = 15.0,
    max_bytes: int = 2_000_000,
    max_redirects: int = 5,
    user_agent: str = "AI-Job-Assistant/0.1 (JD Reader)",
) -> PinnedResponse:
    """GET *url* by connecting to a validated public IP (connection pinning).

    Redirects are followed manually; each hop is re-validated and re-pinned.
    """
    current = assert_public_http_url(url)
    last_ip = ""

    for _ in range(max_redirects + 1):
        parsed = urlparse(current)
        scheme = (parsed.scheme or "").lower()
        hostname = parsed.hostname
        if not hostname:
            raise UnsafeURLError("URL must include a hostname.")
        port = parsed.port or (443 if scheme == "https" else 80)

        # Resolve and validate public IPs, then pin to the first one.
        ips = resolve_public_addresses(hostname, port)
        pinned_ip = ips[0]
        last_ip = pinned_ip

        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        try:
            sock = socket.create_connection((pinned_ip, port), timeout=timeout)
        except OSError as exc:
            raise UnsafeURLError(
                "Failed to connect to validated address.",
                details={"ip": pinned_ip, "host": hostname, "error": str(exc)},
            ) from exc

        try:
            if scheme == "https":
                ctx = ssl.create_default_context()
                try:
                    sock = ctx.wrap_socket(sock, server_hostname=hostname)
                except ssl.SSLError as exc:
                    sock.close()
                    raise UnsafeURLError(
                        "TLS handshake failed for pinned connection.",
                        details={"host": hostname, "ip": pinned_ip, "error": str(exc)},
                    ) from exc

            # HTTPConnection with pre-connected socket; Host header = original hostname
            conn = http.client.HTTPConnection(pinned_ip, port=port, timeout=timeout)
            conn.sock = sock
            headers = {
                "Host": hostname if not parsed.port else f"{hostname}:{parsed.port}",
                "User-Agent": user_agent,
                "Accept": "*/*",
                "Connection": "close",
            }
            try:
                conn.request("GET", path, headers=headers)
                resp = conn.getresponse()
                status = resp.status
                resp_headers = {k.lower(): v for k, v in resp.getheaders()}
                # Content-Length pre-check
                cl = resp_headers.get("content-length")
                if cl and cl.isdigit() and int(cl) > max_bytes:
                    conn.close()
                    raise UnsafeURLError(
                        f"Response Content-Length exceeds maximum allowed size ({max_bytes} bytes).",
                        details={"content_length": int(cl), "max_bytes": max_bytes},
                    )
                body = _read_limited(resp, max_bytes)
            finally:
                conn.close()
        except UnsafeURLError:
            raise
        except OSError as exc:
            raise UnsafeURLError(
                "Pinned HTTP request failed.",
                details={"ip": pinned_ip, "host": hostname, "error": str(exc)},
            ) from exc

        if status in {301, 302, 303, 307, 308}:
            location = resp_headers.get("location")
            if not location:
                raise UnsafeURLError("Redirect without Location header.")
            # Resolve relative redirects
            from urllib.parse import urljoin

            next_url = urljoin(current, location)
            current = assert_public_http_url(next_url)
            continue

        return PinnedResponse(
            status_code=status,
            headers=resp_headers,
            content=body,
            final_url=current,
            pinned_ip=last_ip,
        )

    raise UnsafeURLError(
        f"Exceeded maximum redirect limit ({max_redirects}).",
        details={"max_redirects": max_redirects},
    )
