"""Version 1 evidence codec. Storage and presentation consume this contract."""
from collections.abc import Iterator
from dataclasses import asdict, fields
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
import platform
import re
from typing import get_args

from . import __version__
from .acquisition import (
    ERROR_MESSAGES, REDIRECT_STATUSES, AcquisitionRequest, AcquisitionResult, AcquisitionSettings,
    Exchange, MissingReason, ObservedExchange, Timings, classify_outcome, redirect_destination,
)
from .destination import DestinationError, parse_destination

VERSION = "1"
MAX_MANIFEST = 4 * 1024 * 1024
DEFAULT_BUDGET = 1024 ** 3
DEFAULT_READ_BUDGET = 1024 ** 3
CHUNK = 64 * 1024
ID = re.compile(r"[0-9a-f]{32}")
DIGEST = re.compile(r"[0-9a-f]{64}")
ERRORS = {
    "storage_unavailable": "Evidence storage is unavailable.",
    "storage_permission": "Permission to access evidence was denied.",
    "unsafe_storage": "Evidence path, ownership, permissions or file type is unsafe.",
    "storage_full": "Evidence storage or temporary space is full.",
    "snapshot_limit": "The artifact exceeds the temporary snapshot limit.",
    "storage_limit": "The record exceeds the remaining invocation budget.",
    "manifest_limit": "The manifest exceeds the permitted size or structure.",
    "storage_collision": "The evidence ID already exists.",
    "storage_write": "Evidence could not be written.",
    "publication_uncertain": "Evidence publication or durability could not be confirmed.",
    "evidence_missing": "An evidence record or required file was not found.",
    "evidence_changed": "An evidence size or digest does not match.",
    "evidence_unreadable": "Evidence could not be read.",
    "unsupported_schema": "This evidence schema is unsupported.",
    "invalid_manifest": "Evidence metadata or file membership is invalid.",
    "evidence_unfinished": "Evidence publication is unfinished.",
    "hop_missing": "The requested hop has no recorded exchange.",
}


class EvidenceError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(ERRORS[code])

    def view(self) -> dict:
        return {"code": self.code, "message": str(self)}


def artifact_name(hop: int) -> str:
    return f"{hop:06d}.bin"


