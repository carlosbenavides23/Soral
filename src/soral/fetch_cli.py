"""Parse single-URL fetch settings and present synthetic or unavailable results."""
from collections.abc import Callable
from datetime import datetime, timezone
import math
import os
import sys
from urllib.parse import urlsplit

from . import __version__
from .acquisition import (
    HEADER_TOKEN, AcquisitionError, AcquisitionRequest, AcquisitionResult, AcquisitionSettings,
)
from .acquisition_output import format_acquisition
from .contracts import sanitize

Acquire = Callable[[AcquisitionRequest], AcquisitionResult]
DEFAULT_SETTINGS = AcquisitionSettings()


class FetchArgumentError(ValueError):
    """Invalid invocation with a diagnostic that omits argument values."""


def add_fetch_arguments(parser):
    parser.add_argument("url", metavar="URL")
    parser.add_argument("--method", choices=("GET", "HEAD", "OPTIONS"), default="GET")
    parser.add_argument("--header", action="append", default=[], metavar="NAME: VALUE")
    parser.add_argument("--user-agent", default=f"soral/{__version__}")
    parser.add_argument("--connect-timeout", default=str(DEFAULT_SETTINGS.connect_timeout), metavar="SECONDS")
    parser.add_argument("--timeout", default=str(DEFAULT_SETTINGS.timeout), metavar="SECONDS")
    parser.add_argument("--max-body-size", default=str(DEFAULT_SETTINGS.max_body_size), metavar="BYTES")
    parser.add_argument("--max-header-size", default=str(DEFAULT_SETTINGS.max_header_size), metavar="BYTES")
    parser.add_argument("--max-redirects", default=str(DEFAULT_SETTINGS.max_redirects))
    parser.add_argument("--follow", action="store_true", help="follow redirects without prompting")
    parser.add_argument("--allow-private", action="store_true", help="permit private and local destinations")
    parser.add_argument("--insecure", action="store_true", help="disable certificate verification")
    parser.add_argument("--verbose", action="store_true", help="show extended acquisition details")
    parser.add_argument("--body", action="store_true", help="explicitly disclose retained body bytes")
    parser.add_argument("--format", choices=("text", "json", "jsonl"), default="text")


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


def build_request(args, *, interactive: bool) -> AcquisitionRequest:
    try:
        if any(c.isspace() for c in args.url) or sanitize(args.url) != args.url:
            raise ValueError
        parts = urlsplit(args.url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError
        if parts.port == 0:
            raise ValueError
    except ValueError:
        raise FetchArgumentError("URL must be an absolute HTTP or HTTPS URL with a valid host and port") from None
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
    return AcquisitionRequest(args.url, args.method, args.user_agent, tuple(headers), settings)


def _color(stream) -> bool:
    return stream.isatty() and "NO_COLOR" not in os.environ


def run_fetch(args, acquire: Acquire | None) -> int:
    request = build_request(args, interactive=sys.stdin.isatty() and sys.stderr.isatty())
    if args.insecure:
        label = "soral: warning"
        if _color(sys.stderr):
            label = f"\x1b[33m{label}\x1b[0m"
        print(f"{label}: TLS certificate verification disabled in request settings", file=sys.stderr)
    if acquire is None:
        result = AcquisitionResult(
            request.original_url,
            datetime.now(timezone.utc),
            error=AcquisitionError("transport_unavailable", "setup"),
        )
    else:
        result = acquire(request)
    print(format_acquisition(
        result, args.format, verbose=args.verbose, body=args.body,
        color=args.format == "text" and _color(sys.stdout),
    ))
    return result.exit_code
