"""Print the proxies that uvicorn may trust in a Docker Compose install.

The frontend container forwards the API and says which user a request comes from. Its address
changes, so trust the Docker network that this container is on. The gateway is left out: requests
that reach the published port 8000 from outside can arrive through it.
"""
from __future__ import annotations

import ipaddress
import os
from pathlib import Path

RTF_UP = 0x1
RTF_GATEWAY = 0x2


def _address(value: str) -> ipaddress.IPv4Address:
    return ipaddress.IPv4Address(int.from_bytes(bytes.fromhex(value), "little"))


def container_networks(route_table: str) -> list[ipaddress.IPv4Network]:
    """Networks in the text of ``/proc/net/route``, without the addresses of their gateways."""
    networks: list[ipaddress.IPv4Network] = []
    gateways: list[ipaddress.IPv4Address] = []
    for line in route_table.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8:
            continue
        flags = int(fields[3], 16)
        if flags & RTF_GATEWAY:
            gateways.append(_address(fields[2]))
        elif flags & RTF_UP and fields[7] != "00000000":
            networks.append(ipaddress.IPv4Network((_address(fields[1]), str(_address(fields[7])))))
    for gateway in gateways:
        single = ipaddress.IPv4Network(gateway)
        networks = [
            part
            for network in networks
            for part in (network.address_exclude(single) if gateway in network else [network])
        ]
    return sorted(networks)


def allowed_proxies(configured: str, route_table: str) -> str:
    configured = configured.strip()
    if configured == "*":
        return configured
    own = [str(network) for network in container_networks(route_table)]
    return ",".join([configured or "127.0.0.1", *own])


if __name__ == "__main__":
    try:
        routes = Path("/proc/net/route").read_text()
    except OSError:
        routes = ""
    print(allowed_proxies(os.getenv("FORWARDED_ALLOW_IPS", ""), routes))
