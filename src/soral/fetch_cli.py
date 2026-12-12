"""Parse single-URL fetch settings and present acquisition results."""
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import replace
import math
import os
import sys
from threading import BoundedSemaphore, Event, Lock
from urllib.parse import urlsplit

from . import __version__
from .acquisition import (
    HEADER_TOKEN, AcquisitionRequest, AcquisitionResult, AcquisitionSettings,
)
from .acquisition_output import format_acquisition, safe_url
from .batch import run_batch
from .config import config_path, load
from .contracts import sanitize
from .evidence import DEFAULT_BUDGET, EvidenceError
from .evidence_store import EvidenceWriter

Acquire = Callable[[AcquisitionRequest], AcquisitionResult]
DEFAULT_SETTINGS = AcquisitionSettings()
DEFAULT_CONCURRENCY = 5


class FetchArgumentError(ValueError):
    """Invalid invocation with a diagnostic that omits argument values."""


def add_fetch_arguments(parser):
    parser.add_argument("urls", nargs="*", metavar="URL", help="absolute HTTP or HTTPS URLs")
    parser.add_argument("--input", action="append", default=[], metavar="FILE",
                        help="read one URL per line from FILE or stdin (-). Repeat for multiple files")
    parser.add_argument("--concurrency", default=str(DEFAULT_CONCURRENCY), metavar="N",
                        help="maximum simultaneous batch acquisitions (default: %(default)s)")
    parser.add_argument("--method", choices=("GET", "HEAD", "OPTIONS"), default="GET",
                        help="HTTP request method (default: %(default)s)")
    parser.add_argument("--header", action="append", default=[], metavar="NAME: VALUE",
                        help="add a request header (repeatable)")
    parser.add_argument("--user-agent", default=f"soral/{__version__}",
                        help="set the User-Agent header (default: %(default)s)")
    parser.add_argument("--connect-timeout", default=f"{DEFAULT_SETTINGS.connect_timeout:g}", metavar="SECONDS",
                        help="connection timeout per hop in seconds (default: %(default)s)")
    parser.add_argument("--timeout", default=f"{DEFAULT_SETTINGS.timeout:g}", metavar="SECONDS",
                        help="total transfer timeout in seconds, excluding prompts (default: %(default)s)")
    parser.add_argument("--max-body-size", default=str(DEFAULT_SETTINGS.max_body_size), metavar="BYTES",
                        help="decoded body limit across all hops in bytes (default: %(default)s)")
    parser.add_argument("--max-header-size", default=str(DEFAULT_SETTINGS.max_header_size), metavar="BYTES",
                        help="response header limit across all hops in bytes (default: %(default)s)")
    parser.add_argument("--max-redirects", default=str(DEFAULT_SETTINGS.max_redirects), metavar="COUNT",
                        help="maximum redirects to follow (default: %(default)s)")
    parser.add_argument("--follow", action="store_true", help="follow redirects automatically (batch and piped runs never prompt)")
    parser.add_argument("--allow-private", action="store_true", help="permit private and local destinations (blocked by default)")
    parser.add_argument("--insecure", action="store_true", help="disable TLS certificate verification (enabled by default)")
    parser.add_argument("--verbose", action="store_true", help="show headers, redirect details and timings in text output")
    parser.add_argument("--body", action="store_true", help="display retained body bytes (omitted by default)")
    parser.add_argument("--save", metavar="DIRECTORY",
                        help="save unredacted evidence to a private directory")
    parser.add_argument("--max-save-bytes", metavar="BYTES",
                        help=f"evidence budget per invocation (default: {DEFAULT_BUDGET} bytes)")
    parser.add_argument("--format", choices=("text", "json", "jsonl"), default="text",
                        help="result format (default: %(default)s)")


