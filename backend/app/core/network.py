"""Outbound HTTP URL & SSRF defense validation helpers (SEC-05, integration contracts)."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Sequence
from urllib.parse import urlparse


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _host_matches_allowlist(hostname: str, allowed_hosts: Sequence[str]) -> bool:
    norm_host = hostname.rstrip(".").lower()
    for entry in allowed_hosts:
        candidate = entry.strip().rstrip(".").lower()
        if not candidate:
            continue
        if norm_host == candidate or norm_host.endswith(f".{candidate}"):
            return True
    return False


def validate_outbound_url(
    url: str,
    *,
    allowed_hosts: Sequence[str] | None = None,
    require_https: bool = True,
    allow_private_ips: bool = False,
) -> str:
    """Validate URL scheme, explicit allowlist, and guard against SSRF / metadata IPs."""
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    if require_https and scheme != "https":
        raise ValueError("Outbound URL must use https://")
    if scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme: {scheme or 'empty'}")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise ValueError("Outbound URL must specify a hostname")
    if parsed.username or parsed.password:
        raise ValueError("Embedded URL credentials are forbidden")

    if allowed_hosts is not None and not _host_matches_allowlist(hostname, allowed_hosts):
        raise ValueError(f"Outbound hostname '{hostname}' is not in the configured allowlist")

    if not allow_private_ips:
        if hostname in {"localhost", "metadata.google.internal"}:
            raise ValueError(f"Blocked internal hostname: {hostname}")
        try:
            literal_ip = ipaddress.ip_address(hostname)
        except ValueError:
            literal_ip = None

        if literal_ip is not None:
            if _is_blocked_ip(literal_ip):
                raise ValueError(f"Blocked non-public target IP: {literal_ip}")
        else:
            try:
                target_port = parsed.port or (443 if scheme == "https" else 80)
                infos = socket.getaddrinfo(hostname, target_port)
            except OSError:
                infos = []
            for info in infos:
                raw_addr = str(info[4][0]).split("%", 1)[0]
                try:
                    resolved_ip = ipaddress.ip_address(raw_addr)
                except ValueError:
                    continue
                if _is_blocked_ip(resolved_ip):
                    raise ValueError(f"Hostname resolves to blocked internal IP: {resolved_ip}")

    return url.strip()
