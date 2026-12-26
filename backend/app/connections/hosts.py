"""Decide which hosts we are willing to connect to.

Users choose the host, so without this check they could use our server to reach machines
that only our server can see.
"""

import asyncio
import ipaddress
import socket
from dataclasses import dataclass

from app.connections.errors import ConnectionProblem

IpAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
_DNS_TIMEOUT_SECONDS = 5

# IPv6 ranges that carry an IPv4 address inside, which could hide a private one.
_TUNNELS = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "2001::/32", "2002::/16")]
# Amazon's metadata service on IPv6. The IPv4 one is link-local, which is refused below.
_METADATA = ipaddress.ip_address("fd00:ec2::254")


@dataclass(frozen=True)
class Target:
    """The exact address to use. Looking the name up again could give a different answer."""

    hostname: str
    address: str
    is_public: bool


def _unwrap(ip: IpAddress) -> IpAddress:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        return ip.ipv4_mapped
    return ip


def is_allowed(address: str, allow_private: bool) -> bool:
    ip = _unwrap(ipaddress.ip_address(address))
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip == _METADATA:
        return False
    if any(ip in network for network in _TUNNELS if network.version == ip.version):
        return False
    return ip.is_global or (allow_private and (ip.is_private or ip.is_loopback))


async def resolve(hostname: str, port: int, *, allow_private: bool) -> Target:
    loop = asyncio.get_running_loop()
    try:
        async with asyncio.timeout(_DNS_TIMEOUT_SECONDS):
            found = await loop.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError, TimeoutError):
        raise ConnectionProblem("host_not_found") from None

    addresses = [str(entry[4][0]).split("%")[0] for entry in found]
    # One bad address is enough to refuse. A mixed answer is a known trick.
    if not addresses or not all(is_allowed(address, allow_private) for address in addresses):
        raise ConnectionProblem("host_not_allowed")
    # "localhost" often gives ::1 first, but many local databases listen on IPv4 only.
    address = min(addresses, key=lambda a: ipaddress.ip_address(a).version)
    return Target(hostname, address, _unwrap(ipaddress.ip_address(address)).is_global)