def null_paths(value, path="") -> Iterator[str]:
    if value is None:
        yield path
    elif isinstance(value, dict):
        for key, item in value.items():
            escaped = key.replace("~", "~0").replace("/", "~1")
            yield from null_paths(item, f"{path}/{escaped}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from null_paths(item, f"{path}/{index}")


def build_manifest(
    request: AcquisitionRequest, result: AcquisitionResult, evidence_id: str, run_id: str,
    input_index: int, completion_index: int,
) -> tuple[dict, dict[str, bytes]]:
    history = result.history
    selected = result.selected_exchange_index
    # Injected acquisition providers can return a conventional selected response.
    if not history and result.response is not None:
        history = (ObservedExchange(0, result.response, result.missing),)
        selected = 0
    bodies = {}
    overrides = {}
    exchanges = []
    for index, observation in enumerate(history):
        hop, exchange = observation.hop_index, observation.exchange
        entry = {field.name: getattr(exchange, field.name) for field in fields(Exchange)
                 if field.name not in {"body", "header_blocks", "tls", "timings"}}
        entry.update(
            hop_index=hop, retained_bytes=exchange.retained_bytes, body=None,
            header_blocks=None if exchange.header_blocks is None else
            [asdict(block) for block in exchange.header_blocks],
            tls=None if exchange.tls is None else asdict(exchange.tls),
            timings=None if exchange.timings is None else asdict(exchange.timings),
        )
        if exchange.body is not None:
            name = artifact_name(hop)
            bodies[name] = exchange.body
            digest = sha256()
            view = memoryview(exchange.body)
            for offset in range(0, len(view), CHUNK):
                digest.update(view[offset:offset + CHUNK])
            entry["body"] = {
                "path": f"bodies/{name}", "representation": "decoded",
                "retained_bytes": len(exchange.body), "sha256": digest.hexdigest(),
                "complete": exchange.complete,
            }
        overrides.update({f"/exchanges/{index}" + key.removeprefix("/response"): reason
                          for key, reason in observation.missing.items()})
        exchanges.append(entry)
    by_hop = {entry["hop_index"]: index for index, entry in enumerate(exchanges)}
    producer = (asdict(result.producer) if result.producer else
                dict(pycurl=None, libcurl=None, tls_backend=None, http_versions=None))
    producer.update(soral=__version__, python=platform.python_version())
    acquisition = {
        "outcome": result.outcome, "started_at": result.started_at.astimezone(timezone.utc).isoformat(),
        "elapsed_ms": result.elapsed_ms, "selected_exchange_index": selected,
    }
    if result.error is not None:
        acquisition["error"] = asdict(result.error)
    manifest = {
        "kind": "http_evidence", "schema_version": VERSION, "evidence_id": evidence_id,
        "run_id": run_id, "input_index": input_index, "completion_index": completion_index,
        "saved_at": datetime.now(timezone.utc).isoformat(), "producer": producer,
        "metadata_policy": "full", "request": asdict(request), "acquisition": acquisition,
        "exchanges": exchanges, "redirects": [
            dict(asdict(redirect), source_exchange_index=by_hop.get(hop),
                 next_exchange_index=by_hop.get(hop + 1))
            for hop, redirect in enumerate(result.redirects)
        ],
    }
    manifest["missing"] = {path: overrides.get(path, "unavailable") for path in null_paths(manifest)}
    return manifest, bodies


def encode_manifest(manifest: dict) -> bytes:
    try:
        _structure(manifest, writing=True)
        result = bytearray()
        for piece in json.JSONEncoder(ensure_ascii=True, allow_nan=False, separators=(",", ":")).iterencode(manifest):
            if len(piece) > MAX_MANIFEST - len(result):
                raise EvidenceError("manifest_limit")
            result.extend(piece.encode("ascii"))
    except (ValueError, RecursionError):
        raise EvidenceError("invalid_manifest") from None
    return bytes(result)


def require(condition) -> None:
    if not condition:
        raise EvidenceError("invalid_manifest")


def _object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result)
        result[key] = value
    return result


def _structure(value, depth=0, *, writing=False):
    if depth > 24:
        raise EvidenceError("manifest_limit")
    if isinstance(value, (dict, list, tuple)):
        for item in value.values() if isinstance(value, dict) else value:
            _structure(item, depth + 1, writing=writing)
    elif writing and isinstance(value, str) and len(value) > MAX_MANIFEST:
        raise EvidenceError("manifest_limit")
    elif isinstance(value, float):
        require(math.isfinite(value))


def _string(value):
    require(isinstance(value, str))
    return value


def _matches(pattern, value):
    require(pattern.fullmatch(_string(value)) is not None)


def _count(value):
    require(type(value) is int and value >= 0)
    return value


def _number(value):
    require(type(value) in (int, float) and value >= 0)
    return value


def _bool(value):
    require(type(value) is bool)
    return value


def _list(value):
    require(type(value) is list)
    return value


def _dict(value):
    require(type(value) is dict)
    return value


def _optional(value, check):
    return None if value is None else check(value)


def _headers(value):
    for header in _list(value):
        require(len(_list(header)) == 2)
        for part in header:
            _string(part)


def _timestamp(value):
    require(datetime.fromisoformat(_string(value)).utcoffset() == timedelta(0))


def _status(value):
    require(100 <= _count(value) <= 999)


