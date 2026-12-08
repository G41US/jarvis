"""Bounded HTTP(S) page fetcher with DNS pinning and redirect revalidation.

Uses stdlib HTTP clients directly against a validated public IP, while retaining
the original hostname for Host and TLS certificate verification. It does not
honor proxy environment variables. Redirects are followed manually and every
target is resolved and checked again.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from autonomy_web_safety import UnsafeURL


MAX_BYTES = 1_000_000
MAX_REDIRECTS = 4
TIMEOUT = 8
TOTAL_TIMEOUT = 20


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0
    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "noscript", "svg"}: self.hidden += 1
    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "noscript", "svg"} and self.hidden: self.hidden -= 1
    def handle_data(self, data):
        if not self.hidden and data.strip(): self.parts.append(data.strip())


def _resolve_public(host: str, port: int):
    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeURL("Hostname could not be resolved.") from exc
    addresses = []
    for record in records:
        ip = ipaddress.ip_address(record[4][0].split("%", 1)[0])
        if not ip.is_global:
            raise UnsafeURL("Hostname resolves to a private or non-global address.")
        if str(ip) not in addresses: addresses.append(str(ip))
    if not addresses: raise UnsafeURL("Hostname has no public address.")
    return addresses[0]


def _request(url: str):
    parts = urlsplit(url)
    host = parts.hostname.encode("idna").decode("ascii")
    if any(ord(ch) < 33 or ord(ch) == 127 for ch in host):
        raise UnsafeURL("Invalid hostname.")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    ip = _resolve_public(host, port)
    path = parts.path or "/"
    if parts.query: path += "?" + parts.query
    headers = {"Host": host if port in (80, 443) else f"{host}:{port}",
               "User-Agent": "JARVIS-Autonomy/1.0", "Accept": "text/html,text/plain,application/xhtml+xml",
               "Connection": "close"}
    if parts.scheme == "https":
        conn = http.client.HTTPSConnection(ip, port, timeout=TIMEOUT, context=ssl.create_default_context())
        # HTTPConnection connects to the IP, while HTTPSConnection uses the
        # explicitly supplied hostname for TLS SNI/certificate checks.
        conn._tunnel_host = None
        original_connect = conn.connect
        def pinned_connect():
            sock = socket.create_connection((ip, port), TIMEOUT)
            conn.sock = conn._context.wrap_socket(sock, server_hostname=host)
        conn.connect = pinned_connect
    else:
        conn = http.client.HTTPConnection(ip, port, timeout=TIMEOUT)
    try:
        conn.request("GET", path, headers=headers)
        response = conn.getresponse()
        deadline = time.monotonic() + TOTAL_TIMEOUT
        chunks, size = [], 0
        while True:
            remaining_time = deadline - time.monotonic()
            if remaining_time <= 0:
                raise UnsafeURL("Page fetch exceeded the 20-second total time limit.")
            if conn.sock is not None:
                conn.sock.settimeout(min(TIMEOUT, remaining_time))
            chunk = response.read1(min(65536, MAX_BYTES + 1 - size))
            if not chunk: break
            chunks.append(chunk); size += len(chunk)
            if size > MAX_BYTES:
                raise UnsafeURL("Page exceeds the 1 MB response limit.")
        body = b"".join(chunks)
        return response.status, response.getheaders(), body
    finally:
        conn.close()


def fetch_page(url: str) -> dict:
    current = url
    for hop in range(MAX_REDIRECTS + 1):
        # Validation checks scheme, credentials, hostname and all DNS answers;
        # _request pins the connection to a freshly re-resolved public IP.
        from autonomy_web_safety import validate_public_http_url
        validate_public_http_url(current)
        status, headers, body = _request(current)
        location = next((v for k, v in headers if k.lower() == "location"), None)
        if status in (301, 302, 303, 307, 308):
            if not location or hop >= MAX_REDIRECTS:
                raise UnsafeURL("Redirect limit exceeded or redirect target missing.")
            current = urljoin(current, location)
            continue
        if status < 200 or status >= 300:
            raise UnsafeURL(f"Page returned HTTP {status}.")
        content_type = next((v for k, v in headers if k.lower() == "content-type"), "")
        if not any(x in content_type.lower() for x in ("text/html", "text/plain", "application/xhtml+xml", "")):
            raise UnsafeURL("Only HTML and plain-text pages are supported.")
        charset = "utf-8"
        for item in content_type.split(";")[1:]:
            if item.strip().lower().startswith("charset="):
                charset = item.split("=", 1)[1].strip().strip('"')
        text = body.decode(charset, errors="replace")
        if "html" in content_type.lower() or "<html" in text[:1000].lower():
            parser = _TextExtractor(); parser.feed(text); text = "\n".join(parser.parts)
        return {"url": current, "status": status, "content_type": content_type,
                "text": text[:30000], "bytes": len(body), "redirects": hop}
    raise UnsafeURL("Redirect limit exceeded.")