def _seconds(value: str, option: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        seconds = 0
    if not math.isfinite(seconds) or seconds <= 0:
        raise FetchArgumentError(f"{option} requires a finite positive number of seconds")
    return seconds


def _count(value: str, option: str) -> int:
    try:
        count = int(value) if value.isascii() and value.isdecimal() else -1
    except ValueError:
        count = -1
    if count < 0:
        raise FetchArgumentError(f"{option} requires a nonnegative integer")
    return count


def _valid_field_value(value: str) -> bool:
    content = value.replace("\t", "")
    return sanitize(content) == content


def _validate_url(url: str) -> None:
    try:
        if any(c.isspace() for c in url) or sanitize(url) != url:
            raise ValueError
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError
        if parts.port == 0:
            raise ValueError
    except ValueError:
        raise FetchArgumentError("URL must be an absolute HTTP or HTTPS URL with a valid host and port") from None


def build_request(args, url: str, *, interactive: bool) -> AcquisitionRequest:
    headers = []
    for header in args.header:
        name, sep, value = header.partition(":")
        if not sep or not HEADER_TOKEN.fullmatch(name) or not _valid_field_value(value):
            raise FetchArgumentError("--header requires a valid HTTP field name and value")
        headers.append((name, value.strip(" \t")))
    if not _valid_field_value(args.user_agent):
        raise FetchArgumentError("--user-agent contains invalid control characters")

    settings = AcquisitionSettings(
        connect_timeout=_seconds(args.connect_timeout, "--connect-timeout"),
        timeout=_seconds(args.timeout, "--timeout"),
        max_body_size=_count(args.max_body_size, "--max-body-size"),
        max_header_size=_count(args.max_header_size, "--max-header-size"),
        max_redirects=_count(args.max_redirects, "--max-redirects"),
        redirect_mode="follow" if args.follow else ("prompt" if interactive else "never"),
        allow_private=args.allow_private,
        verify_tls=not args.insecure,
    )
    return AcquisitionRequest(url, args.method, args.user_agent, tuple(headers), settings)


def _color(stream) -> bool:
    return stream.isatty() and "NO_COLOR" not in os.environ


def _confirm_redirect(url: str) -> bool:
    print(f"Follow redirect to {safe_url(url)}? [y/N] ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip().lower() in {"y", "yes"}


def _batch_requests(args, template):
    for url in args.urls:
        yield replace(template, original_url=url)

    def read(stream):
        for line in stream:
            url = line.strip()
            if url:
                _validate_url(url)
                yield replace(template, original_url=url)

    try:
        for source in args.input:
            if source == "-":
                yield from read(sys.stdin)
            else:
                with open(source, encoding="utf-8") as stream:
                    yield from read(stream)
    except (OSError, UnicodeError):
        raise FetchArgumentError("unable to read URL input as UTF-8") from None


def run_fetch(args, acquire: Acquire | None) -> int:
    if not args.urls and not args.input:
        raise FetchArgumentError("provide at least one URL or an --input source")
    if args.input.count("-") > 1:
        raise FetchArgumentError("--input - may only be specified once")
    concurrency = _count(args.concurrency, "--concurrency")
    if concurrency == 0:
        raise FetchArgumentError("--concurrency requires a positive integer")
    for url in args.urls:
        _validate_url(url)
    batch = bool(args.input) or len(args.urls) > 1
    request = build_request(
        args, args.urls[0] if args.urls else "",
        interactive=not batch and sys.stdin.isatty() and sys.stderr.isatty(),
    )
    if args.max_save_bytes is not None and args.save is None:
        raise FetchArgumentError("--max-save-bytes requires --save")
    budget = DEFAULT_BUDGET if args.max_save_bytes is None else _count(args.max_save_bytes, "--max-save-bytes")
    if args.save == "":
        raise FetchArgumentError("--save requires a directory")
    store = nullcontext() if args.save is None else EvidenceWriter.open(args.save, budget)
    if args.save is not None:
        print("Soral saves unredacted metadata and bodies. Evidence may contain credentials and personal data.",
              file=sys.stderr)
    try:
        with store as writer:
            return _run_fetch(args, acquire, request, batch, concurrency, writer)
    except EvidenceError as exc:
        print(f"soral fetch: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        if args.save is None:
            raise
        return 130


def _run_fetch(args, acquire, request, batch, concurrency, writer):
    if writer is not None and writer.exhausted:
        print("soral fetch: evidence budget exhausted. No acquisitions started.", file=sys.stderr)
        if batch and args.format == "json":
            print("[]")
        return 1
    if args.insecure:
        label = "soral: warning"
        if _color(sys.stderr):
            label = f"\x1b[33m{label}\x1b[0m"
        print(f"{label}: TLS certificate verification disabled in request settings", file=sys.stderr)

    cancel = Event()
    if acquire is None:
        from .fetch import fetch

        try:
            warning = load(config_path())["warning"]
        except ValueError:
            print("soral fetch: invalid local configuration", file=sys.stderr)
            return 2
        except PermissionError:
            print("soral fetch: configuration access denied or rejected by symlink policy", file=sys.stderr)
            return 2 if batch else 1
        except OSError:
            print("soral fetch: unable to read local configuration", file=sys.stderr)
            return 2 if batch else 1

        notified = False
        notice_lock = Lock()
        resolver_slots = BoundedSemaphore(concurrency) if batch else None

        def notice():
            nonlocal notified
            if warning:
                with notice_lock:
                    if not notified:
                        print("Soral makes real HTTP requests; servers may log your activity.", file=sys.stderr)
                        notified = True

        def acquire(target):
            return fetch(
                target, confirm=_confirm_redirect, on_start=notice,
                cancel=cancel if batch else None, resolver_slots=resolver_slots,
                capture_history=writer is not None,
            )

    color = args.format == "text" and _color(sys.stdout)

    def format_result(result, evidence=None):
        return format_acquisition(
            result, args.format, verbose=args.verbose, body=args.body, color=color, evidence=evidence,
        )

    def persist(target, index, result, completion):
        try:
            return writer.save(target, result, index, completion), result.exit_code
        except EvidenceError as exc:
            print(f"soral fetch: {exc}", file=sys.stderr)
            return {"status": "failed", "error": exc.view()}, 1

    if not batch:
        result = acquire(request)
        evidence, code = ((None, result.exit_code) if writer is None else persist(request, 0, result, 0))
        print(format_result(result, evidence))
        return code

    emitted = False

    def emit(result, evidence=None):
        nonlocal emitted
        prefix = ""
        if args.format == "json":
            prefix = ",\n" if emitted else "[\n"
        elif args.format == "text":
            heading = safe_url(result.original_url)
            separator = "-" * 32
            if color:
                heading = f"\x1b[1m{heading}\x1b[0m"
                separator = f"\x1b[2m{separator}\x1b[0m"
            prefix = (f"\n{separator}\n\n" if emitted else "") + f"{heading}\n"
        sys.stdout.write(prefix + format_result(result, evidence) + ("\n" if args.format != "json" else ""))
        sys.stdout.flush()
        emitted = True

    def finish_output():
        if args.format == "json":
            print("\n]" if emitted else "[]", flush=True)

    completion = 0
    notified_stop = False

    def process(target, index, result, stop_scheduling):
        nonlocal completion, notified_stop
        evidence, code = persist(target, index, result, completion)
        completion += 1
        if writer.exhausted:
            stop_scheduling()
        if writer.exhausted and not notified_stop:
            print("soral fetch: evidence budget reached. Scheduling stopped. Active results will be reported.",
                  file=sys.stderr)
            notified_stop = True
        emit(result, evidence)
        return code

    code = run_batch(_batch_requests(args, request), acquire, emit, finish_output, concurrency, cancel,
                     process=process if writer is not None else None)
    if code == 2:
        print("soral fetch: no URLs in the input", file=sys.stderr)
    return code
