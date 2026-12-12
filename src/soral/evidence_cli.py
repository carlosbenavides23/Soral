"""Offline evidence commands and safe projection of verified metadata."""
from base64 import b64encode
import codecs
from contextlib import nullcontext
from datetime import datetime
import json
import sys

from .acquisition_output import _safe_headers, _safe_token, safe_url
from .contracts import render, sanitize
from .evidence import CHUNK, DEFAULT_READ_BUDGET, ID, VERSION, EvidenceError, null_paths
from .evidence_reader import EvidenceReader


def add_evidence_arguments(parser):
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "show", "verify"):
        command = actions.add_parser(action, allow_abbrev=False)
        if hasattr(command, "color"):
            command.color = False
        command.hide_argument_values = True
        command.safe_argument_error = f"invalid evidence {action} arguments (see soral evidence {action} --help)"
        command.add_argument("directory", metavar="DIRECTORY")
        command.add_argument("--format", choices=("text", "json", "jsonl"), default="text")
        if action == "list":
            command.add_argument("--run", metavar="RUN_ID")
        elif action == "show":
            command.add_argument("id", metavar="EVIDENCE_ID")
            command.add_argument("--hop", type=int, metavar="INDEX")
            command.add_argument("--verbose", action="store_true")
            command.add_argument("--body", action="store_true")
            command.add_argument("--max-read-bytes", type=int, default=DEFAULT_READ_BUDGET, metavar="BYTES",
                                 help="maximum temporary snapshot size for --body (default: 1 GiB)")
        else:
            command.add_argument("id", nargs="?", metavar="EVIDENCE_ID")


def _record(kind, **data):
    return {"kind": kind, "schema_version": VERSION, **data}


def _timestamp(value):
    # fromisoformat accepts arbitrary date/time separators. Always render a canonical one.
    return datetime.fromisoformat(value).isoformat()


def _summary(record, selected):
    manifest = record.manifest
    acquisition = manifest["acquisition"]
    return _record(
        "evidence_summary", evidence_id=manifest["evidence_id"], run_id=manifest["run_id"],
        original_url=safe_url(manifest["request"]["original_url"]), outcome=acquisition["outcome"],
        http_status=None if selected is None else selected["status"],
        retained_bytes=None if selected is None else selected["retained_bytes"],
        started_at=_timestamp(acquisition["started_at"]), integrity="manifest_valid",
    )


def _fields(source, keys):
    return {key: source[key] for key in keys.split()}


def _exchange_view(entry):
    if entry is None:
        return None
    data = _fields(entry, "hop_index status complete transferred_bytes decoded_bytes retained_bytes "
                          "header_bytes_encountered header_bytes_retained")
    for key in ("requested_url", "effective_url"):
        data[key] = safe_url(entry[key])
    for key in ("method", "remote_ip", "http_version"):
        data[key] = _safe_token(entry[key])
    data["sent_headers"] = _safe_headers(entry["sent_headers"])
    blocks = entry["header_blocks"]
    data["header_blocks"] = None if blocks is None else [
        dict(_fields(block, "kind status"), headers=_safe_headers(block["headers"])) for block in blocks
    ]
    timings = entry["timings"]
    data["timings"] = None if timings is None else _fields(timings, "connect_ms tls_ms first_byte_ms total_ms")
    tls = entry["tls"]
    data["tls"] = None if tls is None else dict(
        _fields(tls, "verification certificate_sha256"),
        protocol=_safe_token(tls["protocol"]), cipher=_safe_token(tls["cipher"]),
    )
    body = entry["body"]
    data["body"] = None if body is None else _fields(body, "representation retained_bytes sha256 complete")
    return data


