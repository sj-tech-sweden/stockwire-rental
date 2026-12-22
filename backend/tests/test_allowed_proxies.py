from ipaddress import ip_address, ip_network

from app.allowed_proxies import allowed_proxies

# A container on 172.18.0.0/16 with the gateway 172.18.0.1.
ROUTES = """Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
eth0\t00000000\t010012AC\t0003\t0\t0\t0\t00000000\t0\t0\t0
eth0\t000012AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0
"""


def is_trusted(trusted: str, address: str) -> bool:
    return any(ip_address(address) in ip_network(entry) for entry in trusted.split(","))


def test_trusts_containers_on_the_own_network_but_not_the_gateway():
    trusted = allowed_proxies("", ROUTES)
    assert is_trusted(trusted, "127.0.0.1")
    assert is_trusted(trusted, "172.18.0.5")
    assert is_trusted(trusted, "172.18.255.254")
    assert not is_trusted(trusted, "172.18.0.1")
    assert not is_trusted(trusted, "172.19.0.5")


def test_adds_the_configured_proxy():
    trusted = allowed_proxies("10.0.0.5", ROUTES)
    assert is_trusted(trusted, "10.0.0.5")
    assert is_trusted(trusted, "172.18.0.5")


def test_keeps_the_wildcard_and_works_without_routes():
    assert allowed_proxies("*", ROUTES) == "*"
    assert allowed_proxies("", "") == "127.0.0.1"