def _header_history(blocks, status, error):
    final_status = None
    rejected_status = False
    encodings = []
    minimum_bytes = 0
    for block in blocks:
        require(not rejected_status)
        kind, block_status = block["kind"], block["status"]
        headers = block["headers"]
        _headers(headers)
        # Parsed fields omit whitespace and delimiters. They give only a lower bound.
        minimum_bytes += sum(len(name) + 1 + len(value) for name, value in headers)
        if block_status is None:
            require(kind == "trailer" and final_status is not None and headers)
            continue
        require(final_status is None and _count(block_status) <= 999)
        minimum_bytes += len("HTTP/1.1 000")
        if block_status == 101 or block_status >= 200:
            require(kind == "final")
            final_status = block_status
            encodings = [value.lower() for name, value in headers if name.lower() == "content-encoding"]
        else:
            require(kind == "interim")
        # Capture retains these status lines before the transfer is rejected.
        rejected_status = block_status < 100 or block_status == 101

    require(status == final_status)
    if rejected_status:
        require(error == "invalid_response" or (status is None and error == "cancelled"))
    return encodings, minimum_bytes


def _check_tls(entry, verify_tls, code, phase):
    secure = entry["requested_url"].startswith("https://")
    tls = _optional(entry["tls"], _dict)
    timings = _optional(entry["timings"], _dict)
    if timings is not None:
        for field in fields(Timings):
            _optional(timings[field.name], _number)
    tls_ms = timings["tls_ms"] if timings is not None else None

    require(secure or (tls is None and tls_ms is None and phase != "tls"))
    if phase == "destination" and timings is not None:
        require(timings["connect_ms"] is None)
    failed_verification = code == "tls_verification"
    if failed_verification:
        require(tls is not None and tls["verification"] == "failed")

    # Connect and TLS timeouts can occur after negotiation, before libcurl
    # reports outgoing headers. Explicit negotiation errors rule that out.
    cannot_complete_tls = phase == "destination" or code in ("tls_error", "tls_verification")
    if cannot_complete_tls:
        require(tls_ms is None)
    if tls is None:
        return

    verification = tls["verification"]
    require(verification in (None, "verified", "failed", "disabled"))
    if verification is not None:
        require(verify_tls == (verification != "disabled"))
        require((verification == "failed") == failed_verification)
    for field in ("protocol", "cipher"):
        _optional(tls[field], _string)
    fingerprints = _optional(tls["certificate_sha256"], _list)
    for digest in fingerprints or ():
        _matches(DIGEST, digest)
    if phase == "destination":
        require(not fingerprints)

    handshake_reported = (verification in ("verified", "disabled")
                          or tls["protocol"] is not None or tls["cipher"] is not None)
    if handshake_reported:
        require(not cannot_complete_tls)
        if phase in ("connect", "tls"):
            require(tls_ms is not None and tls_ms > 0)


def _exchange(entry, request, error, body_left, headers_left):
    for field in ("effective_url", "method", "remote_ip", "http_version"):
        _optional(entry[field], _string)
    _string(entry["requested_url"])
    _optional(entry["sent_headers"], _headers)
    method = entry["method"]
    require(method in (None, request["method"]))
    require((method is None) == (entry["sent_headers"] is None))

    status = entry["status"]
    _optional(status, _status)
    code = error["code"] if error is not None else None
    blocks = _optional(entry["header_blocks"], _list) or ()
    encodings, minimum_headers = _header_history(blocks, status, code)

    for field in ("transferred_bytes", "decoded_bytes", "retained_bytes",
                  "header_bytes_encountered", "header_bytes_retained"):
        _optional(entry[field], _count)
    complete = _bool(entry["complete"])
    kept_headers, seen_headers = entry["header_bytes_retained"], entry["header_bytes_encountered"]
    require(minimum_headers <= headers_left)
    if kept_headers is not None:
        require(minimum_headers <= kept_headers <= headers_left)
    if seen_headers is not None:
        require(max(minimum_headers, kept_headers or 0) <= seen_headers)
    if code == "header_limit":
        require(seen_headers is not None and seen_headers > headers_left)
    else:
        require(seen_headers is None or seen_headers <= headers_left)
    phase = error["phase"] if error is not None else None
    if phase in ("destination", "connect", "tls"):
        require(method is None and not blocks and seen_headers in (None, 0) and kept_headers in (None, 0))
    if complete:
        require(method is not None and status is not None)
    if complete or code not in ("header_limit", "invalid_response"):
        if kept_headers is not None and seen_headers is not None:
            require(kept_headers == seen_headers)

    _check_tls(entry, request["settings"]["verify_tls"], code, phase)

    body = _optional(entry["body"], _dict)
    retained, decoded, transferred = (entry[key] for key in
                                      ("retained_bytes", "decoded_bytes", "transferred_bytes"))
    require((retained is None) == (body is None) == (decoded is None))
    require(not complete or body is not None)
    require(complete or transferred is None)
    if method == "HEAD":
        require(decoded in (None, 0) and transferred in (None, 0))
    if code == "body_limit":
        require(body is not None and retained == body_left and decoded > retained)
    if body is not None:
        require(body["path"] == "bodies/" + artifact_name(entry["hop_index"]))
        require(body["representation"] == "decoded" and _bool(body["complete"]) == complete)
        require(_count(body["retained_bytes"]) == retained)
        _matches(DIGEST, body["sha256"])
        require(status is not None and status != 101)
        require(retained <= body_left)
        if code != "body_limit":
            require(retained == decoded)
        if not complete:
            require(decoded > 0)
        if complete:
            if not encodings or encodings == ["identity"]:
                require(transferred == decoded)
            else:
                require(not decoded or transferred != 0)
    return max(seen_headers or 0, kept_headers or 0, minimum_headers)


