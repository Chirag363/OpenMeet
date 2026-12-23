"""Connections to addresses an operator typed in, kept away from the machine and network OpenMeet runs on."""

import asyncio
import ipaddress
import os
import socket
from urllib.parse import urlsplit

import httpcore2
import httpx2


class AddressError(ValueError):
    """The message is shown to the operator."""


NAT64 = ipaddress.ip_network("64:ff9b::/96")


def allowed_hosts() -> set[str]:
    """Private hosts the operator chose to trust, such as an MCP server on the same machine."""
    return {name.strip().lower() for name in os.getenv("OPENMEET_TOOL_HOSTS", "").split(",") if name.strip()}


def check_url(url: str) -> str:
    """The address without its query, for display. Raises AddressError if it cannot be used."""
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise AddressError("Enter a full address, such as https://example.com/mcp") from None
    if not host or parts.username or parts.password or parts.fragment:
        raise AddressError("Enter a full address, such as https://example.com/mcp")
    if parts.scheme != "https" and not (parts.scheme == "http" and host in allowed_hosts()):
        raise AddressError("Use an https address, or list a private host in OPENMEET_TOOL_HOSTS")
    shown = f"[{host}]" if ":" in host else host
    return f"{parts.scheme}://{shown}{f':{port}' if port else ''}{parts.path}"


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        # Some IPv6 addresses only wrap an IPv4 one, which is the one that counts.
        if ip in NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        elif ip.ipv4_mapped:
            ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


class PublicOnly(httpcore2.AsyncNetworkBackend):
    """Checks the address actually connected to, so a name that changes after a check gains nothing."""

    def __init__(self, backend: httpcore2.AsyncNetworkBackend | None = None):
        self._backend = backend or httpcore2.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if host.lower() not in allowed_hosts():
            try:
                found = await asyncio.wait_for(
                    asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM), timeout)
            except (OSError, TimeoutError):
                raise AddressError(f"Could not find {host}") from None
            addresses = [item[4][0] for item in found]
            if not addresses or not all(map(is_public, addresses)):
                raise AddressError(f"{host} is on a private network. List it in OPENMEET_TOOL_HOSTS to allow it")
            for address in addresses[:-1]:  # Such as an IPv6 address, inside a container that has no IPv6.
                try:
                    return await self._backend.connect_tcp(address, port, timeout, local_address, socket_options)
                except (httpcore2.ConnectError, httpcore2.ConnectTimeout):
                    continue
            host = addresses[-1]
        return await self._backend.connect_tcp(host, port, timeout, local_address, socket_options)

    async def connect_unix_socket(self, *_, **__):
        raise AddressError("Not a web address")

    async def sleep(self, seconds: float) -> None:
        await self._backend.sleep(seconds)


def public_client(**options) -> httpx2.AsyncClient:
    transport = httpx2.AsyncHTTPTransport(trust_env=False)
    transport._pool = httpcore2.AsyncConnectionPool(
        ssl_context=httpx2.create_ssl_context(), network_backend=PublicOnly())
    return httpx2.AsyncClient(transport=transport, trust_env=False, **options)
