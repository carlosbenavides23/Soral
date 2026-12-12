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
    ERROR_MESSAGES, AcquisitionRequest, AcquisitionResult, AcquisitionSettings, Exchange,
    MissingReason, ObservedExchange, Phase, Timings,
)

VERSION = "1"
MAX_MANIFEST = 4 * 1024 * 1024
DEFAULT_BUDGET = 1024 ** 3
CHUNK = 64 * 1024
ID = re.compile(r"[0-9a-f]{32}")
DIGEST = re.compile(r"[0-9a-f]{64}")
ERRORS = {
    "storage_unavailable": "Evidence storage is unavailable.",
    "storage_permission": "Permission to access evidence was denied.",
    "unsafe_storage": "Evidence path, ownership, permissions or file type is unsafe.",
    "storage_full": "Evidence storage or temporary space is full.",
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


def _exchange(entry, settings):
    for field in ("effective_url", "method", "remote_ip", "http_version"):
        _optional(entry[field], _string)
    _string(entry["requested_url"])
    _optional(entry["sent_headers"], _headers)
    _optional(entry["status"], _status)
    for block in _optional(entry["header_blocks"], _list) or ():
        require(block["kind"] in ("interim", "final", "trailer"))
        _optional(block["status"], _status)
        require((block["status"] is None) == (block["kind"] == "trailer"))
        _headers(block["headers"])
    for field in ("transferred_bytes", "decoded_bytes", "retained_bytes",
                  "header_bytes_encountered", "header_bytes_retained"):
        _optional(entry[field], _count)
    complete = _bool(entry["complete"])
    kept_headers, seen_headers = entry["header_bytes_retained"], entry["header_bytes_encountered"]
    if kept_headers is not None:
        require(kept_headers <= settings["max_header_size"])
        require(seen_headers is None or kept_headers <= seen_headers)
    tls = _optional(entry["tls"], _dict)
    if tls is not None:
        require(tls["verification"] in (None, "verified", "failed", "disabled"))
        for field in ("protocol", "cipher"):
            _optional(tls[field], _string)
        for digest in _optional(tls["certificate_sha256"], _list) or ():
            _matches(DIGEST, digest)
    timings = _optional(entry["timings"], _dict)
    if timings is not None:
        for field in fields(Timings):
            _optional(timings[field.name], _number)
    body = _optional(entry["body"], _dict)
    retained = entry["retained_bytes"]
    require((retained is None) == (body is None))
    require(not complete or body is not None)
    if body is not None:
        require(body["path"] == "bodies/" + artifact_name(entry["hop_index"]))
        require(body["representation"] == "decoded" and _bool(body["complete"]) == complete)
        require(_count(body["retained_bytes"]) == retained)
        _matches(DIGEST, body["sha256"])
        decoded = entry["decoded_bytes"]
        require(decoded is None or retained <= decoded)
        if complete and decoded is not None:
            require(retained == decoded)


_REDIRECT_REASONS = {
    "followed": ("automatic", "confirmed"), "blocked": ("blocked_by_policy",),
    "declined": ("user_declined",), "not_followed": ("non_interactive",),
    "limit": ("redirect_limit",), "invalid": ("invalid_destination",),
}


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
    for hop, entry in enumerate(exchanges):
        require(_count(entry["hop_index"]) == hop)
        _exchange(entry, settings)
    require(sum(entry["retained_bytes"] or 0 for entry in exchanges) <= settings["max_body_size"])
    require(sum(entry["header_bytes_retained"] or 0 for entry in exchanges) <= settings["max_header_size"])
    for hop, redirect in enumerate(redirects):
        require(_count(redirect["source_exchange_index"]) == hop and hop < len(exchanges))
        source = exchanges[hop]
        require(source["complete"] and redirect["status"] in (301, 302, 303, 307, 308))
        require(redirect["status"] == source["status"] and redirect["source_url"] == source["requested_url"])
        decision = redirect["decision"]
        require(redirect["reason"] in _REDIRECT_REASONS.get(decision, ()))
        proposed = _optional(redirect["proposed_url"], _string)
        require(proposed is not None or decision in ("invalid", "not_followed"))
        link = _optional(redirect["next_exchange_index"], _count)
        require(link == (hop + 1 if hop + 1 < len(exchanges) else None))
        require(link is None or decision == "followed")
        require(hop + 1 == len(redirects) or decision == "followed")

    acquisition = manifest["acquisition"]
    _timestamp(acquisition["started_at"])
    _optional(acquisition["elapsed_ms"], _number)
    error = acquisition.get("error")
    code = None
    if error is not None:
        code = error["code"]
        require(code in ERROR_MESSAGES and error["message"] == ERROR_MESSAGES[code])
        require(error["phase"] in get_args(Phase))
        hop = _optional(error["hop_index"], _count)
        require(hop is None or hop <= len(redirects))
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
    outcome = "failed"
    if code not in ("blocked_by_policy", "private_destination", "redirect_limit") and selected_entry:
        if selected_entry["complete"] and error is None:
            outcome = "complete"
        elif selected_entry["complete"] or has_data(selected_entry):
            outcome = "partial"
    require(acquisition["outcome"] == outcome)
    missing = _dict(manifest["missing"])
    for reason in missing.values():
        require(reason in get_args(MissingReason))
    # Unknown optional subtrees do not become observations of this version.
    _check_missing(manifest, missing)


_NULLABLE = {
    "producer": {"pycurl", "libcurl", "tls_backend", "http_versions"},
    "acquisition": {"elapsed_ms", "selected_exchange_index", "hop_index"},
    "exchanges": {
        "effective_url", "method", "sent_headers", "remote_ip", "http_version", "status",
        "header_blocks", "body", "transferred_bytes", "decoded_bytes", "retained_bytes",
        "header_bytes_encountered", "header_bytes_retained", "tls", "timings",
        "verification", "protocol", "cipher", "certificate_sha256",
        *(field.name for field in fields(Timings)),
    },
    "redirects": {"proposed_url", "next_exchange_index"},
}


def _check_missing(manifest, missing):
    for section, names in _NULLABLE.items():
        for path in null_paths(manifest[section], f"/{section}"):
            if path.rsplit("/", 1)[-1] in names:
                require(path in missing)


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