_REDIRECT_REASONS = {
    "followed": ("automatic", "confirmed"), "blocked": ("blocked_by_policy",),
    "declined": ("user_declined",), "not_followed": ("non_interactive",),
    "limit": ("redirect_limit",), "invalid": ("invalid_destination",),
}


def _location_headers(exchange):
    return [value for block in exchange["header_blocks"] or () if block["kind"] == "final"
            for name, value in block["headers"] if name.lower() == "location"]


def _check_redirects(exchanges, redirects, request, error):
    settings = request["settings"]
    mode, limit = settings["redirect_mode"], settings["max_redirects"]
    for hop, redirect in enumerate(redirects):
        require(_count(redirect["source_exchange_index"]) == hop and hop < len(exchanges))
        source = exchanges[hop]
        require(source["complete"] and _count(redirect["status"]) in REDIRECT_STATUSES)
        require(redirect["status"] == source["status"] and redirect["source_url"] == source["requested_url"])
        decision, reason = redirect["decision"], redirect["reason"]
        require(reason in _REDIRECT_REASONS.get(decision, ()))
        proposed = _optional(redirect["proposed_url"], _string)
        locations = _location_headers(source)
        require(locations and proposed == redirect_destination(source["requested_url"], locations))
        require(proposed is not None or decision in ("invalid", "not_followed"))
        link = _optional(redirect["next_exchange_index"], _count)
        require(link == (hop + 1 if hop + 1 < len(exchanges) else None))
        require(link is None or decision == "followed")
        require(hop + 1 == len(redirects) or decision == "followed")

        if decision in ("followed", "blocked"):
            require(mode != "never" and hop < limit)
            if decision == "followed":
                require(reason == ("automatic" if mode == "follow" else "confirmed"))
                if link is None:
                    require(error is not None and error["hop_index"] == hop + 1)
                    require(error["code"] not in ("blocked_by_policy", "private_destination"))
                continue
            require(error is not None and error["hop_index"] == hop + 1)
            require(error["phase"] == "destination" and error["code"] in ("blocked_by_policy", "private_destination"))
        elif decision == "limit":
            require(mode != "never" and hop == limit and proposed is not None)
            require(error is not None and error["hop_index"] == hop)
            require(error["phase"] == "redirect" and error["code"] == "redirect_limit")
        elif decision == "invalid":
            require(mode != "never" and proposed is None)
            require(error is not None and error["hop_index"] == hop)
            require(error["phase"] == "redirect" and error["code"] == "blocked_by_policy")
        else:
            require(error is None)
            require(mode == ("prompt" if decision == "declined" else "never"))
            require(decision != "declined" or proposed is not None)


def _normalized_url(url):
    # Only the deterministic parser is used here. Authorization and DNS belong to acquisition.
    try:
        return parse_destination(url).url
    except DestinationError:
        raise EvidenceError("invalid_manifest") from None


