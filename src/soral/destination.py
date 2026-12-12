"""Normalize HTTP authorities and authorize the exact endpoint before connecting."""
from dataclasses import dataclass
import ipaddress
from queue import Empty, Queue
import re
import socket
from threading import Event, Semaphore, Thread
from time import monotonic
from urllib.parse import quote, urlsplit, urlunsplit

from .acquisition import ErrorCode
from .contracts import sanitize

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
GLOBAL_V6 = ipaddress.IPv6Network("2000::/3")
SPECIAL_V6 = (ipaddress.IPv6Network("2001::/23"), ipaddress.IPv6Network("3fff::/20"))
SPECIAL_V4 = ipaddress.IPv4Network("192.0.0.0/24")
TRANSITION = tuple(map(ipaddress.IPv6Network, (
    "64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32",
)))


class DestinationError(Exception):
    def __init__(self, code: ErrorCode):
        self.code = code


@dataclass(frozen=True)
class Destination:
    url: str
    scheme: str
    host: str
    port: int
    literal: Address | None

    @property
    def origin(self) -> tuple[str, str, int]:
        return self.scheme, self.host, self.port


def parse_destination(url: str) -> Destination:
    try:
        if "\\" in url or sanitize(url) != url or any(c.isspace() for c in url):
            raise ValueError
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or "@" in parts.netloc:
            raise ValueError
        if "%" in parts.hostname:  # Includes zone identifiers and encoded authority delimiters.
            raise ValueError
        default = 443 if parts.scheme == "https" else 80
        port = default if parts.port is None else parts.port
        authority_pattern = r"\[[^\]]+\](?::[0-9]+)?" if ":" in parts.hostname else r"[^:]+(?::[0-9]+)?"
        if port == 0 or not re.fullmatch(authority_pattern, parts.netloc):
            raise ValueError
        try:
            literal = ipaddress.ip_address(parts.hostname)
        except ValueError:
            literal = None
        if literal is None:
            host = parts.hostname.encode("idna").decode("ascii").lower()
            labels = host.removesuffix(".").split(".")
            if len(host) > 254 or not all(LABEL.fullmatch(s) for s in labels):
                raise ValueError
            # Avoid ambiguous numeric forms that libcurl or the OS can parse as IP literals.
            if re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]+)", labels[-1]):
                raise ValueError
            authority = host
        else:
            host = str(literal)
            authority = f"[{host}]" if literal.version == 6 else host
        if port != default:
            authority += f":{port}"
        path = quote(parts.path or "/", safe="/:@!$&'()*+,;=-._~%")
        query = quote(parts.query, safe="/?:@!$&'()*+,;=-._~%")
    except (ValueError, UnicodeError):
        raise DestinationError("blocked_by_policy") from None
    return Destination(urlunsplit((parts.scheme, authority, path, query, "")), parts.scheme, host, port, literal)


def canonical_ip(value: str) -> Address:
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def _allowed(address: Address, allow_private: bool) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.scope_id is not None:
        return False
    canonical = canonical_ip(str(address))
    if canonical.is_unspecified or canonical.is_multicast:
        return False
    if isinstance(canonical, ipaddress.IPv6Address) and any(canonical in block for block in TRANSITION):
        return False
    if canonical == ipaddress.IPv4Address("255.255.255.255"):
        return False
    if allow_private:
        return True
    if not canonical.is_global or canonical.is_reserved:
        return False
    if canonical.version == 6:
        return canonical in GLOBAL_V6 and not any(canonical in block for block in SPECIAL_V6)
    return canonical not in SPECIAL_V4


def _resolve(
    host: str, port: int, deadline: float, cancel: Event | None, slots: Semaphore | None,
) -> list[Address]:
    # getaddrinfo has no portable deadline. A late answer cannot start an
    # acquisition. In a batch the slot stays held until the native call returns.
    answer: Queue[list[Address] | DestinationError] = Queue(maxsize=1)

    def wait_time() -> float:
        if cancel is not None and cancel.is_set():
            raise DestinationError("cancelled")
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise DestinationError("timeout")
        return min(remaining, 0.05) if cancel is not None else remaining

    if slots is not None:
        while not slots.acquire(timeout=wait_time()):
            pass

    def lookup():
        try:
            if cancel is not None and cancel.is_set():
                return
            records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
            if any(family == socket.AF_INET6 and sockaddr[3] for family, _, _, _, sockaddr in records):
                answer.put(DestinationError("blocked_by_policy"))
                return
            answer.put([
                ipaddress.ip_address(sockaddr[0])
                for family, _, _, _, sockaddr in records
                if family in {socket.AF_INET, socket.AF_INET6}
            ])
        except (OSError, ValueError):
            answer.put([])
        finally:
            if slots is not None:
                slots.release()

    try:
        wait_time()
        Thread(target=lookup, daemon=True).start()
    except BaseException:
        if slots is not None:
            slots.release()
        raise

    while True:
        try:
            resolved = answer.get(timeout=wait_time())
            break
        except Empty:
            continue
    if isinstance(resolved, DestinationError):
        raise resolved
    return resolved


def authorize(
    destination: Destination, *, allow_private: bool, deadline: float, cancel: Event | None = None,
    slots: Semaphore | None = None,
) -> Address:
    if cancel is not None and cancel.is_set():
        raise DestinationError("cancelled")
    if destination.literal is not None:
        addresses = [destination.literal]
    else:
        addresses = _resolve(destination.host, destination.port, deadline, cancel, slots)
    if monotonic() >= deadline:
        raise DestinationError("timeout")
    if not addresses:
        raise DestinationError("dns_error")
    if any(not _allowed(address, allow_private) for address in addresses):
        private_only = all(_allowed(address, True) for address in addresses)
        raise DestinationError("private_destination" if private_only else "blocked_by_policy")
    return addresses[0]