def _show_view(record, selected, body_verified):
    manifest = record.manifest
    view = _summary(record, selected)
    view.update(kind="evidence_detail", saved_at=_timestamp(manifest["saved_at"]),
                integrity="manifest_and_body_valid" if body_verified else "manifest_valid")
    producer = manifest["producer"]
    view["producer"] = {key: _safe_token(producer[key])
                        for key in ("soral", "python", "pycurl", "libcurl", "tls_backend")}
    versions = producer["http_versions"]
    view["producer"]["http_versions"] = None if versions is None else [_safe_token(v) for v in versions]
    request = manifest["request"]
    view["request"] = {
        "original_url": safe_url(request["original_url"]), "method": request["method"],
        "user_agent": sanitize(request["user_agent"]),
        "headers": _safe_headers(request["headers"]),
        "settings": _fields(request["settings"], "connect_timeout timeout max_body_size max_header_size "
                                                 "max_redirects redirect_mode allow_private verify_tls"),
    }
    acquisition = manifest["acquisition"]
    view["acquisition"] = dict(
        _fields(acquisition, "outcome elapsed_ms selected_exchange_index"),
        started_at=_timestamp(acquisition["started_at"]),
    )
    if acquisition.get("error") is not None:
        view["acquisition"]["error"] = _fields(acquisition["error"], "code message phase hop_index")
    view["response"] = _exchange_view(selected)
    view["exchanges"] = [_exchange_view(entry) for entry in manifest["exchanges"]]
    view["redirects"] = [
        dict(_fields(entry, "status decision reason source_exchange_index next_exchange_index"),
             source_url=safe_url(entry["source_url"]), proposed_url=safe_url(entry["proposed_url"]))
        for entry in manifest["redirects"]
    ]
    view["missing"] = {path: manifest["missing"][path] for path in null_paths(view)
                       if path in manifest["missing"]}
    return view


def _summary_text(data):
    def available(value):
        return "unavailable" if value is None else value

    return "\n".join([data["original_url"],
                      f"  Evidence ID      {data['evidence_id']}",
                      f"  Outcome          {data['outcome']}",
                      f"  HTTP status      {available(data['http_status'])}",
                      f"  Retained bytes   {available(data['retained_bytes'])}",
                      f"  Started (UTC)    {data['started_at']}"])


def _error(kind, evidence_id, exc):
    return _record(kind, evidence_id=evidence_id, status="invalid", error=exc.view())


def _verify(reader, evidence_id):
    data = _record("evidence_verification", evidence_id=evidence_id, status="invalid",
                   manifest="unchecked", artifacts_checked=0, errors=[])
    try:
        if evidence_id is None:
            raise EvidenceError("evidence_unfinished")
        with reader.record(evidence_id) as record:
            data["manifest"] = "valid"
            for _ in record.verify_artifacts():
                data["artifacts_checked"] += 1
        data["status"] = "valid"
    except EvidenceError as exc:
        if data["manifest"] == "unchecked" and exc.code != "evidence_unfinished":
            data["manifest"] = "invalid"
        data["errors"].append(exc.view())
    return data


def _verification_text(data):
    name = data["evidence_id"] or "Unfinished record"
    errors = " ".join(error["message"] for error in data["errors"])
    return f"{name}  {data['status']}  Artifacts checked {data['artifacts_checked']}" + (
        f"  {errors}" if errors else ""
    )


def _write_base64(stream):
    # Multiples of three avoid padding between blocks.
    size = CHUNK - CHUNK % 3
    while block := stream.read(size):
        sys.stdout.write(b64encode(block).decode("ascii"))


def _utf8_blocks(stream):
    decoder = codecs.getincrementaldecoder("utf-8")()
    while block := stream.read(CHUNK):
        text = decoder.decode(block)
        if "\x00" in text:
            raise ValueError
        yield text
    yield decoder.decode(b"", final=True)


def _write_text_body(stream):
    try:
        for _ in _utf8_blocks(stream):
            pass
    except ValueError:
        stream.seek(0)
        sys.stdout.write("Base64 ")
        _write_base64(stream)
        return
    stream.seek(0)
    carry = ""
    for text in _utf8_blocks(stream):
        text = carry + text
        carry = "\r" if text.endswith("\r") else ""
        if carry:
            text = text[:-1]
        text = text.replace("\r\n", "\n")
        sys.stdout.write("\n".join(sanitize(line) for line in text.split("\n")))
    if carry:
        sys.stdout.write(sanitize(carry))


def _show(reader, args):
    output_committed = False
    code = 0
    try:
        with reader.record(args.id) as record:
            if not args.body:
                record.check_membership()
            selected = record.exchange(args.hop)
            body_context = (
                record.verified_body(args.hop, max_read_bytes=args.max_read_bytes)
                if args.body else nullcontext()
            )
            with body_context as stream:
                data = _show_view(record, selected, stream is not None)
                if args.format == "text":
                    print(_summary_text(data))
                    print(f"  Integrity        {data['integrity']}")
                    if selected is not None:
                        print(f"  Exchange         {selected['hop_index']}")
                    if args.verbose:
                        print(json.dumps(data, indent=2, ensure_ascii=True))
                    if args.body:
                        print("\nBody")
                        if stream is None:
                            print("unavailable")
                        else:
                            _write_text_body(stream)
                            print()
                else:
                    if stream is None:
                        if args.body:
                            data["body"] = None
                        print(render(data, args.format))
                    else:
                        code = _show_structured_body(data, stream, selected, args.format)
                    output_committed = True
        return code
    except EvidenceError as exc:
        if output_committed:
            print(f"soral evidence: {exc}", file=sys.stderr)
        else:
            _single_error(args, exc)
        return 1


