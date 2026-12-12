"""Redacted views of acquisition results for stdout."""
from base64 import b64encode
from dataclasses import asdict
from datetime import timezone
import math
import re
from urllib.parse import unquote, urlsplit, urlunsplit

from .acquisition import HEADER_TOKEN, AcquisitionResult, Header
from .contracts import render, sanitize

REDACTED = "[redacted]"
VISIBLE_HEADERS = {
    "host", "user-agent", "accept", "accept-encoding", "accept-language", "accept-ranges",
    "content-type", "content-length", "content-encoding", "content-language",
    "server", "date", "allow", "age", "last-modified", "connection", "transfer-encoding",
    "cache-control", "expires", "pragma", "vary", "retry-after",
}
SENSITIVE_PATH_LABELS = {
    "access-token", "api-key", "apikey", "auth", "authorization", "credential", "credentials",
    "key", "password", "refresh-token", "reset", "reset-password", "secret", "session", "session-id", "signature",
    "token",
}


def _safe_path(path: str) -> str:
    safe = []
    mask_next = False
    for segment in path.split("/"):
        if not segment:
            safe.append(segment)
            continue
        component, *matrix = re.split(r";|%3b", segment, maxsplit=1, flags=re.IGNORECASE)
        decoded = unquote(component)
        label, equals, _ = decoded.partition("=")
        sensitive = label.lower().replace("_", "-") in SENSITIVE_PATH_LABELS
        safe.append(
            REDACTED if mask_next or (sensitive and equals)
            else component + (f";{REDACTED}" if matrix else "")
        )
        mask_next = sensitive and not equals
    return sanitize("/".join(safe))


