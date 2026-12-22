"""Safe outbound HTTP for integrations: URL checks and connections only to public hosts."""

import ipaddress
import socket
from http.client import HTTPConnection, HTTPSConnection
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import (
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from fastapi import HTTPException

# Restrict outbound integration tests to known, trusted API hosts.
# Keep this list aligned with supported integration providers.
ALLOWED_OUTBOUND_INTEGRATION_HOSTS = {
    "api.eventory.se",
    "api.eventory.cc",
    "api.productionplanner.io",
}


INTEGRATION_ALLOWED_HOSTS: dict[str, set[str]] = {
    "eventory": {"api.eventory.se", "api.eventory.cc"},
    "productionplanner": {"api.productionplanner.io"},
}


def _ensure_allowed_integration_host(plugin_key: str, raw_url: str) -> None:
    parsed = urlparse(str(raw_url or "").strip())
    hostname = (parsed.hostname or "").lower()
    allowed_hosts = INTEGRATION_ALLOWED_HOSTS.get(str(plugin_key or "").strip().lower(), set())
    if not hostname or (allowed_hosts and hostname not in allowed_hosts):
        raise HTTPException(status_code=400, detail="API URL host is not allowed for this integration")


def _canonicalize_allowed_integration_url(plugin_key: str, raw_url: str) -> str:
    parsed = urlparse(str(raw_url or "").strip())
    hostname = (parsed.hostname or "").lower()
    allowed_hosts = INTEGRATION_ALLOWED_HOSTS.get(str(plugin_key or "").strip().lower(), set())
    if not hostname or not allowed_hosts or hostname not in allowed_hosts:
        raise HTTPException(status_code=400, detail="API URL host is not allowed for this integration")
    canonical_host = hostname
    if parsed.port is not None:
        netloc = f"{canonical_host}:{parsed.port}"
    else:
        netloc = canonical_host
    return parsed._replace(netloc=netloc).geturl()


def _validate_outbound_integration_url(raw_url: str, *, allow_custom_public_host: bool = False) -> str:
    candidate = str(raw_url or "").strip()
    try:
        parsed = urlparse(candidate)
        hostname = parsed.hostname
    except ValueError:
        raise HTTPException(status_code=400, detail="API URL contains an invalid host")

    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="API URL must use http or https")

    if not hostname:
        raise HTTPException(status_code=400, detail="API URL must include a hostname")

    normalized_host = hostname.rstrip(".").lower()
    if not allow_custom_public_host and normalized_host not in ALLOWED_OUTBOUND_INTEGRATION_HOSTS:
        raise HTTPException(status_code=400, detail="API URL host is not allowed")

    if parsed.username is not None or parsed.password is not None:
        raise HTTPException(status_code=400, detail="API URL must not contain credentials")

    try:
        port = parsed.port
    except ValueError:
        raise HTTPException(status_code=400, detail="API URL contains an invalid port")

    if port is not None and port <= 0:
        raise HTTPException(status_code=400, detail="API URL port is invalid")

    try:
        resolved = socket.getaddrinfo(hostname, port or None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise HTTPException(status_code=400, detail="API URL host could not be resolved")

    if not resolved:
        raise HTTPException(status_code=400, detail="API URL host could not be resolved")

    for entry in resolved:
        address = entry[4][0]
        ip_obj = ipaddress.ip_address(address)
        if _is_disallowed_outbound_ip(ip_obj):
            raise HTTPException(status_code=400, detail="API URL resolves to a non-public IP address")

    return candidate


def _is_disallowed_outbound_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not ip_obj.is_global or ip_obj.is_multicast


class _DisallowedOutboundPeerURLError(URLError):
    pass


def _is_disallowed_outbound_peer_error(exc: URLError) -> bool:
    if isinstance(exc, _DisallowedOutboundPeerURLError):
        return True
    reason = getattr(exc, "reason", None)
    if isinstance(reason, _DisallowedOutboundPeerURLError):
        return True
    if isinstance(reason, str) and "disallowed network address" in reason.lower():
        return True
    return "disallowed network address" in str(exc).lower()


def _validate_connected_outbound_socket(sock: socket.socket):
    try:
        peer_ip = sock.getpeername()[0]
    except OSError as exc:
        try:
            sock.close()
        except OSError:
            pass  # the socket is being discarded anyway
        raise URLError("Unable to validate outbound peer address") from exc

    ip_obj = ipaddress.ip_address(peer_ip)
    if _is_disallowed_outbound_ip(ip_obj):
        try:
            sock.close()
        except OSError:
            pass  # the socket is being discarded anyway
        raise _DisallowedOutboundPeerURLError("Outbound connection resolved to a disallowed network address")


class _ValidatedHTTPConnection(HTTPConnection):
    def connect(self) -> None:
        super().connect()
        _validate_connected_outbound_socket(self.sock)


class _ValidatedHTTPSConnection(HTTPSConnection):
    def connect(self) -> None:
        # Perform TCP connect only (via HTTPConnection) so we can validate
        # the raw socket before the TLS handshake begins.
        HTTPConnection.connect(self)
        _validate_connected_outbound_socket(self.sock)
        # Now complete the TLS handshake, mirroring HTTPSConnection.connect.
        server_hostname = self._tunnel_host or self.host
        self.sock = self._context.wrap_socket(self.sock, server_hostname=server_hostname)


class _ValidatedHTTPHandler(HTTPHandler):
    def http_open(self, req):
        return self.do_open(_ValidatedHTTPConnection, req)


class _ValidatedHTTPSHandler(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_ValidatedHTTPSConnection, req)


def _open_outbound_integration_request(
    req: Request,
    timeout: int,
    *,
    allow_custom_public_host: bool = False,
):
    _validate_outbound_integration_url(
        req.full_url,
        allow_custom_public_host=allow_custom_public_host,
    )
    opener = build_opener(ProxyHandler({}), _NoRedirectHandler(), _ValidatedHTTPHandler(), _ValidatedHTTPSHandler())
    return opener.open(req, timeout=timeout)


def _validate_url_port(raw_url: str, label: str) -> None:
    value = str(raw_url or "").strip()
    if not value:
        return
    try:
        port = urlparse(value).port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{label} contains an invalid port") from exc
    if port is not None and port <= 0:
        raise HTTPException(status_code=422, detail=f"{label} contains an invalid port")


def _is_public_ip_address(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return ip.is_global


def _validate_outbound_api_url(raw_url: str) -> str:
    parsed = urlparse(str(raw_url or "").strip())
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("API URL must use http or https")
    if not parsed.hostname:
        raise ValueError("API URL hostname is required")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("API URL must not contain credentials")

    try:
        parsed_port = parsed.port
    except ValueError as exc:
        raise ValueError("API URL port is invalid") from exc
    if parsed_port is not None and parsed_port <= 0:
        raise ValueError("API URL port is invalid")
    resolved_port = parsed_port if parsed_port is not None else (443 if parsed.scheme == "https" else 80)

    try:
        resolved = socket.getaddrinfo(parsed.hostname, resolved_port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise ValueError("API URL hostname could not be resolved") from exc

    addresses = {str(entry[4][0]) for entry in resolved if entry and len(entry) > 4 and entry[4]}
    if not addresses:
        raise ValueError("API URL hostname could not be resolved")

    for candidate_ip in addresses:
        if not _is_public_ip_address(candidate_ip):
            raise ValueError("API URL resolves to a non-public IP address")

    hostname = str(parsed.hostname)
    netloc = f"[{hostname}]" if ":" in hostname else hostname
    if parsed_port is not None:
        netloc = f"{netloc}:{parsed_port}"
    return parsed._replace(netloc=netloc).geturl()


def _validate_integration_url(raw_url: str, label: str) -> None:
    value = str(raw_url or "").strip()
    if not value:
        raise HTTPException(status_code=422, detail=f"{label} is required")

    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=422, detail=f"{label} must be an absolute http(s) URL")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail=f"{label} must not contain embedded credentials")
    try:
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{label} contains an invalid port") from exc
    if port is not None and port <= 0:
        raise HTTPException(status_code=422, detail=f"{label} contains an invalid port")

    host = (parsed.hostname or "").strip()
    if not host:
        raise HTTPException(status_code=422, detail=f"{label} hostname is invalid")

    host_l = host.lower()
    if host_l in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(status_code=422, detail=f"{label} must not target localhost")

    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_blocked_ip(ip_obj):
            raise HTTPException(status_code=422, detail=f"{label} must not target private/reserved IP addresses")
        return
    except ValueError:
        # host is not an IP-address literal; fall through to DNS resolution below
        pass

    try:
        resolved = socket.getaddrinfo(host, None)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"{label} hostname could not be resolved: {exc}") from exc

    for item in resolved:
        candidate = item[4][0]
        try:
            ip_obj = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if _is_blocked_ip(ip_obj):
            raise HTTPException(status_code=422, detail=f"{label} resolves to private/reserved IP addresses")


