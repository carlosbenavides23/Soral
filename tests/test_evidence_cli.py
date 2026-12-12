"""D-018 offline commands, save receipts and bounded batch scheduling."""
from base64 import b64decode
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime
import errno
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch

from soral.acquisition import AcquisitionError, AcquisitionResult
from soral.cli import main
from soral.evidence import CHUNK, DEFAULT_BUDGET, EvidenceError
from soral.evidence_reader import EvidenceReader, EvidenceRecord
from soral.evidence_store import EvidenceWriter

from test_evidence_store import BODY, REQUEST, START, URL, publish, result, rewrite


def command(args, *, acquire=None, stdin=""):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err), patch.object(sys, "stdin", StringIO(stdin)):
        try:
            code = main(args, acquire=acquire)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class EvidenceCLITests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.location = str(self.root)
        self.fixed_date = Mock(wraps=datetime)
        self.fixed_date.now.return_value = START

    def fetch(self, *args, acquire=lambda request: result(), stdin=""):
        return command(["fetch", *args, "--save", self.location], acquire=acquire, stdin=stdin)

    def offline(self, action, *args):
        return command(["evidence", action, self.location, *args])

    def record_size(self, item):
        return sum(path.stat().st_size for path in (self.root / item).rglob("*") if path.is_file())

    def test_save_receipt_privacy_and_compact_listing(self):
        code, stdout, stderr = self.fetch(URL, "--header", "Authorization: request-secret", "--format", "json")
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr.count("unredacted metadata"), 1)
        data = json.loads(stdout)
        self.assertNotIn("body", data["response"])
        item = data["evidence"]["id"]
        run_id = data["evidence"]["run_id"]
        self.assertEqual(data["evidence"]["status"], "saved")
        self.assertEqual((self.root / item / "bodies/000000.bin").read_bytes(), BODY)
        manifest = json.loads((self.root / item / "manifest.json").read_bytes())
        self.assertEqual(manifest["request"]["headers"], [["Authorization", "request-secret"]])
        for text in (stdout, stderr):
            self.assertNotIn("request-secret", text)
            self.assertNotIn("query-secret", text)
        code, text, stderr = self.offline("list")
        self.assertEqual((code, stderr), (0, ""))
        lines = text.splitlines()
        self.assertTrue(lines[0].endswith("/token/[redacted]"))
        for value in (item, "complete", "200", str(len(BODY)), "2026-12-12T14:05:13"):
            self.assertIn(value, "\n".join(lines[1:]))
        self.assertEqual(len(lines), 6)
        code, stdout, _ = self.offline("list", "--run", run_id, "--format", "jsonl")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["integrity"], "manifest_valid")
        self.assertEqual(self.offline("list", "--run", "0" * 32, "--format", "json")[1].strip(), "[]")

    def test_offline_show_safe_formats_and_unavailable_transport(self):
        item = publish(self.root)
        # Unknown optional fields and terminal escapes never become public metadata.
        def modify(data):
            data["request"]["headers"].append(["Bad\x1b", "unknown-secret"])
            data["producer"]["optional"] = "unknown-secret"
            data["exchanges"][0]["header_blocks"][1]["headers"].append(["Server", "\x1b[31mfixture"])
        rewrite(self.root / item, modify)
        with patch.dict(sys.modules, pycurl=None), patch("socket.socket", side_effect=AssertionError), \
                patch("socket.getaddrinfo", side_effect=AssertionError):
            for fmt in ("text", "json", "jsonl"):
                code, stdout, stderr = self.offline("show", item, "--hop", "0", "--verbose", "--body",
                                                    "--format", fmt)
                self.assertEqual((code, stderr), (0, ""))
                for secret in ("request-secret", "sent-secret", "unknown-secret", "query-secret",
                               "fragment-secret", "path-secret", "id=one", "id=two", "\x1b"):
                    self.assertNotIn(secret, stdout)
                if fmt != "text":
                    record = json.loads(stdout)
                    self.assertEqual(record["integrity"], "manifest_and_body_valid")
                    self.assertEqual(b64decode(record["body"]["data"], validate=True), BODY)
                else:
                    self.assertIn("Base64 ", stdout)
            self.assertEqual(self.offline("list")[0], 0)
            self.assertEqual(self.offline("verify", item)[0], 0)
        self.assertEqual(self.offline("show", item, "--hop", "9")[0], 1)
        self.assertEqual(self.offline("show", "../outside")[0], 2)

    def test_verified_show_survives_source_change_and_limits_formats(self):
        for data, fmt in ((BODY, "json"), (BODY * CHUNK, "jsonl"),
                          (b"a" * (CHUNK - 1) + b"\r\n" + b"b\x1b", "text")):
            with self.subTest(fmt=fmt):
                item = publish(self.root, result(data))
                target = self.root / item / "bodies/000000.bin"
                verify = EvidenceRecord._check_body

                def mutate(*args):
                    verify(*args)
                    target.write_bytes(b"X" * len(data))

                with patch.object(EvidenceRecord, "_check_body", side_effect=mutate):
                    code, out, err = self.offline("show", item, "--body", "--format", fmt)
                self.assertEqual((code, err), (0, ""))
                if fmt == "text":
                    self.assertEqual(out.split("\nBody\n")[1], "a" * (CHUNK - 1) + "\nb\\u001b\n")
                else:
                    self.assertEqual(b64decode(json.loads(out)["body"]["data"], validate=True), data)
                code, out, _ = self.offline("show", item, "--body", "--format", "json")
                self.assertEqual(code, 1)
                self.assertNotIn("body", json.loads(out))

    def test_historical_failure_and_mixed_verification(self):
        failed = AcquisitionResult(URL, START, error=AcquisitionError("dns_error", "destination"))
        item = publish(self.root, failed)
        self.assertEqual(self.offline("show", item)[0], 0)
        bad = publish(self.root)
        (self.root / bad / "manifest.json").write_bytes(b"corrupt")
        (self.root / ".pending-fixture").mkdir(mode=0o700)
        code, stdout, _ = self.offline("verify", "--format", "json")
        self.assertEqual(code, 3)
        rows = {row["evidence_id"]: row for row in json.loads(stdout)}
        self.assertEqual(rows[item]["status"], "valid")
        self.assertEqual(rows[bad]["errors"][0]["code"], "evidence_changed")
        self.assertEqual(rows[None]["errors"][0]["code"], "evidence_unfinished")
        code, stdout, _ = self.offline("list", "--format", "json")
        self.assertEqual(code, 3)
        self.assertEqual(len(json.loads(stdout)), 2)

    def test_option_errors_preflight_and_storage_failure(self):
        acquire = Mock(return_value=result())
        self.assertEqual(command(["fetch", URL, "--max-save-bytes", "9"], acquire=acquire)[0], 2)
        self.assertEqual(self.fetch(URL, "--max-save-bytes", "-1", acquire=acquire)[0], 2)
        self.assertEqual(self.fetch(URL, "--max-save-bytes", "0", acquire=acquire)[0], 1)
        unsafe = self.root / "unsafe"
        unsafe.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(command(["fetch", URL, "--save", str(unsafe)], acquire=acquire)[0], 1)
        acquire.assert_not_called()
        with patch("soral.evidence_store.write_file", side_effect=OSError(errno.ENOSPC, "test-secret")):
            code, stdout, stderr = self.fetch(URL, "--format", "json", acquire=acquire)
        self.assertEqual(code, 1)
        data = json.loads(stdout)
        self.assertEqual(data["outcome"], "complete")
        self.assertEqual(data["evidence"]["error"]["code"], "storage_full")
        self.assertNotIn("test-secret", stdout + stderr)

    def test_batch_completion_order_duplicates_and_effective_outcomes(self):
        other = URL.replace("example.invalid", "second.invalid")
        first_waits = Event()
        finished_second = Event()
        launched = Barrier(2)
        calls = []

        def acquire(request):
            calls.append(request.original_url)
            if len(calls) <= 2:
                launched.wait(5)
            if request.original_url == other:
                first_waits.wait(5)
                return replace(result(), original_url=other)
            finished_second.set()
            return result()

        save = EvidenceWriter.save

        def store(writer, request, *args):
            if request.original_url == other:
                raise EvidenceError("storage_write")
            data = save(writer, request, *args)
            first_waits.set()
            return data

        with patch.object(EvidenceWriter, "save", store):
            code, stdout, _ = self.fetch(other, URL, URL, "--concurrency", "2", "--format", "jsonl",
                                         acquire=acquire)
        self.assertEqual(code, 3)
        items = [json.loads(line) for line in stdout.splitlines()]
        self.assertEqual(len(items), 3)
        self.assertTrue(finished_second.is_set())
        self.assertEqual(items[0]["evidence"]["status"], "saved")
        saved = [item["evidence"] for item in items if item["evidence"]["status"] == "saved"]
        self.assertEqual(len({item["id"] for item in saved}), 2)
        self.assertEqual(len({item["run_id"] for item in saved}), 1)
        with EvidenceReader.open(self.root) as reader:
            entries = []
            for receipt in saved:
                with reader.record(receipt["id"]) as row:
                    entries.append((row.manifest["input_index"], row.manifest["completion_index"]))
        self.assertEqual({index for index, _ in entries}, {1, 2})
        self.assertEqual(entries[0], (1, 0))

    def test_budget_exact_under_over_and_active_drain(self):
        with patch("soral.evidence.datetime", self.fixed_date):
            _, stdout, _ = self.fetch(URL, "--format", "json")
            item = json.loads(stdout)["evidence"]["id"]
            exact = self.record_size(item)
            for delta, code in ((-1, 1), (0, 0), (1, 0)):
                self.assertEqual(self.fetch(URL, "--max-save-bytes", str(exact + delta), "--format", "json")[0],
                                 code)
            self.assertEqual(DEFAULT_BUDGET, 1073741824)
            active = Barrier(2)
            release = Event()
            started = []
            trigger = "https://example.invalid/large"
            small = "https://example.invalid/small"
            prefetched = "https://example.invalid/never"

            def acquire(request):
                started.append(request.original_url)
                active.wait(5)
                if request.original_url == trigger:
                    return result(BODY * CHUNK)
                if not release.wait(5):
                    raise TimeoutError("active acquisition was not drained")
                return result()

            save = EvidenceWriter.save

            def after_save(writer, request, *args):
                try:
                    return save(writer, request, *args)
                finally:
                    if request.original_url == trigger:
                        release.set()

            with patch.object(EvidenceWriter, "save", after_save):
                code, stdout, stderr = self.fetch(trigger, small, prefetched, "--concurrency", "2",
                                                  "--max-save-bytes", str(exact * 2), "--format", "json",
                                                  acquire=acquire)
        self.assertEqual(code, 3, stderr)
        self.assertEqual(set(started), {trigger, small})
        first, second = json.loads(stdout)
        self.assertEqual(first["evidence"]["error"]["code"], "storage_limit")
        self.assertEqual(second["evidence"]["status"], "saved")
        self.assertIn("Scheduling stopped", stderr)
        self.assertTrue((self.root / item).exists())

    def test_malformed_detected_input_takes_precedence_after_budget_stop(self):
        with patch("soral.evidence.datetime", self.fixed_date):
            target_file = self.root / "targets"
            target_file.write_text(URL + "\ninvalid\n")
            _, stdout, _ = self.fetch(URL, "--format", "json")
            budget = self.record_size(json.loads(stdout)["evidence"]["id"])
            from soral import fetch_cli
            validated = Event()
            validate = fetch_cli._validate_url

            def record_validation(url):
                try:
                    return validate(url)
                finally:
                    if url == "invalid":
                        validated.set()

            def acquire(_):
                if not validated.wait(5):
                    raise TimeoutError("input producer did not detect malformed input")
                return result()

            with patch.object(fetch_cli, "_validate_url", side_effect=record_validation):
                code, stdout, stderr = self.fetch("--input", str(target_file), "--max-save-bytes",
                                                  str(budget), "--format", "json", acquire=acquire)
        self.assertEqual(code, 2, stderr)
        self.assertEqual(json.loads(stdout)[0]["evidence"]["status"], "saved")
