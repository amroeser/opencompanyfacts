"""Outgoing requests to addresses a user typed in (digest webhooks, admin webhooks): never to internal networks.

A user-supplied URL could point this server at itself, the database, a file server, a router or a cloud metadata service
(server-side request forgery). Two checks, both always on (not only in production):

- url_problem(url): when the URL is saved. The host must resolve, and to public addresses only.
- guarded_client(): when sending. The connection itself resolves the host again and connects only to an address
  that passed the check (the checked address is the one dialled; TLS still verifies the host name), so a DNS answer
  that changes between saving and sending (DNS rebinding) cannot reach an internal address. Redirects are not
  followed and proxy settings from the environment are ignored.

Blocked: private (RFC 1918, ULA), loopback, link-local (169.254.0.0/16 with the cloud metadata address, fe80::/10),
shared address space (100.64.0.0/10), reserved, multicast, unspecified and every other address that is not globally
routable, also inside IPv4-mapped or NAT64 IPv6 addresses.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpcore
import httpx

METADATA_HOSTS = {"metadata.google.internal", "metadata", "instance-data", "instance-data.ec2.internal"}
NAT64 = ipaddress.ip_network("64:ff9b::/96")


class BlockedAddress(httpcore.ConnectError):
    """The host resolved to an address this server must not connect to."""


def blocked_ip(addr: str | ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True for every address that is not a public unicast address."""
    try:
        ip = ipaddress.ip_address(str(addr).split("%", 1)[0])
    except ValueError:
        return True
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour or (ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF) if ip in NAT64 else None)
        if inner is not None and blocked_ip(inner):
            return True
    return (not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
            or ip.is_unspecified)


def resolve(host: str, port: int) -> list[str]:
    """Every address of the host (tests replace this function)."""
    return list(dict.fromkeys(ai[4][0] for ai in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)))


def checked_addresses(host: str, port: int) -> list[str]:
    """The addresses of host, if every one is public; raises BlockedAddress otherwise (also when it does not resolve)."""
    h = (host or "").strip("[]").rstrip(".").lower()
    if not h or h in METADATA_HOSTS or h == "localhost" or h.endswith((".localhost", ".internal", ".local")):
        raise BlockedAddress(f"blocked host {host!r}")
    try:
        ipaddress.ip_address(h.split("%", 1)[0])
        addrs = [h]
    except ValueError:
        try:
            addrs = resolve(h, port)
        except (socket.gaierror, UnicodeError) as e:
            raise BlockedAddress(f"host {host!r} does not resolve") from e
    if not addrs:
        raise BlockedAddress(f"host {host!r} does not resolve")
    bad = [a for a in addrs if blocked_ip(a)]
    if bad:
        raise BlockedAddress(f"host {host!r} resolves to a private or internal address")
    return addrs


def url_problem(url: str, *, require_https: bool = False) -> str | None:
    """Why this URL must not be called, or None (resolves the host: every address must be public)."""
    try:
        u = urlparse(url)
        port = u.port
    except ValueError:
        return "URL is not valid"
    if u.scheme not in ("https", "http") or not u.hostname:
        return "URL must be http(s) with a host"
    if u.username or u.password:
        return "credentials in the URL are not allowed"
    if require_https and u.scheme != "https":
        return "endpoints must use https"
    try:
        checked_addresses(u.hostname, port or (443 if u.scheme == "https" else 80))
    except BlockedAddress as e:
        msg = str(e)
        return "host does not resolve" if "does not resolve" in msg else "host resolves to a private or internal address"
    return None


class GuardedBackend(httpcore.SyncBackend):
    """Resolves the host itself and dials only addresses that passed the check."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        last: Exception | None = None
        for addr in checked_addresses(host, port):
            try:
                return super().connect_tcp(addr, port, timeout=timeout, local_address=local_address, socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as e:
                last = e
        raise last or BlockedAddress(f"host {host!r} does not resolve")


def guarded_transport() -> httpx.HTTPTransport:
    t = httpx.HTTPTransport(trust_env=False, retries=0)
    t._pool = httpcore.ConnectionPool(ssl_context=t._pool._ssl_context, max_connections=10, max_keepalive_connections=5,
                                      keepalive_expiry=5.0, http1=True, http2=False, network_backend=GuardedBackend())
    return t


def guarded_client(timeout: float = 15) -> httpx.Client:
    """An httpx client for user-supplied URLs: checked addresses only, no redirects, no proxies from the environment."""
    return httpx.Client(transport=guarded_transport(), timeout=timeout, follow_redirects=False, trust_env=False)