_ERROR_PHASES = {
    "unsafe_request_header": {"setup"},
    "transport_unavailable": {"setup"},
    "blocked_by_policy": {"destination", "redirect"},
    "private_destination": {"destination"},
    "redirect_limit": {"redirect"},
    "dns_error": {"destination"},
    "tls_error": {"tls"},
    "tls_verification": {"tls"},
    "connection_error": {"connect", "transfer"},
    "timeout": {"destination", "connect", "tls", "transfer"},
    "premature_close": {"body"},
    "body_limit": {"body"},
    "header_limit": {"headers"},
    "invalid_response": {"headers", "transfer"},
    "cancelled": {"destination", "connect", "transfer"},
}


def _check_terminal(exchanges, redirects, error, settings):
    if error is None:
        require(exchanges and all(entry["complete"] for entry in exchanges))
        return

    code, phase = error["code"], error["phase"]
    require(code in _ERROR_PHASES and phase in _ERROR_PHASES[code])
    require(error["message"] == ERROR_MESSAGES[code])
    hop = _optional(error["hop_index"], _count)
    decision = redirects[-1]["decision"] if redirects else None
    require(code != "private_destination" or not settings["allow_private"])
    require(code != "unsafe_request_header" or not redirects)
    if phase == "redirect":
        expected = "limit" if code == "redirect_limit" else "invalid"
        require(decision == expected and len(exchanges) == len(redirects))
        require(hop == len(exchanges) - 1)
    elif exchanges and not exchanges[-1]["complete"]:
        # The failure belongs to the last observed exchange. Policy rejection
        # discards the exchange, while a native DNS error can return one.
        require(hop == len(exchanges) - 1)
        require(phase != "setup" and (phase != "destination" or code == "dns_error"))
    else:
        # A completed source may be followed by a failed attempt with no exchange.
        require(not exchanges or (
            decision in ("followed", "blocked") and len(exchanges) == len(redirects)
        ))
        require(hop == len(exchanges) or (hop is None and not exchanges))
        require(phase in ("setup", "destination") or (phase == "connect" and code in ("timeout", "cancelled")))


def _validate(manifest, evidence_id):
    require(manifest["kind"] == "http_evidence")
    if manifest["schema_version"] != VERSION:
        raise EvidenceError("unsupported_schema")
    _matches(ID, manifest["evidence_id"])
    _matches(ID, manifest["run_id"])
    require(manifest["evidence_id"] == evidence_id and manifest["metadata_policy"] == "full")
    _count(manifest["input_index"])
    _count(manifest["completion_index"])
    _timestamp(manifest["saved_at"])
    producer = manifest["producer"]
    for field in ("soral", "python"):
        _string(producer[field])
    for field in ("pycurl", "libcurl", "tls_backend"):
        _optional(producer[field], _string)
    for version in _optional(producer["http_versions"], _list) or ():
        _string(version)
    request = manifest["request"]
    _string(request["original_url"])
    require(request["method"] in ("GET", "HEAD", "OPTIONS"))
    _string(request["user_agent"])
    _headers(request["headers"])
    settings = request["settings"]
    for field in fields(AcquisitionSettings):
        value = settings[field.name]
        if field.name in ("connect_timeout", "timeout"):
            require(_number(value) > 0)
        elif field.name in ("allow_private", "verify_tls"):
            _bool(value)
        elif field.name == "redirect_mode":
            require(value in ("never", "prompt", "follow"))
        else:
            _count(value)

    exchanges = _list(manifest["exchanges"])
    redirects = _list(manifest["redirects"])
    require(len(exchanges) <= len(redirects) + 1)
    acquisition = manifest["acquisition"]
    _timestamp(acquisition["started_at"])
    _optional(acquisition["elapsed_ms"], _number)
    error = acquisition.get("error")
    _check_terminal(exchanges, redirects, error, settings)

    body_left, headers_left = settings["max_body_size"], settings["max_header_size"]
    for hop, entry in enumerate(exchanges):
        require(_count(entry["hop_index"]) == hop)
        headers_left -= _exchange(entry, request, None if entry["complete"] else error, body_left, headers_left)
        body_left -= entry["retained_bytes"] or 0
        target = request["original_url"] if hop == 0 else redirects[hop - 1]["proposed_url"]
        require(entry["requested_url"] == _normalized_url(_string(target)))
        if entry["complete"] and entry["status"] in REDIRECT_STATUSES and _location_headers(entry):
            require(hop < len(redirects))
    _check_redirects(exchanges, redirects, request, error)

    def has_data(entry):
        return bool(entry["retained_bytes"] or any(
            block["status"] is not None or block["headers"] for block in entry["header_blocks"] or ()
        ))
    selected = _optional(acquisition["selected_exchange_index"], _count)
    expected = None
    for index, entry in enumerate(exchanges):
        if expected is None or entry["complete"] or has_data(entry):
            expected = index
    require(selected == expected)
    selected_entry = exchanges[selected] if selected is not None else None
    outcome = classify_outcome(error["code"] if error is not None else None,
                               complete=bool(selected_entry and selected_entry["complete"]),
                               has_data=bool(selected_entry and has_data(selected_entry)))
    require(acquisition["outcome"] == outcome)
    _check_missing(manifest, _dict(manifest["missing"]))


