"""Outbound HTTP with SSRF protection, size limits and polite per-host rate limiting.

* Only Amazon storefront hosts (pages) or Amazon media hosts (files) are allowed.
* Every hostname is resolved and rejected if any address is private, loopback,
  link-local, multicast or reserved.
* Redirects are followed manually and each hop is re-validated.
* Response bodies are streamed with a hard byte cap.
"""
from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from ..config import get_settings
from .marketplaces import is_allowed_media_host, marketplace_for_host
from .rate_limit import RateLimiter, get_rate_limiter


class FetchError(Exception):
    def __init__(self, code: str, message: str, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


HostPolicy = Callable[[str], bool]


def page_host_policy(host: str) -> bool:
    return marketplace_for_host(host) is not None


def media_host_policy(host: str) -> bool:
    return is_allowed_media_host(host)


def _resolve_is_public(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise FetchError("dns_error", f"Could not resolve {host}") from exc
    for info in infos:
        addr = ipaddress.ip_address(info[4][0])
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_multicast
            or addr.is_reserved
            or addr.is_unspecified
        ):
            return False
    return True


def validate_url(url: str, policy: HostPolicy, resolve: bool = True) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise FetchError("blocked_url", f"Scheme not allowed: {parts.scheme}")
    if parts.username or parts.password:
        raise FetchError("blocked_url", "Credentials in URL are not allowed")
    host = (parts.hostname or "").lower()
    try:
        ipaddress.ip_address(host)
        raise FetchError("blocked_url", "IP-literal hosts are not allowed")
    except ValueError:
        pass
    if not host or not policy(host):
        raise FetchError("blocked_url", f"Host not allowed: {host}")
    if parts.port not in (None, 80, 443):
        raise FetchError("blocked_url", "Port not allowed")
    if resolve and not _resolve_is_public(host):
        raise FetchError("blocked_url", f"Host {host} resolves to a non-public address")
    return host


@dataclass
class FetchResult:
    url: str
    status: int
    headers: dict[str, str]
    content: bytes

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


class SafeHttpClient:
    def __init__(
        self,
        client: httpx.Client | None = None,
        limiter: RateLimiter | None = None,
        resolve_dns: bool | None = None,
    ):
        s = get_settings()
        self.settings = s
        self.client = client or httpx.Client(
            timeout=httpx.Timeout(s.request_timeout_seconds),
            follow_redirects=False,
            headers={
                "User-Agent": s.user_agent,
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        self.limiter = limiter or get_rate_limiter()
        self.resolve_dns = s.ssrf_resolve_dns if resolve_dns is None else resolve_dns

    def close(self) -> None:
        self.client.close()

    def get(
        self,
        url: str,
        policy: HostPolicy,
        max_bytes: int,
        min_interval: float,
        accept: str = "*/*",
        max_redirects: int = 5,
    ) -> FetchResult:
        current = url
        for _ in range(max_redirects + 1):
            host = validate_url(current, policy, resolve=self.resolve_dns)
            self.limiter.wait(host, min_interval)
            try:
                with self.client.stream("GET", current, headers={"Accept": accept}) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location")
                        if not location:
                            raise FetchError("http_error", "Redirect without location", resp.status_code)
                        current = urljoin(current, location)
                        continue
                    declared = resp.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > max_bytes:
                        raise FetchError("too_large", f"File larger than {max_bytes} bytes", resp.status_code)
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise FetchError("too_large", f"File larger than {max_bytes} bytes", resp.status_code)
                        chunks.append(chunk)
                    return FetchResult(
                        url=current,
                        status=resp.status_code,
                        headers={k.lower(): v for k, v in resp.headers.items()},
                        content=b"".join(chunks),
                    )
            except httpx.TimeoutException as exc:
                raise FetchError("timeout", f"Timed out fetching {current}") from exc
            except httpx.HTTPError as exc:
                raise FetchError("network_error", f"Network error: {exc}") from exc
        raise FetchError("too_many_redirects", "Too many redirects")
