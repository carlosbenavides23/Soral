"""One authorized HTTP/1.1 exchange over a fresh PycURL handle."""
from contextlib import ExitStack
from hashlib import sha256
from ipaddress import IPv6Address
import math
import re
import socket
import ssl
import sys
from threading import Event
from time import monotonic

from .acquisition import (
    HEADER_TOKEN, AcquisitionError, AcquisitionRequest, ErrorCode, Exchange, HeaderBlock,
    Phase, Timings, TLSInfo, TransportProvenance,
)
from .destination import Address, Destination, canonical_ip

STATUS = re.compile(rb"HTTP/(1\.[01]) ([0-9]{3})(?:[ \t].*)?")
MAX_TIMEOUT_MS = 2_147_483_647
SOCKET_FLAGS = getattr(socket, "SOCK_CLOEXEC", 0) | getattr(socket, "SOCK_NONBLOCK", 0)


class TransportUnavailable(Exception):
    pass


def load_transport():
    try:
        import pycurl
    except (ImportError, OSError):
        raise TransportUnavailable from None
    if sys.platform == "win32" or not all(hasattr(pycurl, name) for name in (
        "OPENSOCKETFUNCTION", "PREREQFUNCTION", "PROTOCOLS", "PRIMARY_PORT",
    )):
        raise TransportUnavailable
    return pycurl


def transport_provenance(c) -> TransportProvenance:
    info = c.version_info()
    return TransportProvenance(c.version.split()[0].removeprefix("PycURL/"),
                               info[1], info[5] or None, ("1.1",))


def _target_matches(host: str, port: int, address: Address, expected_port: int) -> bool:
    try:
        return port == expected_port and "%" not in host and canonical_ip(host) == canonical_ip(str(address))
    except ValueError:
        return False


class Capture:
    def __init__(self, body_budget: int, header_budget: int):
        self.body_budget = body_budget
        self.header_budget = header_budget
        self.body = bytearray()
        self.blocks: list[HeaderBlock] = []
        self.fields: list[tuple[str, str]] = []
        self.block_status: int | None = None
        self.status: int | None = None
        self.version: str | None = None
        self.decoded = 0
        self.headers_read = 0
        self.headers_kept = 0
        self.error: tuple[ErrorCode, Phase] | None = None
        self.sent = None

    def finish_block(self):
        if self.block_status is not None or self.fields:
            kind = "trailer" if self.block_status is None else (
                "interim" if self.block_status < 200 and self.block_status != 101 else "final"
            )
            self.blocks.append(HeaderBlock(self.block_status, tuple(self.fields), kind))
            self.block_status = None
            self.fields.clear()

    def header(self, raw: bytes) -> int:
        self.headers_read += len(raw)
        if self.headers_read > self.header_budget:
            self.error = ("header_limit", "headers")
            return 0
        line = raw.rstrip(b"\r\n")
        if match := STATUS.fullmatch(line):
            self.finish_block()
            self.version = match[1].decode("ascii")
            self.block_status = int(match[2])
            if self.block_status >= 200 or self.block_status == 101:
                self.status = self.block_status
            if self.block_status == 101:
                self.headers_kept += len(raw)
                self.error = ("invalid_response", "headers")
                return 0
        elif not line:
            self.finish_block()
        else:
            field = _header_field(line)
            if field is None:
                self.error = ("invalid_response", "headers")
                return 0
            self.fields.append(field)
        self.headers_kept += len(raw)
        return len(raw)

    def finish_transfer(self, *, succeeded: bool) -> None:
        # libcurl may consume the terminating blank line of a nonempty
        # trailer block without delivering it to HEADERFUNCTION. On success
        # charge its HTTP/1.1 CRLF when no delimiter was already observed.
        if succeeded and self.error is None and self.block_status is None and self.fields:
            self.header(b"\r\n")
        self.finish_block()

    def write(self, chunk: bytes) -> int:
        self.decoded += len(chunk)
        room = self.body_budget - len(self.body)
        self.body.extend(chunk[:room])
        if len(chunk) > room:
            self.error = ("body_limit", "body")
            return 0
        return len(chunk)

    def outgoing(self, raw: bytes):
        # libcurl verbose output is intercepted. Only structured header lines are retained.
        self.sent = tuple(
            field for line in raw.split(b"\r\n")[1:] if (field := _header_field(line)) is not None
        )


def _header_field(line: bytes):
    name, sep, value = line.decode("latin-1").partition(":")
    if not sep or not HEADER_TOKEN.fullmatch(name):
        return None
    return name, value.strip(" \t")


def _timing(client, c, name: str) -> float | None:
    value = _info(client, c, name)
    return value / 1000 if value else None