def _is_blocked_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _url_origin(url: str) -> tuple[str, str, int] | None:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    try:
        port = parsed.port if parsed.port is not None else (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None
    return (parsed.scheme, parsed.hostname.lower(), port)


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, "redirect blocked", headers, fp)


def _is_same_origin_url(url: str, expected_origin: tuple[str, str, int]) -> bool:
    origin = _url_origin(url)
    return origin is not None and origin == expected_origin


def _is_public_http_url(url: str) -> bool:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        return False
    try:
        port = parsed.port
    except ValueError:
        return False
    if port is not None and port <= 0:
        return False
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    try:
        infos = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return False
    addresses = {info[4][0] for info in infos if info and len(info) > 4 and info[4]}
    if not addresses:
        return False
    try:
        return not any(_is_blocked_ip(ipaddress.ip_address(addr)) for addr in addresses)
    except ValueError:
        return False


def _response_peer_ip(response: object) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    seen: set[int] = set()
    stack: list[object] = [response]
    while stack:
        current = stack.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))

        sock = getattr(current, "_sock", None)
        if sock is not None:
            try:
                peer = sock.getpeername()
            except OSError:
                peer = None
            if isinstance(peer, tuple) and peer:
                try:
                    return ipaddress.ip_address(peer[0])
                except ValueError:
                    # peer address was not a parseable IP literal; ignore
                    pass

        for attr in ("fp", "raw"):
            nested = getattr(current, attr, None)
            if nested is not None:
                stack.append(nested)
    return None


def _ensure_public_response_peer(response: object, label: str) -> None:
    peer_ip = _response_peer_ip(response)
    if peer_ip is None:
        raise HTTPException(status_code=502, detail=f"{label} peer address could not be verified")
    if _is_disallowed_outbound_ip(peer_ip):
        raise HTTPException(status_code=502, detail=f"{label} connected to a non-public IP address")
