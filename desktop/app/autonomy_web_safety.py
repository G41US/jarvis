"""SSRF-resistant URL validation for any future unattended page-fetch adapter.

This module deliberately performs no network request. Call validate_public_http_url
immediately before each request and again for every redirect target. A production
fetcher must also pin the validated IP at connection time to close DNS-rebinding
windows; the current background worker therefore continues to exclude fetch_page.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeURL(ValueError):
    pass


def validate_public_http_url(url: str, resolver=None) -> str:
    """Return a normalized public HTTP(S) URL or raise UnsafeURL.

    All resolved addresses must be globally routable. Redirect handling is the
    caller's responsibility and must revalidate every Location target.
    """
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        raise UnsafeURL("URL must be a non-empty string no longer than 2048 characters.")
    value = url.strip()
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as exc:
        raise UnsafeURL("Malformed URL.") from exc
    if parts.scheme.lower() not in {"http", "https"}:
        raise UnsafeURL("Only HTTP and HTTPS URLs are allowed.")
    if not parts.hostname or parts.username is not None or parts.password is not None:
        raise UnsafeURL("URL must have a hostname and must not contain credentials.")
    if port not in (None, 80, 443):
        raise UnsafeURL("Non-standard ports are blocked.")
    host = parts.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost") or host.endswith(".local"):
        raise UnsafeURL("Local hostnames are blocked.")
    try:
        literal = ipaddress.ip_address(host)
        addresses = [literal]
    except ValueError:
        lookup = resolver or socket.getaddrinfo
        try:
            records = lookup(host, port or (443 if parts.scheme.lower() == "https" else 80), type=socket.SOCK_STREAM)
        except OSError as exc:
            raise UnsafeURL("Hostname could not be resolved safely.") from exc
        addresses = []
        for record in records:
            try:
                addresses.append(ipaddress.ip_address(record[4][0].split("%", 1)[0]))
            except (ValueError, IndexError, TypeError):
                continue
    if not addresses:
        raise UnsafeURL("Hostname did not resolve to an IP address.")
    if any(not address.is_global for address in addresses):
        raise UnsafeURL("Private, loopback, link-local, multicast, reserved, and non-global addresses are blocked.")
    return value