def _info(client, c, name: str):
    try:
        return client.getinfo(getattr(c, name))
    except (AttributeError, c.error):
        return None


def _fingerprints(client, c) -> tuple[str, ...] | None:
    result = []
    for entry in _info(client, c, "INFO_CERTINFO") or ():
        for name, value in entry:
            if name == "Cert":
                try:
                    result.append(sha256(ssl.PEM_cert_to_DER_cert(value)).hexdigest())
                except ValueError:
                    continue
    return tuple(result) if result else None


def _failure(c, native_error: int, *, sent: bool, secure: bool, connected: bool):
    if native_error == c.E_OPERATION_TIMEDOUT:
        return "timeout", ("transfer" if sent else "tls" if secure and connected else "connect")
    if native_error == c.E_PEER_FAILED_VERIFICATION:
        return "tls_verification", "tls"
    if native_error in {c.E_SSL_CONNECT_ERROR, c.E_SSL_CACERT_BADFILE}:
        return "tls_error", "tls"
    if native_error == c.E_COULDNT_RESOLVE_HOST:
        return "dns_error", "destination"
    if native_error in {c.E_PARTIAL_FILE, c.E_RECV_ERROR} and sent:
        return "premature_close", "body"
    # PycURL can expose libcurl's old name for this error code.
    weird_reply = getattr(c, "E_WEIRD_SERVER_REPLY", getattr(c, "E_FTP_WEIRD_SERVER_REPLY", None))
    if native_error in {c.E_BAD_CONTENT_ENCODING, weird_reply, c.E_GOT_NOTHING} or (
        sent and native_error == c.E_UNSUPPORTED_PROTOCOL
    ):
        return "invalid_response", "transfer"
    return "connection_error", ("transfer" if sent else "connect")


