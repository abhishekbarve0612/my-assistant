"""Fetching one public web page, for "save this URL as a source".

Only public addresses are reachable. The host is resolved when the connection is made, every
address it resolves to must be public, and the connection goes to the address that was
checked, so a DNS answer that changes between a check and the connection cannot redirect
it. Redirects are followed by hand, and each hop is checked the same way, so a public page
cannot forward the fetch into loopback, private, or link-local networks (IPv4 or IPv6,
including IPv4-mapped IPv6). TLS still verifies the original host name.

Each fetch is a fresh client: no cookies, no proxy settings from the environment, and no
credentials in the URL. At most 2 MiB of decoded content, 15 seconds in all, five redirects,
and only HTML, Markdown, plain text, or PDF.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

from assistant.core.contracts import DomainError
from assistant.sources.models import DOCX_TYPE, SourceInput

MAX_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 15.0
MAX_REDIRECTS = 5
MAX_URL = 2_000
PORTS = {"http": 80, "https": 443}
TYPES = {
    "text/html": "html",
    "application/xhtml+xml": "html",
    "text/markdown": "markdown",
    "text/x-markdown": "markdown",
    "text/plain": "text",
    "application/pdf": "pdf",
    DOCX_TYPE: "docx",
}
REDIRECTS = {301, 302, 303, 307, 308}
USER_AGENT = "PersonalAssistant/1 (saving a page the owner asked for)"

Resolver = Callable[[str, int], Awaitable[list[str]]]
# Tests route a checked public address to a local server; nothing else uses it.
Dial = Callable[[str, int], tuple[str, int]]


async def system_resolver(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(info[4][0] for info in infos))


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


class BlockedAddress(Exception):
    def __init__(self, host: str) -> None:
        super().__init__(host)
        self.host = host


class PinnedBackend(httpcore.AsyncNetworkBackend):
    """Resolves at connect time, refuses any non-public answer, connects to that address."""

    def __init__(self, resolver: Resolver, dial: Dial | None = None) -> None:
        self.resolver = resolver
        self.dial = dial
        self.inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109 - httpcore's interface
        local_address: str | None = None,
        socket_options=None,
    ) -> httpcore.AsyncNetworkStream:
        addresses = await resolve(self.resolver, host, port)
        address = addresses[0]
        target = self.dial(address, port) if self.dial else (address, port)
        return await self.inner.connect_tcp(
            target[0], target[1], timeout=timeout, socket_options=socket_options
        )

    async def connect_unix_socket(self, *args, **kwargs):
        raise BlockedAddress("unix socket")

    async def sleep(self, seconds: float) -> None:
        await self.inner.sleep(seconds)


async def resolve(resolver: Resolver, host: str, port: int) -> list[str]:
    host = host.strip("[]")
    try:
        ipaddress.ip_address(host.split("%", 1)[0])
        addresses = [host]
    except ValueError:
        try:
            addresses = await resolver(host, port)
        except OSError:
            raise DomainError("fetch_failed", f"Could not find {host}.") from None
    if not addresses or not all(is_public(a) for a in addresses):
        raise BlockedAddress(host)
    return addresses


def check_url(url: str) -> tuple[str, str, int]:
    """(scheme, host, port) of a URL the fetcher may request, or DomainError."""
    if not isinstance(url, str) or len(url) > MAX_URL:
        raise DomainError("url_invalid", "That is not a web address I can fetch.")
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        raise DomainError("url_invalid", "That is not a web address I can fetch.") from None
    if parts.scheme not in PORTS or not parts.hostname:
        raise DomainError("url_invalid", "Only http and https addresses can be fetched.")
    if parts.username or parts.password:
        raise DomainError("url_invalid", "Addresses with a user name or password are refused.")
    port = port or PORTS[parts.scheme]
    if port != PORTS[parts.scheme]:
        raise DomainError("url_invalid", "Only the standard web ports can be fetched.")
    return parts.scheme, parts.hostname, port


def _transport(backend: PinnedBackend) -> httpx.AsyncHTTPTransport:
    transport = httpx.AsyncHTTPTransport(trust_env=False, retries=0)
    # Same pool httpx builds, with the pinned backend underneath.
    transport._pool = httpcore.AsyncConnectionPool(
        ssl_context=httpx.create_ssl_context(trust_env=False),
        network_backend=backend,
        max_connections=1,
        retries=0,
    )
    return transport


def _title(kind: str, data: bytes, fallback: str) -> str:
    if kind == "html":
        match = re.search(rb"<title[^>]*>(.*?)</title>", data[:65_536], re.I | re.S)
        if match:
            title = " ".join(match.group(1).decode("utf-8", "replace").split())
            if title:
                return title[:200]
    return fallback[:200]


class PublicFetcher:
    def __init__(
        self,
        resolver: Resolver = system_resolver,
        *,
        dial: Dial | None = None,
        timeout: float = TIMEOUT_SECONDS,
        max_bytes: int = MAX_BYTES,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        extra_types: dict[str, str] | None = None,
    ) -> None:
        self.resolver = resolver
        self.dial = dial
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.clock = clock
        self.types = {**TYPES, **(extra_types or {})}

    async def fetch(self, url: str) -> SourceInput:
        """One page as a SourceInput, or DomainError: url_invalid, url_blocked,
        fetch_failed, fetch_too_large, fetch_unsupported_type, fetch_timeout."""
        try:
            async with asyncio.timeout(self.timeout):
                return await self._fetch(url)
        except TimeoutError:
            raise DomainError("fetch_timeout", "The page took too long to load.") from None
        except BlockedAddress:
            raise DomainError(
                "url_blocked", "That address is not on the public internet, so I won't fetch it."
            ) from None

    async def _fetch(self, url: str) -> SourceInput:
        backend = PinnedBackend(self.resolver, self.dial)
        current = url.strip() if isinstance(url, str) else url
        async with httpx.AsyncClient(
            transport=_transport(backend),
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": USER_AGENT, "Accept": ", ".join(self.types)},
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                _, host, port = check_url(current)
                # An early, cheap refusal; the connection itself checks again.
                await resolve(self.resolver, host, port)
                try:
                    async with client.stream("GET", current) as response:
                        if response.status_code in REDIRECTS:
                            location = response.headers.get("location")
                            if not location:
                                raise DomainError("fetch_failed", "The page redirected nowhere.")
                            current = urljoin(current, location)
                            continue
                        return await self._read(url, current, response)
                except httpx.HTTPError as exc:
                    if isinstance(exc.__cause__, BlockedAddress):
                        raise exc.__cause__ from None
                    raise DomainError("fetch_failed", "The page could not be loaded.") from None
                finally:
                    client.cookies.clear()  # nothing from one hop reaches the next
        raise DomainError("fetch_failed", "The page redirected too many times.")

    async def _read(self, url: str, final_url: str, response: httpx.Response) -> SourceInput:
        if response.status_code != 200:
            raise DomainError(
                "fetch_failed", f"The page answered with status {response.status_code}."
            )
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        kind = self.types.get(content_type)
        if kind is None:
            raise DomainError(
                "fetch_unsupported_type",
                "Only web pages, Markdown, plain text, PDFs, and Word files can be saved.",
                details={"content_type": content_type},
            )
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > self.max_bytes:
            raise DomainError("fetch_too_large", "That page is larger than 2 MiB.")
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data += chunk
            if len(data) > self.max_bytes:
                raise DomainError("fetch_too_large", "That page is larger than 2 MiB.")
        host = urlsplit(final_url).hostname or "page"
        return SourceInput(
            kind=kind,
            name=_title(kind, bytes(data), host),
            data=bytes(data),
            origin={
                "kind": "url",
                "url": url,
                "final_url": final_url,
                "content_type": content_type,
                "fetched_at": self.clock().isoformat(),
            },
        )
