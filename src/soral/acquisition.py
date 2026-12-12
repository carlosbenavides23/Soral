"""Transport-independent contracts for single-URL HTTP acquisition."""
from dataclasses import dataclass, field
from datetime import datetime
import re
from typing import Literal
from urllib.parse import urljoin

from .contracts import ResultError

HEADER_TOKEN = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
Header = tuple[str, str]
MissingReason = Literal["unsupported", "unavailable", "not_applicable", "redacted"]
Outcome = Literal["complete", "partial", "failed"]
ErrorCode = Literal[
    "transport_unavailable", "blocked_by_policy", "private_destination", "redirect_limit", "dns_error",
    "tls_error", "tls_verification", "connection_error", "timeout", "premature_close", "body_limit",
    "header_limit", "invalid_response", "unsafe_request_header", "cancelled",
]
Phase = Literal["setup", "destination", "connect", "tls", "headers", "body", "redirect", "transfer"]

ERROR_MESSAGES: dict[ErrorCode, str] = {
    "cancelled": "Acquisition cancelled.",
    "transport_unavailable": "HTTP transport is unavailable. A compatible PycURL/libcurl build with destination checks is required.",
    "blocked_by_policy": "The destination was blocked by network policy.",
    "private_destination": "Private or local destination blocked. Use --allow-private to permit it explicitly.",
    "redirect_limit": "The redirect limit was reached.",
    "dns_error": "Destination resolution failed.",
    "tls_error": "TLS negotiation or verification failed.",
    "tls_verification": "TLS certificate verification failed. Check the server certificate and trusted CA configuration.",
    "connection_error": "Connection failed.",
    "timeout": "The operation timed out.",
    "premature_close": "The response ended before the transfer completed.",
    "body_limit": "The decoded body limit was reached.",
    "header_limit": "The header limit was reached.",
    "unsafe_request_header": "A custom header conflicts with HTTP destination or framing policy.",
    "invalid_response": "The response could not be read as HTTP.",
}


REDIRECT_STATUSES = {301, 302, 303, 307, 308}
POLICY_FAILURES = {"blocked_by_policy", "private_destination", "redirect_limit"}


def redirect_destination(source: str, locations: list[str]) -> str | None:
    if len(locations) != 1:
        return None
    location = locations[0]
    if not location or "\\" in location or any(
        c.isspace() or ord(c) < 32 or ord(c) == 127 for c in location
    ):
        return None
    try:
        return urljoin(source, location)
    except ValueError:
        return None


def classify_outcome(error_code: str | None, *, complete: bool, has_data: bool) -> Outcome:
    if error_code in POLICY_FAILURES:
        return "failed"
    if complete and error_code is None:
        return "complete"
    return "partial" if complete or has_data else "failed"


@dataclass(frozen=True)
class AcquisitionSettings:
    connect_timeout: float = 5.0
    timeout: float = 30.0
    max_body_size: int = 10 * 1024 * 1024
    max_header_size: int = 128 * 1024
    max_redirects: int = 5
    redirect_mode: Literal["never", "prompt", "follow"] = "never"
    allow_private: bool = False
    verify_tls: bool = True


@dataclass(frozen=True)
class AcquisitionRequest:
    original_url: str
    method: Literal["GET", "HEAD", "OPTIONS"]
    user_agent: str
    headers: tuple[Header, ...]
    settings: AcquisitionSettings


@dataclass(frozen=True)
class AcquisitionError(ResultError):
    code: ErrorCode
    message: str = field(init=False)
    phase: Phase
    hop_index: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "message", ERROR_MESSAGES[self.code])


@dataclass(frozen=True)
class HeaderBlock:
    status: int | None
    headers: tuple[Header, ...]
    kind: Literal["interim", "final", "trailer"]


@dataclass(frozen=True)
class TLSInfo:
    verification: Literal["verified", "failed", "disabled"] | None = None
    protocol: str | None = None
    cipher: str | None = None
    certificate_sha256: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Timings:
    connect_ms: float | None = None
    tls_ms: float | None = None
    first_byte_ms: float | None = None
    total_ms: float | None = None


@dataclass(frozen=True)
class Exchange:
    requested_url: str
    effective_url: str | None = None
    method: str | None = None
    sent_headers: tuple[Header, ...] | None = None
    remote_ip: str | None = None
    http_version: str | None = None
    status: int | None = None
    header_blocks: tuple[HeaderBlock, ...] | None = None
    body: bytes | None = None
    complete: bool = False
    transferred_bytes: int | None = None
    decoded_bytes: int | None = None
    header_bytes_encountered: int | None = None
    header_bytes_retained: int | None = None
    tls: TLSInfo | None = None
    timings: Timings | None = None

    @property
    def retained_bytes(self) -> int | None:
        return None if self.body is None else len(self.body)

    @property
    def has_partial_data(self) -> bool:
        return bool(self.body or any(
            block.status is not None or block.headers for block in self.header_blocks or ()
        ))


@dataclass(frozen=True)
class Redirect:
    source_url: str
    status: int
    proposed_url: str | None
    decision: Literal["followed", "declined", "blocked", "not_followed", "limit", "invalid"]
    reason: Literal["automatic", "confirmed", "user_declined", "non_interactive",
                    "blocked_by_policy", "redirect_limit", "invalid_destination"]


@dataclass(frozen=True)
class ObservedExchange:
    hop_index: int
    exchange: Exchange
    missing: dict[str, MissingReason]


@dataclass(frozen=True)
class TransportProvenance:
    pycurl: str
    libcurl: str
    tls_backend: str | None
    http_versions: tuple[str, ...]


@dataclass(frozen=True)
class AcquisitionResult:
    original_url: str
    started_at: datetime
    elapsed_ms: float | None = None
    response: Exchange | None = None
    redirects: tuple[Redirect, ...] = ()
    error: AcquisitionError | None = None
    # Override default reasons using JSON Pointer paths, e.g. /response/tls.
    missing: dict[str, MissingReason] = field(default_factory=dict)

    history: tuple[ObservedExchange, ...] = ()
    selected_exchange_index: int | None = None
    producer: TransportProvenance | None = None

    @property
    def outcome(self) -> Outcome:
        response = self.response
        return classify_outcome(
            self.error.code if self.error else None,
            complete=response.complete if response else False,
            has_data=response.has_partial_data if response else False,
        )

    @property
    def exit_code(self) -> int:
        return {"complete": 0, "partial": 3, "failed": 1}[self.outcome]
