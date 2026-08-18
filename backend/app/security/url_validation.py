import ipaddress
import os
import socket
from urllib.parse import urlparse


BLOCKED_HOSTNAMES = {"localhost", "metadata.google.internal"}
BLOCKED_IPS = {
    ipaddress.ip_address("169.254.169.254"),
}


def allow_private_custom_model_urls() -> bool:
    return os.getenv("ALLOW_PRIVATE_CUSTOM_MODEL_URLS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def validate_custom_model_url(url: str) -> str:
    normalized = url.strip().rstrip("/")
    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Only http:// and https:// endpoints are allowed.")
    if not parsed.netloc or not parsed.hostname:
        raise ValueError("Endpoint must include a valid hostname.")
    if parsed.username or parsed.password:
        raise ValueError("Endpoint URL must not contain embedded credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("Endpoint URL must not contain query strings or fragments.")
    if parsed.hostname.lower() in BLOCKED_HOSTNAMES:
        _reject_private(parsed.hostname)

    if allow_private_custom_model_urls():
        return normalized

    for address in _resolve_host(parsed.hostname):
        _assert_public_address(address)
    return normalized


def _resolve_host(hostname: str) -> list[ipaddress._BaseAddress]:
    try:
        literal = ipaddress.ip_address(hostname)
        return [literal]
    except ValueError:
        pass

    try:
        resolved = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as error:
        raise ValueError("Endpoint hostname cannot be resolved.") from error

    addresses = []
    for item in resolved:
        address = item[4][0]
        try:
            addresses.append(ipaddress.ip_address(address))
        except ValueError:
            continue
    if not addresses:
        raise ValueError("Endpoint hostname cannot be resolved.")
    return addresses


def _assert_public_address(address: ipaddress._BaseAddress) -> None:
    if address in BLOCKED_IPS:
        _reject_private(str(address))
    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    ):
        _reject_private(str(address))


def _reject_private(value: str) -> None:
    raise ValueError(
        "Endpoint resolves to a private, local, or metadata address and is blocked."
    )
