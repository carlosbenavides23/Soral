"""Batch scheduling and CLI contracts with deterministic synthetic acquisitions."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Barrier, BoundedSemaphore, Event, Lock
from time import monotonic
import unittest
from unittest.mock import patch

from soral.acquisition import (
    AcquisitionError, AcquisitionRequest, AcquisitionResult, AcquisitionSettings, Exchange,
)
from soral.batch import run_batch
from soral.cli import main
from soral.destination import DestinationError, authorize, parse_destination

BASE = "https://batch.invalid/"


class Terminal(io.StringIO):
    def isatty(self):
        return True


def synthetic(request):
    url = request.original_url
    if url.endswith("/fail"):
        return AcquisitionResult(url, datetime.now(timezone.utc), error=AcquisitionError("dns_error", "destination"))
    partial = url.endswith("/partial")
    response = Exchange(url, body=b"prefix", status=404, complete=not partial)
    error = AcquisitionError("body_limit", "body") if partial else None
    return AcquisitionResult(url, datetime.now(timezone.utc), response=response, error=error)


class BatchTests(unittest.TestCase):
    def call(self, args, *, stdin="", acquire=synthetic, terminal=False, stdout_tty=False):
        out = Terminal() if stdout_tty else io.StringIO()
        err = Terminal() if terminal else io.StringIO()
        stream = Terminal(stdin) if terminal else io.StringIO(stdin)
        with patch.object(sys, "stdin", stream), redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(["fetch", *args], acquire=acquire)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_input_sources_duplicates_and_redirect_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first"
            second = Path(directory) / "second"
            first.write_text(f"\n {BASE}one \n{BASE}two\n", encoding="utf-8")
            second.write_text(f"{BASE}three\n", encoding="utf-8")
            modes = []

            def acquire(request):
                modes.append(request.settings.redirect_mode)
                return synthetic(request)

            code, out, err = self.call(
                [BASE + "one", "--input", str(first), BASE + "two", "--input", "-",
                 "--input", str(second), "--concurrency", "1", "--format", "json"],
                stdin=BASE + "stdin\n", acquire=acquire, terminal=True,
            )
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([item["original_url"] for item in json.loads(out)],
                         [BASE + path for path in ("one", "two", "one", "two", "stdin", "three")])
        self.assertEqual(modes, ["never"] * 6)
        self.call(["--input", "-", "--follow"], stdin=BASE + "path\n", acquire=acquire, terminal=True)
        self.assertEqual(modes[-1], "follow")
        code, out, err = self.call([BASE, "--format", "json"], acquire=acquire, terminal=True)
        self.assertEqual((code, err, modes[-1]), (0, "", "prompt"))
        self.assertIsInstance(json.loads(out), dict)

    def test_aggregate_codes_and_format(self):
        for paths, expected in (
            (("success", "success"), 0), (("fail", "fail"), 1),
            (("success", "fail"), 3), (("partial", "partial"), 3),
        ):
            with self.subTest(paths=paths):
                code, out, err = self.call([*(BASE + path for path in paths), "--format", "jsonl"])
                self.assertEqual((code, err, len(out.splitlines())), (expected, "", 2))
                for line in out.splitlines():
                    self.assertEqual(json.loads(line)["schema_version"], "1")
        code, out, err = self.call([BASE + "one", BASE + "two"])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.startswith(BASE + "one\nComplete\n"))
        self.assertIn(f"\n{'-' * 32}\n\n{BASE}two\nComplete\n", out)

    def test_batch_text_headings_preserve_redaction_and_result_sections(self):
        supplied = "https://user:credential@batch.invalid/token/sensitive/success?key=query#fragment"
        redacted = BASE + "token/[redacted]/success"
        args = [supplied, BASE + "partial", BASE + "fail", supplied, "--concurrency", "1", "--verbose"]
        code, out, err = self.call(args)
        self.assertEqual((code, err), (3, ""))
        blocks = out.strip().split(f"\n\n{'-' * 32}\n\n")
        self.assertEqual([block.splitlines()[:2] for block in blocks], [
            [redacted, "Complete"], [BASE + "partial", "Partial"],
            [BASE + "fail", "Failed"], [redacted, "Complete"],
        ])
        for block in blocks:
            for title in ("Request", "Response", "Transfer", "Unavailable observations"):
                self.assertIn(f"\n{title}\n", block)
        for secret in ("credential", "sensitive", "query", "fragment"):
            self.assertNotIn(secret, out)

    def test_text_heading_sanitization_and_terminal_style(self):
        def acquire(request):
            result = synthetic(request)
            return AcquisitionResult(result.original_url + "/\x1b[31m", result.started_at,
                                     response=result.response)

        with patch.dict(os.environ):
            os.environ.pop("NO_COLOR", None)
            args = [BASE + "one", BASE + "two", "--concurrency", "1"]
            _, plain, _ = self.call(args, acquire=acquire)
            _, styled, _ = self.call(args, acquire=acquire, stdout_tty=True)
            with patch.dict(os.environ, {"NO_COLOR": "1"}):
                _, no_color, _ = self.call(args, acquire=acquire, stdout_tty=True)
            heading = BASE + r"one/\u001b[31m"
            self.assertTrue(plain.startswith(heading + "\nComplete\n"))
            self.assertTrue(styled.startswith(f"\x1b[1m{heading}\x1b[0m\n"))
            self.assertIn(f"\x1b[2m{'-' * 32}\x1b[0m", styled)
            self.assertNotIn("\x1b[31m", styled)
            self.assertEqual(plain, no_color)
        _, single, _ = self.call([BASE + "one"], acquire=acquire)
        self.assertTrue(single.startswith("Complete\n"))
        self.assertNotIn("-" * 32, single)

    def test_invalid_input_is_safe_and_preserves_results_already_started(self):
        for args in ([], ["--input", "-", "--input", "-"], [BASE, "--concurrency", "0"]):
            self.assertEqual(self.call(args)[0], 2)
        code, out, err = self.call(["--input", "-", "--format", "json"], stdin="\n")
        self.assertEqual((code, json.loads(out)), (2, []))
        self.assertIn("no URLs", err)
        code, out, err = self.call(
            ["--input", "-", "--format", "json", "--concurrency", "1"],
            stdin=f"{BASE}valid\nhttps://secret.invalid:secret/\n",
        )
        self.assertEqual((code, len(json.loads(out))), (2, 1))
        self.assertNotIn("secret", out + err)

    def test_default_five_workers(self):
        started = Barrier(5, timeout=3)
        lock = Lock()
        active = maximum = 0

        def acquire(request):
            nonlocal active, maximum
            with lock:
                active += 1
                maximum = max(maximum, active)
            if not request.original_url.endswith("/last"):
                started.wait()
            with lock:
                active -= 1
            return synthetic(request)

        code, out, err = self.call([*(BASE + str(n) for n in range(5)), BASE + "last", "--format", "json"],
                                   acquire=acquire)
        self.assertEqual((code, err, maximum, len(json.loads(out))), (0, "", 5, 6))

    def test_completion_order_with_two_workers(self):
        release_slow = Event()
        emitted = []

        def acquire(request):
            if request.original_url.endswith("/slow") and not release_slow.wait(3):
                raise AssertionError("fast result was not emitted")
            return synthetic(request)

        def emit(result):
            emitted.append(result.original_url)
            if result.original_url.endswith("/fast"):
                release_slow.set()

        requests = [
            AcquisitionRequest(BASE + path, "GET", "fixture", (), AcquisitionSettings())
            for path in ("slow", "fast")
        ]
        self.assertEqual(run_batch(requests, acquire, emit, lambda: None, 2, Event()), 0)
        self.assertEqual(emitted, [BASE + "fast", BASE + "slow"])

    def test_timed_out_resolver_keeps_its_batch_slot(self):
        release = Event()
        started = Event()

        def resolve(*args, **kwargs):
            started.set()
            release.wait(3)
            return []

        dest = parse_destination(BASE)
        slots = BoundedSemaphore(1)
        with patch("socket.getaddrinfo", side_effect=resolve) as dns:
            try:
                with self.assertRaisesRegex(DestinationError, "timeout"):
                    authorize(dest, allow_private=False, deadline=monotonic() + 0.15, slots=slots, cancel=Event())
                self.assertTrue(started.is_set())
                with self.assertRaisesRegex(DestinationError, "timeout"):
                    authorize(dest, allow_private=False, deadline=monotonic() + 0.05, slots=slots, cancel=Event())
                self.assertEqual(dns.call_count, 1)
            finally:
                release.set()
            self.assertTrue(slots.acquire(timeout=1))
            slots.release()
