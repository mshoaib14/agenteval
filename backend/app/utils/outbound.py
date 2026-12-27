"""HTTP client for user-supplied URLs, guarded against SSRF and DNS rebinding.

The host is resolved once, every returned address is checked, and the connection is made to the checked
address. A second DNS answer therefore cannot redirect the request after validation.
"""

import asyncio
import ipaddress
import socket
from fnmatch import fnmatch
from typing import Any

import httpx2

from app.core.config import get_settings
from app.core.exceptions import InvalidInputError

MAX_RESPONSE_BYTES = 5 * 1024 * 1024


class BlockedDestinationError(InvalidInputError):
    code = "destination_blocked"


def _matches(host: str, patterns: list[str]) -> bool:
    return any(fnmatch(host.lower(), pattern.lower()) for pattern in patterns)


def is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if embedded is not None:
            return is_public_address(str(embedded))
        if ip in ipaddress.ip_network("64:ff9b::/96"):  # NAT64 embeds an IPv4 address
            return is_public_address(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
    return ip.is_global and not ip.is_multicast


def check_url(url: str) -> httpx2.URL:
    """Validate the parts of a URL that do not need DNS."""
    settings = get_settings()
    try:
        parsed = httpx2.URL(url)
    except (httpx2.InvalidURL, TypeError) as exc:
        raise BlockedDestinationError("That is not a valid URL.") from exc
    host = parsed.host
    if not host:
        raise BlockedDestinationError("The URL needs a host name.")
    trusted_private = _matches(host, settings.outbound_private_hosts)
    if parsed.scheme != "https" and not (parsed.scheme == "http" and (settings.outbound_allow_http or trusted_private)):
        raise BlockedDestinationError("Only https:// URLs are allowed.")
    if parsed.userinfo:
        raise BlockedDestinationError("Remove the username and password from the URL.")
    if settings.outbound_allowed_hosts and not (trusted_private or _matches(host, settings.outbound_allowed_hosts)):
        raise BlockedDestinationError(f"{host} is not on this deployment's outbound allowlist.")
    return parsed


async def resolve_checked(host: str, port: int) -> str:
    """Resolve a host and return one address, refusing if any answer is not public."""
    trusted_private = _matches(host, get_settings().outbound_private_hosts)
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise BlockedDestinationError(f"{host} could not be resolved.") from exc
    addresses = [str(info[4][0]) for info in infos]
    if not addresses:
        raise BlockedDestinationError(f"{host} could not be resolved.")
    if not trusted_private and not all(is_public_address(address) for address in addresses):
        raise BlockedDestinationError(f"{host} resolves to a private or reserved address.")
    return addresses[0]


class GuardedTransport(httpx2.AsyncBaseTransport):
    def __init__(self) -> None:
        # trust_env is off: a proxy would do its own DNS lookup, after our check.
        self._inner = httpx2.AsyncHTTPTransport(trust_env=False, retries=0)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        url = check_url(str(request.url))
        port = url.port or (443 if url.scheme == "https" else 80)
        address = await resolve_checked(url.host, port)
        request.headers["Host"] = url.netloc.decode("ascii")
        request.url = request.url.copy_with(host=address)
        if url.scheme == "https":
            request.extensions = {**request.extensions, "sni_hostname": url.host}
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def guarded_client(*, timeout: float = 30.0, headers: dict[str, str] | None = None) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=GuardedTransport(), timeout=timeout, headers=headers, follow_redirects=False)


async def request_json(
    client: httpx2.AsyncClient, method: str, url: str, **kwargs: Any
) -> tuple[int, bytes, httpx2.Headers]:
    """Send a request and read at most MAX_RESPONSE_BYTES of the reply."""
    async with client.stream(method, url, **kwargs) as response:
        chunks: list[bytes] = []
        size = 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > MAX_RESPONSE_BYTES:
                raise InvalidInputError("The response was larger than 5 MB.", code="response_too_large")
            chunks.append(chunk)
        return response.status_code, b"".join(chunks), response.headers