def safe_url(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname
        if parts.scheme not in {"http", "https"} or not host:
            return REDACTED
        host = f"[{host}]" if ":" in host else host
        port = "" if parts.port is None else f":{parts.port}"
        if not re.fullmatch(r"[a-zA-Z0-9.\-:\[\]]+", host):
            return REDACTED
        return urlunsplit((parts.scheme, host + port, _safe_path(parts.path), "", ""))
    except ValueError:
        return REDACTED


def _safe_headers(headers: tuple[Header, ...] | None) -> list[list[str]] | None:
    if headers is None:
        return None
    safe = []
    for name, value in headers:
        if not HEADER_TOKEN.fullmatch(name):
            safe.append([REDACTED, REDACTED])
            continue
        safe.append([name, sanitize(value.strip(" \t")) if name.lower() in VISIBLE_HEADERS else REDACTED])
    return safe


def _safe_token(value: str | None) -> str | None:
    if value is None or re.fullmatch(r"[a-zA-Z0-9_.:+-]{1,128}", value):
        return value
    return REDACTED


def _safe_body(body: bytes) -> str:
    if b"\x00" not in body:
        try:
            text = body.decode("utf-8").replace("\r\n", "\n")
            return "\n".join(sanitize(line) for line in text.split("\n"))
        except UnicodeDecodeError:
            pass
    return f"Base64 {b64encode(body).decode('ascii')}"


def _milliseconds(value: float | None) -> float | None:
    return value if value is not None and math.isfinite(value) and value >= 0 else None


def _missing_values(value: object, path: str = ""):
    if value is None:
        yield path
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _missing_values(item, f"{path}/{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from _missing_values(item, f"{path}/{index}")


def _view(result: AcquisitionResult, include_body: bool, *, text: bool) -> dict:
    response = result.response
    exchange = None
    if response is not None:
        exchange = {
            "requested_url": safe_url(response.requested_url),
            "effective_url": safe_url(response.effective_url),
            "method": _safe_token(response.method),
            "sent_headers": _safe_headers(response.sent_headers),
            "remote_ip": _safe_token(response.remote_ip),
            "http_version": _safe_token(response.http_version),
            "status": response.status,
            "header_blocks": None if response.header_blocks is None else [
                {"status": block.status, "kind": block.kind, "headers": _safe_headers(block.headers)}
                for block in response.header_blocks
            ],
            "complete": response.complete,
            "transferred_bytes": response.transferred_bytes,
            "decoded_bytes": response.decoded_bytes,
            "retained_bytes": response.retained_bytes,
            "header_bytes_encountered": response.header_bytes_encountered,
            "header_bytes_retained": response.header_bytes_retained,
            "tls": None,
            "timings": None if response.timings is None else {
                key: _milliseconds(value) for key, value in asdict(response.timings).items()
            },
        }
        if response.tls:
            tls = response.tls
            exchange["tls"] = {
                "verification": tls.verification,
                "protocol": _safe_token(tls.protocol),
                "cipher": _safe_token(tls.cipher),
                "certificate_sha256": None if tls.certificate_sha256 is None else [
                    fingerprint if re.fullmatch(r"[a-fA-F0-9]{64}", fingerprint) else REDACTED
                    for fingerprint in tls.certificate_sha256
                ],
            }
        if include_body:
            exchange["body"] = None if response.body is None else (
                _safe_body(response.body) if text else {
                    "encoding": "base64",
                    "data": b64encode(response.body).decode("ascii"),
                    "retained_bytes": len(response.body),
                    "complete": response.complete,
                }
            )
    data = {
        "kind": "http_acquisition",
        "schema_version": "1",
        "original_url": safe_url(result.original_url),
        "outcome": result.outcome,
        "started_at": result.started_at.astimezone(timezone.utc).isoformat(),
        "elapsed_ms": _milliseconds(result.elapsed_ms),
        "response": exchange,
        "redirects": [
            {"source_url": safe_url(hop.source_url), "status": hop.status,
             "proposed_url": safe_url(hop.proposed_url), "decision": hop.decision, "reason": hop.reason}
            for hop in result.redirects
        ],
    }
    if result.error:
        data["error"] = asdict(result.error)
        if result.error.hop_index is None:
            del data["error"]["hop_index"]
    data["missing"] = {
        path: result.missing.get(path, "unavailable") for path in _missing_values(data)
    }
    return data


def format_acquisition(
    result: AcquisitionResult, fmt: str, *, verbose: bool, body: bool, color: bool,
    evidence: dict | None = None,
) -> str:
    data = _view(result, body, text=fmt == "text")
    if evidence is not None:
        data["evidence"] = evidence
    if fmt != "text":
        return render(data, fmt)

    def display(value):
        return "unavailable" if value is None else sanitize(str(value))

    def section(title):
        lines.extend(("", f"\x1b[1m{title}\x1b[0m" if color else title))

    def row(label, value):
        lines.append(f"  {label:<16} {display(value)}")

    def timing(value):
        return None if value is None else f"{value:.2f}"

    outcome = data["outcome"].capitalize()
    lines = [f"\x1b[1m{outcome}\x1b[0m" if color else outcome]
    response = data["response"] or {}
    blocks = response.get("header_blocks") or []
    content_type = next((
        value for block in reversed(blocks) if block["kind"] == "final"
        for name, value in block["headers"] if name.lower() == "content-type"
    ), None)

    section("Request")
    row("Original URL", data["original_url"])
    row("Effective URL", response.get("effective_url"))
    row("Method", response.get("method"))
    if verbose and response:
        section("Request headers")
        _format_headers(lines, response["sent_headers"])

    section("Response")
    row("HTTP status", response.get("status"))
    row("HTTP version", response.get("http_version"))
    row("Remote IP", response.get("remote_ip"))
    row("Content-Type", content_type)
    tls = response.get("tls")
    if tls is not None or (data["original_url"].startswith("https:") and not response):
        row("TLS verification", None if tls is None else tls["verification"])
    if verbose and response:
        row("Completion", "complete" if response["complete"] else "incomplete")
        section("Response headers")
        for block in blocks:
            lines.append(f"  {block['kind'].capitalize()} ({display(block['status'])})")
            _format_headers(lines, block["headers"])
        if not blocks:
            _format_headers(lines, response["header_blocks"])

    section("Transfer")
    row("Retained bytes", response.get("retained_bytes"))
    row("Redirects", len(data["redirects"]))
    row("Total (ms)", timing(data["elapsed_ms"]))
    if result.error:
        row("Reason", result.error.message)
    if verbose:
        row("Started (UTC)", data["started_at"])
        if result.error:
            row("Error code", result.error.code)
            row("Phase", result.error.phase)
        if response:
            for label, key in (
                ("Transferred", "transferred_bytes"), ("Decoded", "decoded_bytes"),
                ("Headers read", "header_bytes_encountered"), ("Headers kept", "header_bytes_retained"),
            ):
                row(label, response[key])
            if tls is not None:
                section("TLS")
                row("Protocol", tls["protocol"])
                row("Cipher", tls["cipher"])
                fingerprints = tls["certificate_sha256"]
                if fingerprints:
                    for fingerprint in fingerprints:
                        row("SHA-256", fingerprint)
                else:
                    row("SHA-256", "none" if fingerprints == [] else None)
            section("Timings (ms)")
            timings = response["timings"]
            if timings is None:
                lines.append("  unavailable")
            else:
                for name, value in timings.items():
                    row(name.removesuffix("_ms").replace("_", " ").capitalize(), timing(value))
        if data["redirects"]:
            section("Redirects")
            for hop in data["redirects"]:
                lines.append("  " + " | ".join(display(hop[key]) for key in (
                    "status", "source_url", "proposed_url", "decision", "reason",
                )))
        if data["missing"]:
            section("Unavailable observations")
            for path, reason in data["missing"].items():
                lines.append(f"  {display(path)} ({display(reason)})")
    if body:
        section("Body")
        lines.append(response["body"] if response.get("body") is not None else "unavailable")
    if evidence is not None:
        section("Evidence")
        row("Status", evidence["status"])
        if "id" in evidence:
            row("Evidence ID", evidence["id"])
        else:
            row("Reason", evidence["error"]["message"])
    return "\n".join(lines)


def _format_headers(lines: list[str], headers: list[list[str]] | None) -> None:
    if not headers:
        lines.append("  unavailable" if headers is None else "  none")
        return
    for name, value in headers:
        lines.append(f"  {sanitize(name)}: {sanitize(value)}")