def _missing_paths(manifest):
    def paths(record, prefix, keys):
        for key in keys:
            if record[key] is None:
                yield f"{prefix}/{key}"

    yield from paths(manifest["producer"], "/producer", ("pycurl", "libcurl", "tls_backend", "http_versions"))
    acquisition = manifest["acquisition"]
    yield from paths(acquisition, "/acquisition", ("elapsed_ms", "selected_exchange_index"))
    if acquisition.get("error") is not None:
        yield from paths(acquisition["error"], "/acquisition/error", ("hop_index",))
    exchange_fields = (
        "effective_url", "method", "sent_headers", "remote_ip", "http_version", "status",
        "header_blocks", "body", "transferred_bytes", "decoded_bytes", "retained_bytes",
        "header_bytes_encountered", "header_bytes_retained", "tls", "timings",
    )
    for index, exchange in enumerate(manifest["exchanges"]):
        prefix = f"/exchanges/{index}"
        yield from paths(exchange, prefix, exchange_fields)
        for block_index, block in enumerate(exchange["header_blocks"] or ()):
            yield from paths(block, f"{prefix}/header_blocks/{block_index}", ("status",))
        if exchange["tls"] is not None:
            yield from paths(exchange["tls"], f"{prefix}/tls",
                             ("verification", "protocol", "cipher", "certificate_sha256"))
        if exchange["timings"] is not None:
            yield from paths(exchange["timings"], f"{prefix}/timings", (field.name for field in fields(Timings)))
    for index, redirect in enumerate(manifest["redirects"]):
        yield from paths(redirect, f"/redirects/{index}", ("proposed_url", "next_exchange_index"))


def _check_missing(manifest, missing):
    require(all(path in missing for path in _missing_paths(manifest)))
    for path, reason in missing.items():
        require(path.startswith("/") and reason in get_args(MissingReason))
        value = manifest
        for segment in path[1:].split("/"):
            require(re.search(r"~(?![01])", segment) is None)
            key = segment.replace("~1", "/").replace("~0", "~")
            if isinstance(value, dict):
                require(key in value)
                value = value[key]
            elif isinstance(value, list):
                require(len(key) <= len(str(len(value))) and re.fullmatch(r"0|[1-9][0-9]*", key))
                require(int(key) < len(value))
                value = value[int(key)]
            else:
                raise EvidenceError("invalid_manifest")
        require(value is None)


def decode_manifest(data: bytes, evidence_id: str) -> dict:
    if len(data) > MAX_MANIFEST:
        raise EvidenceError("manifest_limit")
    try:
        manifest = _dict(json.loads(data.decode("utf-8"), object_pairs_hook=_object))
        _structure(manifest)
        _validate(manifest, evidence_id)
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        raise EvidenceError("invalid_manifest") from None
    return manifest
