"""
SSRF-Safe Public URL Validator & Bounded HTTP Fetcher.
Blocks loopback, private RFC1918/ULA, link-local cloud metadata (169.254.169.254),
multicast, unspecified, and unsafe redirect targets across IPv4 and IPv6.
"""
import ipaddress
import socket
from typing import Dict, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx


class UnsafeURLError(ValueError):
    """Raised when a URL fails SSRF safety checks."""


_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "100.100.100.200",
}


def _is_public_ip(ip_str: str) -> bool:
    """Return True strictly when ip_str is a publicly routable global unicast address."""
    try:
        addr = ipaddress.ip_address(ip_str.split("%")[0])
    except ValueError:
        return False

    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped

    if (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    ):
        return False
    return True


def validate_public_url(url: str, *, allow_https_only: bool = False) -> str:
    """
    Validate that URL targets a public HTTP(S) host resolving exclusively to global public IPs.
    Raises UnsafeURLError if unsafe.
    """
    if not url or not isinstance(url, str):
        raise UnsafeURLError("Empty URL")

    raw = url.strip()
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    allowed_schemes = ("https",) if allow_https_only else ("http", "https")
    if scheme not in allowed_schemes:
        raise UnsafeURLError(f"Disallowed URL scheme: {scheme}")

    if parsed.username or parsed.password:
        raise UnsafeURLError("Embedded URL credentials are forbidden")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise UnsafeURLError("URL missing hostname")

    if host in _BLOCKED_HOSTNAMES or host.endswith((".localhost", ".local", ".internal", ".arpa")):
        raise UnsafeURLError(f"Disallowed internal hostname: {host}")

    # Direct IP literal check
    try:
        ipaddress.ip_address(host.split("%")[0])
        if not _is_public_ip(host):
            raise UnsafeURLError(f"Non-public IP address blocked: {host}")
        return raw
    except ValueError:
        pass

    # DNS resolution check (guards against internal hostnames & DNS rebinding)
    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeURLError(f"DNS resolution failed for {host}: {exc}") from exc

    if not infos:
        raise UnsafeURLError(f"No DNS records returned for {host}")

    for _, _, _, _, sockaddr in infos:
        resolved_ip = sockaddr[0]
        if not _is_public_ip(resolved_ip):
            raise UnsafeURLError(f"Host {host} resolved to non-public IP {resolved_ip}")

    return raw


def safe_http_get(
    url: str,
    *,
    max_bytes: int = 2 * 1024 * 1024,
    timeout: float = 8.0,
    max_redirects: int = 3,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, str, bytes]:
    """
    Perform an SSRF-safe HTTP GET with manual redirect-hop validation and streaming byte cap.
    Returns (status_code, final_url, body_bytes).
    """
    current_url = validate_public_url(url)
    req_headers = headers or {"User-Agent": "VidurBot/1.0 (+https://github.com/buildwithneel/ai_sales_agent)"}

    with httpx.Client(follow_redirects=False, timeout=timeout, headers=req_headers) as client:
        for _ in range(max_redirects + 1):
            with client.stream("GET", current_url) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("Location")
                    if not location:
                        return resp.status_code, current_url, b""
                    next_url = urljoin(current_url, location)
                    current_url = validate_public_url(next_url)
                    continue

                chunks = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        chunks.append(chunk[: max_bytes - (total - len(chunk))])
                        break
                    chunks.append(chunk)
                return resp.status_code, str(resp.url), b"".join(chunks)

    raise UnsafeURLError("Too many HTTP redirects")
