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
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch

from soral.acquisition import AcquisitionError, AcquisitionResult, HeaderBlock, ObservedExchange, Redirect
from soral.batch import run_batch
from soral.cli import main
from soral.evidence import CHUNK, DEFAULT_BUDGET, EvidenceError
from soral.evidence_reader import EvidenceReader, EvidenceRecord, VerifiedBody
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

    def fetch(self, *args, acquire=lambda request: result(url=request.original_url), stdin=""):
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

                def mutate(*args, **kwargs):
                    verify(*args, **kwargs)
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

    def test_published_and_nested_targets_fail_preflight_without_changes(self):
        item = publish(self.root)
        record = self.root / item
        acquire = Mock()
        for dest in (record, record / "bodies", record / "bodies" / "new"):
            with self.subTest(dest=dest):
                code, stdout, stderr = command(["fetch", URL, "--save", str(dest)], acquire=acquire)
                self.assertEqual((code, stdout), (1, ""))
                self.assertIn("unsafe", stderr)
                self.assertEqual(self.offline("verify", item)[0], 0)
        acquire.assert_not_called()
        self.assertFalse((record / "bodies" / "new").exists())

    def test_show_budget_option_and_selected_exchange_in_all_formats(self):
        destination = "https://second.invalid/"
        initial = result(b"go", status=302).response
        initial = replace(initial, header_blocks=(HeaderBlock(302, (("Location", destination),), "final"),))
        final = result(b"x" * (CHUNK + 1), url=destination, status=404).response
        value = replace(
            result(), response=final, selected_exchange_index=1,
            history=(ObservedExchange(0, initial, {}), ObservedExchange(1, final, {})),
            redirects=(Redirect(initial.requested_url, 302, destination, "followed", "automatic"),),
        )
        request = replace(REQUEST, settings=replace(REQUEST.settings, redirect_mode="follow"))
        item = publish(self.root, value, request=request)

        for fmt in ("text", "json", "jsonl"):
            code, stdout, stderr = self.offline("show", item, "--body", "--hop", "0", "--format", fmt)
            self.assertEqual((code, stderr), (0, ""))
            if fmt == "text":
                self.assertIn("HTTP status      302", stdout)
                self.assertIn("Retained bytes   2", stdout)
            else:
                data = json.loads(stdout)
                self.assertEqual(data["http_status"], data["response"]["status"])
                self.assertEqual(data["retained_bytes"], data["body"]["retained_bytes"])
                self.assertEqual(data["acquisition"]["selected_exchange_index"], 1)
                self.assertEqual(b64decode(data["body"]["data"]), b"go")

        code, stdout, _ = self.offline("show", item, "--body", "--max-read-bytes", str(CHUNK), "--format", "json")
        error = json.loads(stdout)
        self.assertEqual((code, error["error"]["code"]), (1, "snapshot_limit"))
        self.assertNotIn("body", error)
        self.assertEqual(self.offline("verify", item)[0], 0)
        code, stdout, _ = self.offline("show", item, "--body", "--max-read-bytes", str(CHUNK + 1), "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(len(b64decode(json.loads(stdout)["body"]["data"])), CHUNK + 1)
        self.assertEqual(self.offline("show", item, "--body", "--max-read-bytes", "-1")[0], 2)

    def test_snapshot_read_failure_keeps_one_structured_result(self):
        body = b"q" * (CHUNK * 2)
        item = publish(self.root, result(body))
        read = VerifiedBody.read
        for fmt in ("json", "jsonl"):
            for fail_read in (1, 2):
                calls = 0

                def fail(stream, size):
                    nonlocal calls
                    calls += 1
                    if calls == fail_read:
                        raise OSError(errno.EIO, "simulated-private-path")
                    return read(stream, size)

                with self.subTest(fmt=fmt, fail_read=fail_read):
                    with patch.object(VerifiedBody, "read", fail):
                        code, stdout, stderr = self.offline("show", item, "--body", "--format", fmt)
                    self.assertEqual(code, 1)
                    self.assertEqual(len(stdout.splitlines()), 1)
                    data = json.loads(stdout)
                    self.assertEqual(data["status"], "invalid")
                    self.assertEqual(data["error"]["code"], "evidence_unreadable")
                    self.assertNotIn("simulated-private-path", stdout + stderr)
                    if fail_read == 1:
                        self.assertNotIn("body", data)
                    else:
                        self.assertFalse(data["body"]["delivery_complete"])
                        delivered = data["body"]["delivered_bytes"]
                        self.assertEqual(b64decode(data["body"]["data"], validate=True), body[:delivered])

    def test_snapshot_cleanup_failure_does_not_append_a_structured_result(self):
        body = b"q" * (CHUNK + 1)
        item = publish(self.root, result(body))

        class FailedClose:
            def __init__(self, **kwargs):
                self.stream = TemporaryFile(**kwargs)

            def __getattr__(self, name):
                return getattr(self.stream, name)

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.stream.close()
                raise OSError(errno.EIO, "simulated-private-path")

        for fmt in ("json", "jsonl"):
            with self.subTest(fmt=fmt):
                with patch("soral.evidence_reader.TemporaryFile", side_effect=FailedClose):
                    code, stdout, stderr = self.offline("show", item, "--body", "--format", fmt)
                self.assertEqual(code, 1)
                self.assertEqual(len(stdout.splitlines()), 1)
                self.assertEqual(b64decode(json.loads(stdout)["body"]["data"], validate=True), body)
                self.assertIn("Evidence could not be read", stderr)
                self.assertNotIn("simulated-private-path", stdout + stderr)

    def test_late_input_error_does_not_override_budget_stop(self):
        launched = Barrier(3)
        release_input = Event()
        producer_done = Event()
        started = []
        emitted = []

        def requests():
            yield REQUEST
            yield replace(REQUEST, original_url="https://active.invalid/")
            launched.wait(5)
            if not release_input.wait(5):
                raise TimeoutError("budget stop did not release input")
            raise ValueError("late malformed input")

        def acquire(request):
            started.append(request.original_url)
            launched.wait(5)
            if request is not REQUEST and not producer_done.wait(5):
                raise TimeoutError("input producer did not finish")
            return result(url=request.original_url)

        def process(request, _, acquired, stop):
            if request is REQUEST:
                stop()
                release_input.set()
            emitted.append(acquired.original_url)
            return 1 if request is REQUEST else 0

        with patch("soral.batch.Event", side_effect=[Event(), producer_done, Event()]):
            outcome = run_batch(requests(), acquire, self.fail, lambda: None, 2, Event(), process=process)
        self.assertEqual(outcome, 3)
        self.assertCountEqual(started, [URL, "https://active.invalid/"])
        self.assertEqual(emitted, [URL, "https://active.invalid/"])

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
                return result(url=other)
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
                    return result(BODY * CHUNK, url=request.original_url)
                if not release.wait(5):
                    raise TimeoutError("active acquisition was not drained")
                return result(url=request.original_url)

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
            producer_done = Event()

            def acquire(_):
                if not producer_done.wait(5):
                    raise TimeoutError("input producer did not finish after malformed input")
                return result()

            with patch("soral.batch.Event", side_effect=[Event(), producer_done, Event()]):
                code, stdout, stderr = self.fetch("--input", str(target_file), "--max-save-bytes",
                                                  str(budget), "--format", "json", acquire=acquire)
        self.assertEqual(code, 2, stderr)
        self.assertEqual(json.loads(stdout)[0]["evidence"]["status"], "saved")
