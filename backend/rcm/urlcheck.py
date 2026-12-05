"""Validate URLs users submit, so the crawler cannot be pointed at the server's own network (SSRF)."""

import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit


class BadURL(ValueError):
    pass


def normalise_site_url(raw: str) -> str:
    raw = raw.strip()
    if "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https"):
        raise BadURL("Only http and https addresses can be audited.")
    if not parts.hostname or "." not in parts.hostname:
        raise BadURL("That does not look like a public website address.")
    if parts.username or parts.password:
        raise BadURL("Addresses with a username or password are not allowed.")
    host = parts.hostname.lower()
    netloc = host if parts.port in (None, 80, 443) else f"{host}:{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path or "/", "", ""))


def ensure_public(url: str) -> None:
    host = urlsplit(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise BadURL(f"Could not find {host}.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise BadURL(f"{host} points to a private or reserved address.")