def exchange(c, request: AcquisitionRequest, destination: Destination, address: Address, *,
             deadline: float, connect_deadline: float, body_budget: int,
             header_budget: int, hop: int, cancel: Event | None = None) -> tuple[Exchange | None, AcquisitionError | None]:
    capture = Capture(body_budget, header_budget)
    secure = destination.scheme == "https"
    rejected = False
    cancelled = False
    verified_peer = None

    def stopping():
        nonlocal cancelled
        if cancel is not None and cancel.is_set():
            cancelled = True
        return cancelled

    def open_socket(purpose, candidate):
        nonlocal rejected
        if stopping():
            return c.SOCKET_BAD
        valid = (
            purpose == c.SOCKTYPE_IPCXN and candidate.family in {socket.AF_INET, socket.AF_INET6}
            and candidate.socktype & ~SOCKET_FLAGS == socket.SOCK_STREAM and candidate.protocol in {0, socket.IPPROTO_TCP}
            and (candidate.family != socket.AF_INET6 or candidate.addr[3] == 0)
            and _target_matches(candidate.addr[0], candidate.addr[1], address, destination.port)
        )
        if not valid:
            rejected = True
            return c.SOCKET_BAD
        try:
            # Keep the Python socket alive while PycURL uses its descriptor.
            return sockets.enter_context(socket.socket(candidate.family, socket.SOCK_STREAM, candidate.protocol))
        except OSError:
            return c.SOCKET_BAD

    def check_peer(peer_ip, _local_ip, peer_port, _local_port):
        nonlocal rejected, verified_peer
        if stopping():
            return c.PREREQFUNC_ABORT
        if rejected or not _target_matches(peer_ip, peer_port, address, destination.port):
            rejected = True
            return c.PREREQFUNC_ABORT
        verified_peer = peer_ip
        return c.PREREQFUNC_OK

    with ExitStack() as sockets, c.Curl() as client:
        try:
            options = (
                (c.URL, destination.url), (c.PROTOCOLS, c.PROTO_HTTP | c.PROTO_HTTPS),
                (c.FOLLOWLOCATION, False), (c.PROXY, ""), (c.NOPROXY, "*"),
                (c.NETRC, c.NETRC_IGNORED), (c.NOSIGNAL, True),
                (c.FRESH_CONNECT, True), (c.FORBID_REUSE, True),
                (c.HTTP_VERSION, c.CURL_HTTP_VERSION_1_1),
                (c.PATH_AS_IS, True),
                (c.NOBODY, request.method == "HEAD"), (c.CUSTOMREQUEST, request.method),
                (c.USERAGENT, request.user_agent.encode("utf-8")),
                (c.HTTPHEADER, [
                    (f"{name}: {value}" if value else f"{name};").encode("utf-8")
                    for name, value in request.headers
                ]),
                (c.SSL_VERIFYPEER, request.settings.verify_tls),
                (c.SSL_VERIFYHOST, 2 if request.settings.verify_tls else 0),
                (c.ACCEPT_ENCODING, ""), (c.OPENSOCKETFUNCTION, open_socket),
                (c.PREREQFUNCTION, check_peer),
                (c.HEADERFUNCTION, capture.header), (c.WRITEFUNCTION, capture.write),
                (c.VERBOSE, True),
                (c.DEBUGFUNCTION, lambda kind, raw: (
                    capture.outgoing(raw) if kind == c.INFOTYPE_HEADER_OUT else None
                )),
            )
            for option, value in options:
                client.setopt(option, value)
            if cancel is not None:
                client.setopt(c.NOPROGRESS, False)
                client.setopt(c.XFERINFOFUNCTION, lambda *_: int(stopping()))
            if destination.literal is None:
                pinned = f"[{address}]" if isinstance(address, IPv6Address) else str(address)
                client.setopt(c.RESOLVE, [f"{destination.host}:{destination.port}:{pinned}"])
            if secure and hasattr(c, "OPT_CERTINFO"):
                try:
                    client.setopt(c.OPT_CERTINFO, True)
                except c.error:
                    pass  # Certificate summaries are optional.
            now = monotonic()
            remaining = deadline - now
            connect = min(connect_deadline - now, remaining)
            if connect <= 0:
                return None, AcquisitionError("timeout", "connect", hop)
            client.setopt(c.TIMEOUT_MS, math.ceil(min(remaining * 1000, MAX_TIMEOUT_MS)))
            client.setopt(c.CONNECTTIMEOUT_MS, math.ceil(min(connect * 1000, MAX_TIMEOUT_MS)))
        except (AttributeError, TypeError, ValueError, c.error):
            raise TransportUnavailable from None

        if stopping():
            return None, AcquisitionError("cancelled", "connect", hop)
        native_error = None
        try:
            client.perform()
        except c.error as exc:
            native_error = exc.args[0]
        peer_ip = _info(client, c, "PRIMARY_IP")
        peer_port = _info(client, c, "PRIMARY_PORT")
        if rejected or (peer_ip and not _target_matches(peer_ip, peer_port, address, destination.port)):
            return None, AcquisitionError("blocked_by_policy", "destination", hop)
        if native_error is None and verified_peer is None:
            return None, AcquisitionError("blocked_by_policy", "destination", hop)

        capture.finish_transfer(succeeded=native_error is None)
        connect_ms = _timing(client, c, "CONNECT_TIME_T")
        tls_ms = _timing(client, c, "APPCONNECT_TIME_T")
        failure = capture.error
        if failure is None and cancelled:
            failure = ("cancelled", "transfer" if capture.sent is not None else "connect")
        if failure is None and native_error is not None:
            failure = _failure(c, native_error, sent=capture.sent is not None, secure=secure, connected=connect_ms is not None)
        if failure is None and capture.status is None:
            failure = ("invalid_response", "headers")
        error = AcquisitionError(*failure, hop) if failure else None
        complete = error is None
        tls = None
        if secure:
            verification = None
            if error and error.code == "tls_verification":
                verification = "failed"
            elif tls_ms is not None:
                verification = "verified" if request.settings.verify_tls else "disabled"
            tls = TLSInfo(verification=verification, certificate_sha256=_fingerprints(client, c))
        encodings = [
            value.lower() for block in capture.blocks if block.kind == "final"
            for name, value in block.headers if name.lower() == "content-encoding"
        ]
        transferred = None
        if complete:
            if not encodings or encodings == ["identity"]:
                transferred = capture.decoded
            else:
                count = _info(client, c, "SIZE_DOWNLOAD_T")
                if isinstance(count, int) and count >= 0 and (count > 0 or not capture.decoded):
                    transferred = count
        observed_body = complete or capture.decoded > 0
        response = Exchange(
            requested_url=destination.url, effective_url=_info(client, c, "EFFECTIVE_URL"),
            method=request.method if capture.sent is not None else None, sent_headers=capture.sent,
            remote_ip=peer_ip or verified_peer, http_version=capture.version, status=capture.status,
            header_blocks=tuple(capture.blocks) if capture.headers_read else None,
            body=bytes(capture.body) if observed_body else None, complete=complete,
            transferred_bytes=transferred, decoded_bytes=capture.decoded if observed_body else None,
            header_bytes_encountered=capture.headers_read, header_bytes_retained=capture.headers_kept,
            tls=tls, timings=Timings(connect_ms, tls_ms, _timing(client, c, "STARTTRANSFER_TIME_T"),
                                    _timing(client, c, "TOTAL_TIME_T")),
        )
        return response, error
