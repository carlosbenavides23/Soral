import contextlib
from base64 import b64decode
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import io
import json
import os
import socket
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from soral import __version__
from soral.acquisition import (
    AcquisitionError, AcquisitionResult, AcquisitionSettings, Exchange, HeaderBlock, Redirect,
    Timings, TLSInfo,
)
from soral.cli import main
from soral.fetch_cli import _confirm_redirect

URL = "https://example.invalid/"
START = datetime(2026, 12, 12, 0, 0, tzinfo=timezone(timedelta(hours=-6)))


class Stream(io.StringIO):
    def __init__(self, terminal=False):
        super().__init__()
        self.terminal = terminal

    def isatty(self):
        return self.terminal


def result(response=None, error=None, **kwargs):
    return AcquisitionResult(URL, START, response=response, error=error, **kwargs)


def response(status=200, body=b"", **kwargs):
    return Exchange(URL, effective_url=URL, status=status, body=body, complete=True, **kwargs)


class FetchTests(unittest.TestCase):
    def setUp(self):
        for target in ("socket.getaddrinfo", "socket.socket.connect", "socket.create_connection"):
            guard = patch(target, side_effect=AssertionError("network access"))
            guard.start()
            self.addCleanup(guard.stop)
        locale = patch.dict(os.environ)
        locale.start()
        self.addCleanup(locale.stop)
        os.environ.pop("NO_COLOR", None)

    def call(self, args=(), *, acquire=None, stdin=False, stdout=False, stderr=False, url=URL):
        out, err = Stream(stdout), Stream(stderr)
        with patch.object(sys, "stdin", Stream(stdin)), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(["fetch", url, *args], acquire=acquire)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_default_settings_and_no_transport(self):
        acquire = Mock(return_value=result(response()))
        self.assertEqual(self.call(acquire=acquire)[0], 0)
        request = acquire.call_args.args[0]
        self.assertEqual((request.original_url, request.method, request.headers), (URL, "GET", ()))
        self.assertEqual(request.user_agent, f"soral/{__version__}")
        self.assertEqual(request.settings, AcquisitionSettings())

        with patch.dict(sys.modules, {"pycurl": None}):
            code, out, err = self.call(["--format", "json"])
            self.assertEqual((code, err), (1, ""))
            self.assertEqual(json.loads(out)["error"], {
                "code": "transport_unavailable",
                "message": "HTTP transport is unavailable. A compatible PycURL/libcurl build with destination checks is required.",
                "phase": "setup",
            })
            with contextlib.redirect_stdout(io.StringIO()) as offline:
                self.assertEqual(main(["version"]), 0)
            self.assertEqual(offline.getvalue(), f"soral {__version__}\n")

    def test_options_duplicate_request_headers_and_interactivity(self):
        acquire = Mock(return_value=result(response()))
        code, out, err = self.call([
            "--method", "OPTIONS", "--user-agent", "fixture", "--header", "X-Test: first",
            "--header", "x-test: second", "--connect-timeout", "1.5", "--timeout", "4",
            "--max-body-size", "0", "--max-header-size", "64", "--max-redirects", "0",
            "--allow-private", "--insecure", "--follow", "--format", "jsonl",
        ], acquire=acquire, stdin=True, stderr=True)
        self.assertEqual(code, 0)
        self.assertIn("TLS certificate verification", err)
        self.assertIn("\x1b[", err)
        self.assertNotIn("\x1b", out)
        self.assertEqual(len(out.splitlines()), 1)
        request = acquire.call_args.args[0]
        self.assertEqual((request.method, request.user_agent), ("OPTIONS", "fixture"))
        self.assertEqual(request.headers, (("X-Test", "first"), ("x-test", "second")))
        self.assertEqual(request.settings, AcquisitionSettings(1.5, 4, 0, 64, 0, "follow", True, False))

        for stdin, stderr, expected in [(True, True, "prompt"), (True, False, "never"),
                                        (False, True, "never"), (False, False, "never")]:
            with self.subTest(stdin=stdin, stderr=stderr):
                self.call(acquire=acquire, stdin=stdin, stderr=stderr)
                self.assertEqual(acquire.call_args.args[0].settings.redirect_mode, expected)

    def test_invalid_arguments_do_not_leak_values(self):
        acquire = Mock()
        for url, options in [
            (URL, ["--method", "secret-value"]),
            (URL, ["--header", "secret-value"]),
            (URL, ["--header", "X-Custom:secret-value\r\nInjected: yes"]),
            (URL, ["--user-agent", "secret-value\x1b"]),
            (URL, ["--header=Authorization: secret-value", "extra-secret-value"]),
            (URL, ["--unexpected=secret-value"]),
            (URL, ["--insecur"]),
            (URL, ["--timeout", "nan"]),
            (URL, ["--connect-timeout", "0"]),
            (URL, ["--max-body-size", "-1"]),
            (URL, ["--max-redirects", "1.5"]),
            ("file:///secret-value", []),
            ("https://host:secret-value/", []),
            ("https://", []),
        ]:
            with self.subTest(url=url, options=options):
                code, out, err = self.call(options, acquire=acquire, url=url)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err)
                self.assertNotIn("secret-value", err)
                self.assertNotIn("\x1b", err)
        acquire.assert_not_called()

    def test_complete_partial_failed_and_precedence(self):
        incomplete = replace(response(404, b"prefix"), complete=False)
        header_only = replace(incomplete, body=None, header_blocks=(HeaderBlock(404, (), "final"),))
        declined = Redirect(URL, 302, URL, "declined", "user_declined")
        blocked = Redirect(URL, 302, "http://127.0.0.1/", "blocked", "blocked_by_policy")
        cases = [
            (result(response(404)), 0, "complete"),
            (result(response(500)), 0, "complete"),
            (result(response(200, method="HEAD")), 0, "complete"),
            (result(response(302), redirects=(declined,)), 0, "complete"),
            (result(incomplete, AcquisitionError("body_limit", "body")), 3, "partial"),
            (result(header_only, AcquisitionError("timeout", "body")), 3, "partial"),
            (result(error=AcquisitionError("timeout", "connect")), 1, "failed"),
            (result(response(302), AcquisitionError("blocked_by_policy", "destination", 1),
                    redirects=(blocked,)), 1, "failed"),
            (result(response(302), AcquisitionError("redirect_limit", "redirect")), 1, "failed"),
            (result(response(302), AcquisitionError("timeout", "connect", 1)), 3, "partial"),
            (result(Exchange(URL), AcquisitionError("connection_error", "connect")), 1, "failed"),
        ]
        for value, expected_code, outcome in cases:
            with self.subTest(expected_code=expected_code, value=value):
                code, out, err = self.call(["--format", "json"], acquire=Mock(return_value=value))
                self.assertEqual((code, err), (expected_code, ""))
                data = json.loads(out)
                self.assertEqual(data["outcome"], outcome)
                if value.response:
                    self.assertEqual(data["response"]["status"], value.response.status)
                if value.error:
                    self.assertEqual(data["error"]["code"], value.error.code)
                    self.assertEqual(data["error"]["phase"], value.error.phase)
                    if value.error.hop_index is not None:
                        self.assertEqual(data["error"]["hop_index"], value.error.hop_index)

    def test_machine_formats_round_trip_and_missing_observations(self):
        raw = b"\x00\xff\r\n\x1b"
        exchange = replace(response(
            404, raw, sent_headers=(), transferred_bytes=None, decoded_bytes=8,
            timings=Timings(connect_ms=0, first_byte_ms=float("nan")), tls=TLSInfo(),
        ), complete=False)
        acquire = Mock(return_value=result(
            exchange, AcquisitionError("body_limit", "body"),
            missing={"/response/transferred_bytes": "unsupported", "/response/tls/cipher": "unsupported"},
        ))
        for fmt in ("json", "jsonl"):
            code, out, err = self.call(["--body", "--format", fmt], acquire=acquire, stdout=True)
            self.assertEqual((code, err, len(out.splitlines())), (3, "", 1))
            data = json.loads(out)
            self.assertEqual((data["kind"], data["schema_version"]), ("http_acquisition", "1"))
            self.assertEqual(data["started_at"], "2026-12-12T06:00:00+00:00")
            observed = data["response"]
            self.assertEqual(observed["sent_headers"], [])
            self.assertEqual(observed["timings"]["connect_ms"], 0)
            self.assertIsNone(observed["timings"]["first_byte_ms"])
            self.assertEqual(data["missing"]["/response/transferred_bytes"], "unsupported")
            self.assertEqual(data["missing"]["/response/tls/cipher"], "unsupported")
            self.assertEqual(data["missing"]["/response/timings/first_byte_ms"], "unavailable")
            self.assertEqual((observed["transferred_bytes"], observed["decoded_bytes"],
                              observed["retained_bytes"]), (None, 8, len(raw)))
            body = observed["body"]
            self.assertEqual(b64decode(body["data"], validate=True), raw)
            self.assertEqual((body["encoding"], body["retained_bytes"], body["complete"]),
                             ("base64", len(raw), False))
        data = json.loads(self.call(["--format", "json"], acquire=acquire)[1])
        self.assertNotIn("body", data["response"])
        empty = json.loads(self.call(
            ["--body", "--format", "json"], acquire=Mock(return_value=result(response())),
        )[1])
        self.assertEqual(empty["response"]["body"], {
            "encoding": "base64", "data": "", "retained_bytes": 0, "complete": True,
        })

    def test_redaction_in_every_output_and_terminal_sanitization(self):
        url = "https://user:credential-secret@example.invalid/docs/%74oken/path-secret/guide%3Bid=matrix-secret?token=query-secret#fragment-secret"
        headers = (("Set-Cookie", "session=secret"), ("Set-Cookie", "theme=secret"),
                   ("X-Custom-Key", "secret"), ("Content-Length", "18"), ("Bad\x1bName", "secret"),
                   ("Content-Type", "text/plain; charset=utf-8"), ("Server", "fixture/2\x1b[31m"),
                   ("Date", "Sat, 12 Dec 2026 00:00:00 GMT"), ("Proxy-Authenticate", "secret"))
        exchange = replace(
            response(302, b"payload\x1b[31m\r\nsecond\rline\n\x07"),
            effective_url=url, sent_headers=(("Authorization", "secret"), ("Cookie", "secret"),
                                            ("User-Agent", "fixture-agent/1"), ("Accept", "text/plain"),
                                            ("Host", "example.invalid"), ("Accept-Encoding", "gzip, br")),
            header_blocks=(HeaderBlock(302, headers, "final"),),
        )
        value = replace(result(exchange, redirects=(
            Redirect(url, 302, url, "declined", "user_declined"),
        )), original_url=url)
        acquire = Mock(return_value=value)
        for fmt in ("text", "json", "jsonl"):
            code, out, err = self.call(["--verbose", "--format", fmt], acquire=acquire)
            self.assertEqual((code, err), (0, ""))
            self.assertNotIn("secret", out)
            self.assertNotIn("payload", out)
            self.assertNotIn("\x1b", out)
            self.assertEqual(out.count("Set-Cookie"), 2)
            for visible in ("18", "declined", "/docs/%74oken/[redacted]/guide;[redacted]",
                            "text/plain; charset=utf-8", "fixture/2", "Sat, 12 Dec 2026",
                            "fixture-agent/1", "gzip, br"):
                self.assertIn(visible, out)
        out = self.call(["--body"], acquire=acquire)[1]
        self.assertIn("payload\\u001b[31m\nsecond\\u000dline\n\\u0007", out)
        self.assertNotIn("\x07", out)
        out = self.call(["--body"], acquire=Mock(return_value=result(response(body=b"\xff"))))[1]
        self.assertIn("Base64 /w==", out)

    def test_redirect_prompt_uses_the_same_redacted_url(self):
        stderr = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO("n\n")), contextlib.redirect_stderr(stderr):
            self.assertFalse(_confirm_redirect("https://user:secret@example.invalid/docs?key=secret#secret"))
        self.assertIn("https://example.invalid/docs?", stderr.getvalue())
        self.assertNotIn("secret", stderr.getvalue())

    def test_summary_and_verbose_timing_precision(self):
        fingerprints = ("a" * 64, "b" * 64)
        exchange = response(
            body=b"hello", method="GET", remote_ip="192.0.2.1", http_version="1.1",
            header_blocks=(
                HeaderBlock(103, (("Content-Type", "application/json"),), "interim"),
                HeaderBlock(200, (("Content-Type", "text/plain"),), "final"),
            ),
            tls=TLSInfo(verification="verified", certificate_sha256=fingerprints),
            timings=Timings(connect_ms=1.236, total_ms=32.001),
        )
        acquire = Mock(return_value=result(exchange, elapsed_ms=35.6789))
        code, out, err = self.call(acquire=acquire)
        self.assertEqual((code, err), (0, ""))
        self.assertLess(out.index("\nRequest\n"), out.index("\nResponse\n"))
        self.assertLess(out.index("\nResponse\n"), out.index("\nTransfer\n"))
        for label, value in (
            ("Original URL", URL), ("Effective URL", URL), ("Method", "GET"), ("HTTP status", "200"),
            ("HTTP version", "1.1"), ("Remote IP", "192.0.2.1"), ("Content-Type", "text/plain"),
            ("TLS verification", "verified"), ("Retained bytes", "5"), ("Redirects", "0"),
            ("Total (ms)", "35.68"),
        ):
            self.assertIn(f"  {label:<16} {value}", out)
        self.assertNotIn("application/json", out)
        _, verbose, _ = self.call(["--verbose"], acquire=acquire)
        self.assertIn("Connect          1.24", verbose)
        for fingerprint in fingerprints:
            self.assertIn(f"SHA-256          {fingerprint}\n", verbose)
        machine = json.loads(self.call(["--format", "json"], acquire=acquire)[1])
        self.assertEqual(machine["elapsed_ms"], 35.6789)
        self.assertEqual(machine["response"]["timings"]["connect_ms"], 1.236)
        self.assertEqual(machine["response"]["tls"]["certificate_sha256"], list(fingerprints))

    def test_help_descriptions_and_defaults(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as result:
                main(["fetch", "--help"])
        self.assertEqual((result.exception.code, err.getvalue()), (0, ""))
        help_text = " ".join(out.getvalue().split())
        for description in ("absolute HTTP or HTTPS URL", "default: GET", "repeatable",
                            f"default: soral/{__version__}", "seconds (default: 5)",
                            "excluding prompts (default: 30)", "bytes (default: 10485760)",
                            "bytes (default: 131072)", "maximum redirects to follow (default: 5)",
                            "default: text"):
            self.assertIn(description, help_text)

    def test_color_is_stream_specific_and_respects_no_color(self):
        acquire = Mock(return_value=result(response()))
        for stdout, stderr in ((True, False), (False, True), (True, True), (False, False)):
            with self.subTest(stdout=stdout, stderr=stderr):
                code, out, err = self.call(["--insecure"], acquire=acquire, stdout=stdout, stderr=stderr)
                self.assertEqual(code, 0)
                self.assertEqual("\x1b[" in out, stdout)
                self.assertEqual("\x1b[" in err, stderr)
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            _, out, err = self.call(["--insecure"], acquire=acquire, stdout=True, stderr=True)
            self.assertNotIn("\x1b", out + err)

    def test_module_entry_point_with_pipes(self):
        completed = subprocess.run(
            [sys.executable, "-c",
             "import runpy, sys; sys.modules['pycurl'] = None; runpy.run_module('soral', run_name='__main__')",
             "fetch", URL, "--format", "jsonl"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5,
        )
        self.assertEqual((completed.returncode, completed.stderr), (1, ""))
        self.assertEqual(len(completed.stdout.splitlines()), 1)
        self.assertEqual(json.loads(completed.stdout)["error"]["code"], "transport_unavailable")
