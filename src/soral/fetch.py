"""Single-URL acquisition and redirect orchestration."""
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from threading import Event, Semaphore
from time import monotonic
from urllib.parse import urljoin

from . import __version__
from .acquisition import AcquisitionError, AcquisitionRequest, AcquisitionResult, Exchange, ObservedExchange, Redirect
from .destination import DestinationError, authorize, parse_destination
from .http_transport import TransportUnavailable, exchange, load_transport, transport_provenance

REDIRECT_STATUSES = {301, 302, 303, 307, 308}
RESERVED_HEADERS = {
    "connection", "content-length", "expect", "host", "http2-settings", "keep-alive",
    "te", "trailer", "transfer-encoding", "upgrade",
}


def _locations(response: Exchange) -> list[str]:
    return [
        value for block in response.header_blocks or () if block.kind == "final"
        for name, value in block.headers if name.lower() == "location"
    ]


def fetch(
    request: AcquisitionRequest, *, confirm: Callable[[str], bool],
    on_start: Callable[[], None], cancel: Event | None = None, resolver_slots: Semaphore | None = None,
    capture_history: bool = False,
) -> AcquisitionResult:
    started_at = datetime.now(timezone.utc)
    start = monotonic()
    settings = request.settings
    decision_time = 0.0
    redirects: list[Redirect] = []
    response = None
    missing = {}
    history: list[ObservedExchange] = []
    selected = None
    producer = None

    def finish(error: AcquisitionError | None = None):
        return AcquisitionResult(
            request.original_url, started_at, (monotonic() - start - decision_time) * 1000,
            response, tuple(redirects), error, missing, tuple(history), selected, producer,
        )

    if any(name.lower() in RESERVED_HEADERS or name.lower().startswith("proxy-")
           for name, _ in request.headers):
        return finish(AcquisitionError("unsafe_request_header", "setup"))
    try:
        c = load_transport()
    except TransportUnavailable:
        return finish(AcquisitionError("transport_unavailable", "setup"))

    if capture_history:
        producer = transport_provenance(c)

    deadline = start + settings.timeout
    body_left = settings.max_body_size
    headers_left = settings.max_header_size
    url = request.original_url
    proposed = None
    previous = None
    while True:
        hop = len(redirects)
        connect_deadline = min(monotonic() + settings.connect_timeout, deadline)
        try:
            destination = parse_destination(url)
            address = authorize(
                destination, allow_private=settings.allow_private, deadline=connect_deadline,
                cancel=cancel, slots=resolver_slots,
            )
        except DestinationError as exc:
            if proposed is not None and exc.code in {"blocked_by_policy", "private_destination"}:
                redirects[-1] = replace(proposed, decision="blocked", reason="blocked_by_policy")
            return finish(AcquisitionError(exc.code, "destination", hop))

        if cancel is not None and cancel.is_set():
            return finish(AcquisitionError("cancelled", "destination", hop))
        if hop == 0:
            on_start()
        if previous is not None and destination.origin != previous.origin:
            # Strip all caller-controlled header values on an origin transition.
            request = replace(request, headers=(), user_agent=f"soral/{__version__}")
        try:
            current, error = exchange(
                c, request, destination, address, deadline=deadline, connect_deadline=connect_deadline,
                body_budget=body_left, header_budget=headers_left, hop=hop, cancel=cancel,
            )
        except TransportUnavailable:
            return finish(AcquisitionError("transport_unavailable", "setup", hop))
        if current is not None:
            select = response is None or current.complete or current.has_partial_data
            if capture_history or select:
                unavailable = (
                    {"/response/tls": "not_applicable", "/response/timings/tls_ms": "not_applicable"}
                    if destination.scheme == "http" else
                    {"/response/tls/protocol": "unsupported", "/response/tls/cipher": "unsupported"}
                )
                if select:
                    response, missing = current, unavailable
                    if capture_history:
                        selected = len(history)
                if capture_history:
                    history.append(ObservedExchange(hop, current, unavailable))
        if error is not None:
            if proposed is not None and error.code == "blocked_by_policy":
                redirects[-1] = replace(proposed, decision="blocked", reason="blocked_by_policy")
            return finish(error)
        body_left -= current.decoded_bytes or 0
        headers_left -= current.header_bytes_encountered or 0
        if current.status not in REDIRECT_STATUSES or not (locations := _locations(current)):
            return finish()

        location = locations[0]
        try:
            if len(locations) != 1 or not location or "\\" in location or any(
                c.isspace() or ord(c) < 32 or ord(c) == 127 for c in location
            ):
                raise ValueError
            target = urljoin(destination.url, location)
        except ValueError:
            target = None

        if settings.redirect_mode == "never":
            redirects.append(Redirect(destination.url, current.status, target, "not_followed", "non_interactive"))
            return finish()
        if target is None:
            redirects.append(Redirect(destination.url, current.status, None, "invalid", "invalid_destination"))
            return finish(AcquisitionError("blocked_by_policy", "redirect", hop))
        if settings.redirect_mode == "prompt":
            prompt_start = monotonic()
            follow = confirm(target)
            waited = monotonic() - prompt_start
            deadline += waited
            decision_time += waited
            if not follow:
                redirects.append(Redirect(destination.url, current.status, target, "declined", "user_declined"))
                return finish()
        if hop >= settings.max_redirects:
            redirects.append(Redirect(destination.url, current.status, target, "limit", "redirect_limit"))
            return finish(AcquisitionError("redirect_limit", "redirect", hop))
        reason = "automatic" if settings.redirect_mode == "follow" else "confirmed"
        proposed = Redirect(destination.url, current.status, target, "followed", reason)
        redirects.append(proposed)
        previous = destination
        url = target