def _show_structured_body(data, stream, selected, fmt):
    size = selected["retained_bytes"]
    chunk_size = CHUNK - CHUNK % 3

    def read_chunk(remaining):
        expected = min(remaining, chunk_size)
        try:
            chunk = stream.read(expected)
        except OSError:
            raise EvidenceError("evidence_unreadable") from None
        if len(chunk) != expected:
            raise EvidenceError("evidence_unreadable")
        return chunk

    # A failure before output starts can still use the usual error object.
    chunk = read_chunk(size)
    formatted = render(data, fmt)
    sys.stdout.write(formatted[:-1] + ', "body": {"encoding": "base64", "data": "')
    delivered = 0
    while chunk:
        sys.stdout.write(b64encode(chunk).decode("ascii"))
        delivered += len(chunk)
        if delivered == size:
            break
        try:
            chunk = read_chunk(size - delivered)
        except EvidenceError as exc:
            # Stdout already contains verified bytes. Close this same result
            # with an explicit delivery failure rather than a second object.
            failure = render({"status": "invalid", "error": exc.view()}, fmt)
            print(f'", "delivered_bytes": {delivered}, "delivery_complete": false}}, ' + failure[1:])
            print(f"soral evidence: {exc}", file=sys.stderr)
            return 1

    complete = json.dumps(selected["complete"])
    print(f'", "retained_bytes": {size}, "complete": {complete}}}}}')
    return 0


def _single_error(args, exc):
    print(f"soral evidence: {exc}", file=sys.stderr)
    if args.format != "text":
        evidence_id = getattr(args, "id", None)
        print(render(_error("evidence_error", evidence_id, exc), args.format))


def _collection(reader, args):
    verify = args.action == "verify"
    selected = getattr(args, "id", None)
    ids = (selected,) if selected else reader.entries(unfinished=verify)
    success = failure = False
    first = True
    try:
        for evidence_id in ids:
            if verify:
                data = _verify(reader, evidence_id)
                valid = data["status"] == "valid"
                text = _verification_text(data) if args.format == "text" else ""
            else:
                try:
                    with reader.record(evidence_id) as record:
                        if args.run and record.manifest["run_id"] != args.run:
                            continue
                        data = _summary(record, record.exchange())
                    valid = True
                    text = _summary_text(data) if args.format == "text" else ""
                except EvidenceError as exc:
                    valid = False
                    data = _error("evidence_summary", evidence_id, exc)
                    text = f"{evidence_id}\n  Error            {exc}"
            success |= valid
            failure |= not valid
            if args.format == "text":
                print(("" if first or verify else "\n") + text)
            elif args.format == "json" and not selected:
                print(("[\n" if first else ",\n") + render(data, args.format), end="", flush=True)
            else:
                print(render(data, args.format), flush=True)
            first = False
    except EvidenceError as exc:
        failure = True
        print(f"soral evidence: {exc}", file=sys.stderr)
    finally:
        if args.format == "json" and not selected:
            print("[]" if first else "\n]")
    return 3 if success and failure else int(failure)


def run_evidence(args):
    for option in ("id", "run"):
        value = getattr(args, option, None)
        if value is not None and ID.fullmatch(value) is None:
            print("soral evidence: IDs require 32 lowercase hexadecimal characters.", file=sys.stderr)
            return 2
    hop = getattr(args, "hop", None)
    if hop is not None and hop < 0:
        print("soral evidence: --hop requires a nonnegative exchange index.", file=sys.stderr)
        return 2
    if getattr(args, "max_read_bytes", 0) < 0:
        print("soral evidence: --max-read-bytes requires a nonnegative byte limit.", file=sys.stderr)
        return 2
    try:
        with EvidenceReader.open(args.directory) as reader:
            return _show(reader, args) if args.action == "show" else _collection(reader, args)
    except EvidenceError as exc:
        _single_error(args, exc)
        return 1
    except KeyboardInterrupt:
        return 130
