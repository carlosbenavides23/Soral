"""Evidence through the normal CLI and native adapter in a loopback namespace."""
import json
import os
from pathlib import Path
import select
import shutil
import signal
import socket
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from soral.acquisition import AcquisitionError, AcquisitionRequest, AcquisitionSettings
from soral.evidence_reader import EvidenceReader
from soral.evidence_store import EvidenceWriter
from soral.fetch import fetch
from test_evidence_store import rewrite
from test_transport import BODY, COMPRESSED, serving


@unittest.skipUnless(os.environ.get("SORAL_LOOPBACK_TESTS") == "1", "requires loopback-only network namespace")
class NativeEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if {name for _, name in socket.if_nameindex()} != {"lo"}:
            raise RuntimeError("Refusing native tests outside a loopback-only network namespace")

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = str(Path(work.name) / "evidence")
        self.env = dict(os.environ, SORAL_CONFIG_HOME=work.name)

    def command(self, *args):
        return [sys.executable, "-m", "soral", "fetch", *args, "--save", self.root, "--allow-private"]

    def capture(self, url, *args, code=0):
        proc = subprocess.run(self.command(url, *args, "--format", "json"), env=self.env,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=8)
        self.assertEqual(proc.returncode, code, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["evidence"]["status"], "saved")
        return data["evidence"]["id"]

    def verify_edit(self, evidence_id, edit, *, valid=False):
        # Exercise actual offline verification with a matching manifest digest.
        with TemporaryDirectory() as root:
            record = Path(root) / evidence_id
            shutil.copytree(Path(self.root) / evidence_id, record)
            rewrite(record, edit)
            self.verify_record(evidence_id, root=root, valid=valid)

    def verify_record(self, evidence_id, *, root=None, valid=True):
        proc = subprocess.run([sys.executable, "-m", "soral", "evidence", "verify",
                               root or self.root, evidence_id, "--format", "json"], env=self.env,
                              capture_output=True, text=True, timeout=8)
        self.assertEqual(proc.returncode, int(not valid), proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        if valid:
            self.assertEqual(report["status"], "valid")
        else:
            self.assertEqual(report["errors"][0]["code"], "invalid_manifest")
        return report

    def tls_fixture(self):
        cert, key = (Path(self.env["SORAL_CONFIG_HOME"]) / name for name in ("cert.pem", "key.pem"))
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
            "-keyout", str(key), "-out", str(cert),
        ], check=True, capture_output=True)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        return cert, tls

    def test_native_trusted_tls_before_request_and_after_request(self):
        import pycurl

        cert, tls = self.tls_fixture()
        native_curl = pycurl.Curl
        cancel = Event()
        cancel_before_request = Event()

        class FixtureCurl:
            def __enter__(self):
                self.client = native_curl()
                self.client.setopt(pycurl.CAINFO, str(cert))
                return self

            def __exit__(self, *_):
                self.client.close()

            def __getattr__(self, name):
                return getattr(self.client, name)

            def setopt(self, option, value):
                if option == pycurl.PREREQFUNCTION and cancel_before_request.is_set():
                    # Signal cancellation at the real callback. The production callback
                    # and adapter still decide when to abort and what to record.
                    def stop_before_request(*args):
                        cancel.set()
                        return value(*args)
                    self.client.setopt(option, stop_before_request)
                else:
                    self.client.setopt(option, value)

        with serving(tls=tls) as secure, serving() as plain:
            base = f"https://127.0.0.1:{secure.server_port}"
            secure.foreign = f"http://127.0.0.1:{plain.server_port}/cut"
            report_server_error = secure.handle_error

            def handle_fixture_error(request, address):
                # The cancelled TLS socket can reset while the fixture waits for HTTP.
                if not isinstance(sys.exc_info()[1], ConnectionResetError):
                    report_server_error(request, address)

            secure.handle_error = handle_fixture_error

            def acquire(path):
                cancel.clear()
                request = AcquisitionRequest(base + path, "GET", "soral-test", (),
                                             AcquisitionSettings(allow_private=True, redirect_mode="follow"))
                with patch.object(pycurl, "Curl", FixtureCurl):
                    result = fetch(request, confirm=lambda _: True, on_start=lambda: None,
                                   cancel=cancel, capture_history=True)
                with EvidenceWriter.open(self.root) as writer:
                    item = writer.save(request, result)["id"]
                return result, item

            cancel_before_request.set()
            cancelled, item = acquire("/body")
            exchange = cancelled.history[0].exchange
            self.assertEqual((cancelled.error.code, cancelled.error.phase), ("cancelled", "connect"))
            self.assertEqual(exchange.tls.verification, "verified")
            self.assertGreater(exchange.timings.tls_ms, 0)
            self.assertIsNone(exchange.sent_headers)
            self.assertIsNone(exchange.method)
            self.assertEqual(secure.seen, [])
            self.assertEqual(self.verify_record(item)["artifacts_checked"], 0)
            with EvidenceReader.open(self.root) as reader, reader.record(item) as stored:
                self.assertEqual(stored.exchange()["tls"]["verification"], "verified")
                self.assertEqual(stored.exchange()["timings"]["tls_ms"], exchange.timings.tls_ms)

            cancel_before_request.clear()
            for path in ("/body", "/cut", "/foreign"):
                with self.subTest(path=path):
                    result, item = acquire(path)
                    self.assertEqual(result.history[0].exchange.tls.verification, "verified")
                    if path == "/body":
                        self.assertIsNone(result.error)
                    else:
                        self.assertEqual(result.error.code, "premature_close")
                        self.assertEqual(result.error.hop_index, int(path == "/foreign"))
                    self.assertGreater(self.verify_record(item)["artifacts_checked"], 0)

        with socket.socket() as refused:
            refused.bind(("127.0.0.1", 0))
            item = self.capture(f"https://127.0.0.1:{refused.getsockname()[1]}/", code=1)
            with EvidenceReader.open(self.root) as reader, reader.record(item) as record:
                self.assertEqual(record.manifest["acquisition"]["error"]["code"], "connection_error")
                self.assertIsNone(record.exchange()["tls"]["verification"])
                self.assertIsNone(record.exchange()["timings"]["tls_ms"])
            self.verify_record(item)

        with socket.create_server(("127.0.0.1", 0)) as idle:
            item = self.capture(f"https://127.0.0.1:{idle.getsockname()[1]}/",
                                "--connect-timeout", "0.15", code=1)
            with EvidenceReader.open(self.root) as reader, reader.record(item) as record:
                error = record.manifest["acquisition"]["error"]
                self.assertEqual((error["code"], error["phase"]), ("timeout", "tls"))
                self.assertIsNone(record.exchange()["tls"]["verification"])
                self.assertIsNone(record.exchange()["timings"]["tls_ms"])
            self.verify_record(item)

    def test_terminal_error_and_tls_consistency(self):
        _, tls = self.tls_fixture()
        with serving() as origin, serving(tls=tls) as target:
            url = f"http://127.0.0.1:{origin.server_port}/foreign"
            origin.foreign = f"https://127.0.0.1:{target.server_port}/body"
            failed = self.capture(url, "--follow", code=3)
            self.assertEqual(target.seen, [])
            complete = self.capture(url, "--follow", "--insecure")
            target.foreign = f"http://127.0.0.1:{origin.server_port}/cut"
            early_tls = self.capture(f"https://127.0.0.1:{target.server_port}/foreign",
                                     "--follow", "--insecure", code=3)
            late_failure = self.capture(f"https://127.0.0.1:{target.server_port}/cut", "--insecure", code=3)
            with EvidenceReader.open(self.root) as reader:
                for item, verification, selected in ((failed, "failed", 0), (complete, "disabled", 1)):
                    with reader.record(item) as record:
                        self.assertEqual(record.manifest["exchanges"][1]["tls"]["verification"], verification)
                        self.assertEqual(record.manifest["acquisition"]["selected_exchange_index"], selected)
                        self.assertEqual(len(list(record.verify_artifacts())), selected + 1)
                for item, secure_hop in ((early_tls, 0), (late_failure, 0)):
                    with reader.record(item) as record:
                        self.assertEqual(record.manifest["acquisition"]["error"]["code"], "premature_close")
                        self.assertEqual(record.exchange(secure_hop)["tls"]["verification"], "disabled")
                        self.assertGreater(len(list(record.verify_artifacts())), 0)

        def destination_rejected(data):
            data["request"]["settings"]["allow_private"] = False
            data["acquisition"].update(outcome="failed", error={
                "code": "private_destination", "phase": "destination", "hop_index": 1,
                "message": "Private or local destination blocked. Use --allow-private to permit it explicitly.",
            })

        for item, edit in (
            (complete, destination_rejected),
            (complete, lambda d: d["exchanges"][1]["tls"].update(verification="failed")),
            (failed, lambda d: d["acquisition"]["error"].update(phase="transfer")),
            (failed, lambda d: d["acquisition"]["error"].update(hop_index=0)),
            (failed, lambda d: d["exchanges"][1]["tls"].update(verification="verified")),
        ):
            with self.subTest(item=item, edit=edit):
                self.verify_edit(item, edit)

        def update_observation(data, section, name, value, *, hop=1):
            data["exchanges"][hop][section][name] = value
            path = f"/exchanges/{hop}/{section}/{name}"
            if value is None:
                data["missing"][path] = "unavailable"
            else:
                data["missing"].pop(path, None)

        # Rehash each edited native record and check the normal offline verifier.
        # A fingerprint can survive a failed handshake. A protocol or cipher
        # alone cannot substantiate a pre-request completion claim.
        for code, phase, state, elapsed, fingerprint, cipher, verify_tls, valid in (
            ("dns_error", "destination", None, None, None, None, True, True),
            ("dns_error", "destination", "verified", 2, None, None, True, False),
            ("dns_error", "destination", None, None, ["a" * 64], None, True, False),
            ("tls_error", "tls", None, None, ["a" * 64], None, True, True),
            ("tls_error", "tls", "verified", 2, None, None, True, False),
            ("tls_verification", "tls", "failed", None, ["a" * 64], None, True, True),
            ("tls_verification", "tls", "failed", 2, None, None, True, False),
            ("tls_verification", "tls", "failed", None, None, None, False, False),
            ("connection_error", "connect", "disabled", None, None, None, False, False),
            ("connection_error", "connect", "disabled", 2, None, None, False, True),
            ("connection_error", "connect", "disabled", 2, None, None, True, False),
            ("timeout", "connect", "verified", 2, None, None, True, True),
            ("timeout", "tls", "verified", 2, None, "fixture-cipher", True, True),
            ("timeout", "tls", "verified", 2, None, None, False, False),
            ("timeout", "tls", None, None, None, "fixture-cipher", True, False),
            ("timeout", "tls", "verified", 0, None, None, True, False),
            ("cancelled", "connect", None, None, ["a" * 64], None, True, True),
        ):
            def edit(data):
                error = AcquisitionError(code, phase, 1)
                data["acquisition"]["error"].update(code=code, phase=phase, message=error.message)
                data["request"]["settings"]["verify_tls"] = verify_tls
                update_observation(data, "tls", "verification", state)
                update_observation(data, "tls", "certificate_sha256", fingerprint)
                update_observation(data, "tls", "cipher", cipher)
                update_observation(data, "timings", "tls_ms", elapsed)
                if phase == "destination":
                    update_observation(data, "timings", "connect_ms", None)

            with self.subTest(code=code, phase=phase, state=state, elapsed=elapsed, valid=valid):
                self.verify_edit(failed, edit, valid=valid)

        def missing_optional_tls(data, hop):
            update_observation(data, "timings", "tls_ms", None, hop=hop)
            update_observation(data, "tls", "certificate_sha256", None, hop=hop)

        self.verify_edit(complete, lambda d: missing_optional_tls(d, 1), valid=True)
        self.verify_edit(late_failure, lambda d: missing_optional_tls(d, 0), valid=True)
        self.verify_edit(early_tls, lambda d: update_observation(d, "timings", "tls_ms", 2))

    def test_three_exchange_history_provenance_and_blocked_destination(self):
        with serving() as origin, serving() as receiver:
            base = f"http://127.0.0.1:{origin.server_port}"
            origin.foreign = f"http://127.0.0.1:{receiver.server_port}/start"
            item = self.capture(base + "/foreign", "--follow", "--header", "X-Key: fixture-private")
            with EvidenceReader.open(self.root) as reader, reader.record(item) as record:
                manifest = record.manifest
                self.assertEqual(manifest["producer"]["http_versions"], ["1.1"])
                self.assertIsNotNone(manifest["producer"]["libcurl"])
                self.assertEqual([v["status"] for v in manifest["exchanges"]], [302, 302, 404])
                self.assertEqual(manifest["acquisition"]["selected_exchange_index"], 2)
                self.assertEqual([v["next_exchange_index"] for v in manifest["redirects"]], [1, 2])
                self.assertEqual(manifest["request"]["headers"], [["X-Key", "fixture-private"]])
                self.assertIn(["X-Key", "fixture-private"], manifest["exchanges"][0]["sent_headers"])
                self.assertNotIn(["X-Key", "fixture-private"], manifest["exchanges"][1]["sent_headers"])
                for hop, expected in enumerate((b"go", b"go", BODY)):
                    with record.verified_body(hop) as stream:
                        self.assertEqual(stream.read(), expected)
            declined = self.capture(base + "/foreign")
            limited = self.capture(base + "/foreign", "--follow", "--max-redirects", "0", code=1)
            origin.foreign = f"http://user@127.0.0.1:{receiver.server_port}/body"
            blocked = self.capture(base + "/foreign", "--follow", code=1)
            self.assertEqual(receiver.connections, 2)
            for evidence_id, decision in ((declined, "not_followed"), (limited, "limit"), (blocked, "blocked")):
                with EvidenceReader.open(self.root) as reader, reader.record(evidence_id) as record:
                    self.assertEqual(record.manifest["redirects"][0]["decision"], decision)
                    self.assertIsNone(record.manifest["redirects"][0]["next_exchange_index"])
                    self.assertEqual(len(record.manifest["exchanges"]), 1)
                    self.assertEqual(list(record.verify_artifacts()), ["000000.bin"])

    def test_decoded_prefix_trailers_and_empty_head(self):
        with serving() as origin:
            base = f"http://127.0.0.1:{origin.server_port}"
            for path, extra, expected, transferred, code in (
                ("/gzip", [], BODY, len(COMPRESSED), 0),
                ("/gzip", ["--max-body-size", "31"], BODY[:31], None, 3),
                ("/cut", [], BODY[:13], None, 3),
                ("/chunked", [], b"abc", 3, 0),
                ("/body", ["--method", "HEAD"], b"", 0, 0),
            ):
                with self.subTest(path=path, extra=extra):
                    item = self.capture(base + path, *extra, code=code)
                    with EvidenceReader.open(self.root) as reader, reader.record(item) as record:
                        exchange = record.exchange()
                        self.assertEqual(exchange["transferred_bytes"], transferred)
                        self.assertEqual(exchange["complete"], code == 0)
                        with record.verified_body() as stream:
                            self.assertEqual(stream.read(), expected)
                        if path == "/chunked":
                            self.assertEqual([block["kind"] for block in exchange["header_blocks"]],
                                             ["interim", "final", "trailer"])

    def test_header_history_and_cutoff_accounting_consistency(self):
        with serving() as origin:
            base = f"http://127.0.0.1:{origin.server_port}"
            complete = self.capture(base + "/start", "--follow")
            partial = self.capture(base + "/cut", code=3)
            cutoff = self.capture(base + "/start", "--follow", "--max-body-size", "2", code=3)
            chunked = self.capture(base + "/chunked")
            with EvidenceReader.open(self.root) as reader, reader.record(chunked) as record:
                header_budget = record.exchange()["header_bytes_encountered"] - 1
            header_cutoff = self.capture(base + "/chunked", "--max-header-size", str(header_budget), code=3)
        with EvidenceReader.open(self.root) as reader, reader.record(cutoff) as record:
            self.assertEqual(record.manifest["acquisition"]["error"]["code"], "body_limit")
            self.assertEqual(record.exchange()["retained_bytes"], 0)
            self.assertGreater(record.exchange()["decoded_bytes"], 0)
        with EvidenceReader.open(self.root) as reader, reader.record(header_cutoff) as record:
            self.assertEqual(record.manifest["acquisition"]["error"]["code"], "header_limit")
            self.assertEqual(record.exchange()["retained_bytes"], 3)
            self.assertGreater(record.exchange()["header_bytes_encountered"], header_budget)

        for item, edit in (
            (complete, lambda d: d["redirects"][0].update(status=302.0)),
            (complete, lambda d: d["exchanges"][1].update(
                header_bytes_encountered=0, header_bytes_retained=0)),
            (complete, lambda d: d["exchanges"][1]["header_blocks"].insert(
                0, {"status": 403, "headers": [], "kind": "final"})),
            (complete, lambda d: d["exchanges"][1]["header_blocks"].insert(
                0, {"status": 99, "headers": [], "kind": "interim"})),
            (partial, lambda d: d["exchanges"][0].update(decoded_bytes=14)),
            (cutoff, lambda d: d["request"]["settings"].update(max_body_size=3)),
            (header_cutoff, lambda d: d["request"]["settings"].update(max_header_size=header_budget + 1)),
        ):
            with self.subTest(item=item, edit=edit):
                self.verify_edit(item, edit)

        def missing_header_counts(data, budget_offset=None):
            minimum = 0
            for hop, exchange in enumerate(data["exchanges"]):
                for name in ("header_bytes_encountered", "header_bytes_retained"):
                    exchange[name] = None
                    data["missing"][f"/exchanges/{hop}/{name}"] = "unavailable"
                for block in exchange["header_blocks"]:
                    if block["status"] is not None:
                        minimum += len(f"HTTP/1.1 {block['status']:03d}")
                    minimum += sum(len(f"{name}:{value}") for name, value in block["headers"])
            data["request"]["settings"]["max_header_size"] = 0 if budget_offset is None else minimum + budget_offset

        self.verify_edit(complete, lambda d: missing_header_counts(d, -1))
        self.verify_edit(complete, lambda d: missing_header_counts(d, 0), valid=True)
        self.verify_edit(chunked, missing_header_counts)

    def test_connection_refusal_preserves_history_and_batch_continues(self):
        with serving() as origin, socket.socket() as unopened:
            unopened.bind(("127.0.0.1", 0))
            refused = f"http://127.0.0.1:{unopened.getsockname()[1]}/refused"
            base = f"http://127.0.0.1:{origin.server_port}"
            origin.foreign = refused
            direct = self.capture(refused, code=1)
            redirected = self.capture(base + "/foreign", "--follow", code=3)
            with EvidenceReader.open(self.root) as reader:
                with reader.record(direct) as record:
                    self.assertEqual(record.manifest["acquisition"]["error"]["code"], "connection_error")
                    self.assertEqual(record.manifest["acquisition"]["outcome"], "failed")
                with reader.record(redirected) as record, record.verified_body() as body:
                    self.assertEqual(record.exchange()["status"], 302)
                    self.assertEqual(body.read(), b"go")
                    self.assertEqual(record.manifest["redirects"][0]["next_exchange_index"], 1)
                    self.assertEqual(record.manifest["acquisition"]["error"]["hop_index"], 1)

            first, last = base + "/fast", base + "/last"
            for save in (True, False):
                options = ["--allow-private", "--concurrency", "1", "--format", "json"]
                if save:
                    options += ["--save", self.root]
                args = [sys.executable, "-m", "soral", "fetch", first, refused, last, *options]
                proc = subprocess.run(args, env=self.env, capture_output=True, text=True, timeout=8)
                self.assertEqual(proc.returncode, 3, proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)
                rows = json.loads(proc.stdout)
                self.assertEqual([r["outcome"] for r in rows], ["complete", "failed", "complete"])
                self.assertEqual(rows[1]["error"]["code"], "connection_error")
                if save:
                    self.assertTrue(all(row["evidence"]["status"] == "saved" for row in rows))
                else:
                    self.assertTrue(all("evidence" not in row for row in rows))
            self.assertEqual(sum(entry[0] == "/last" for entry in origin.seen), 2)

    def test_rejected_status_line_remains_an_observation(self):
        with serving() as origin:
            base = f"http://127.0.0.1:{origin.server_port}"
            for status in (0, 99):
                with self.subTest(status=status):
                    item = self.capture(f"{base}/status-{status:03d}", code=3)
                    with EvidenceReader.open(self.root) as reader, reader.record(item) as record:
                        self.assertEqual(record.manifest["acquisition"]["error"]["code"], "invalid_response")
                        exchange = record.exchange()
                        self.assertIsNone(exchange["status"])
                        self.assertEqual(exchange["header_blocks"][0]["status"], status)
                        self.assertFalse(exchange["complete"])
                        self.assertEqual(list(record.verify_artifacts()), [])

    def test_storage_warning_is_independent_of_request_notice(self):
        conf = Path(self.env["SORAL_CONFIG_HOME"]) / "soral"
        conf.mkdir()
        (conf / "config.toml").write_text("warning = false\n")
        with serving() as origin:
            base = f"http://127.0.0.1:{origin.server_port}"
            proc = subprocess.run(self.command(base + "/fast", base + "/body", "--format", "jsonl"),
                                  env=self.env, capture_output=True, text=True, timeout=8)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stderr.count("unredacted metadata"), 1)
            self.assertNotIn("servers may log", proc.stderr)
            self.assertEqual(len(proc.stdout.splitlines()), 2)

    def test_ctrl_c_saves_available_results(self):
        with serving() as origin:
            base = f"http://127.0.0.1:{origin.server_port}"
            cmd = self.command(base + "/fast", base + "/batch-hold", base + "/never",
                               "--concurrency", "1", "--format", "json")
            with subprocess.Popen(cmd, env=self.env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
                try:
                    self.assertTrue(origin.partial_sent.wait(5))
                    self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
                    proc.send_signal(signal.SIGINT)
                    stdout, stderr = proc.communicate(timeout=5)
                finally:
                    if proc.poll() is None:
                        proc.kill()
            self.assertEqual(proc.returncode, 130, stderr)
            receipts = json.loads(stdout)
            self.assertEqual([entry[0] for entry in origin.seen], ["/fast", "/batch-hold"])
            self.assertEqual([item["outcome"] for item in receipts], ["complete", "partial"])
            self.assertEqual(receipts[1]["error"]["code"], "cancelled")
            with EvidenceReader.open(self.root) as reader:
                for receipt, expected in zip(receipts, (BODY, BODY[:13])):
                    with reader.record(receipt["evidence"]["id"]) as record, record.verified_body() as stream:
                        self.assertEqual(stream.read(), expected)

    def test_jsonl_before_eof_and_budget_stops_waiting_for_stalled_stdin(self):
        for budget, expected_code in ((None, 130), ("1", 1)):
            with self.subTest(budget=budget), serving() as origin:
                base = f"http://127.0.0.1:{origin.server_port}"
                options = [] if budget is None else ["--max-save-bytes", budget]
                cmd = self.command("--input", "-", "--format", "jsonl", *options)
                with subprocess.Popen(cmd, env=self.env, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
                    try:
                        proc.stdin.write(base + "/fast\n")
                        proc.stdin.flush()
                        self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
                        data = json.loads(proc.stdout.readline())
                        if budget is None:
                            self.assertEqual(data["evidence"]["status"], "saved")
                            item = data["evidence"]["id"]
                            with EvidenceReader.open(self.root) as reader, reader.record(item) as record:
                                self.assertEqual(list(record.verify_artifacts()), ["000000.bin"])
                            proc.send_signal(signal.SIGINT)
                        else:
                            self.assertEqual(data["evidence"]["error"]["code"], "storage_limit")
                        self.assertEqual(proc.wait(timeout=5), expected_code)
                        self.assertEqual(proc.stdout.read(), "")
                        stderr = proc.stderr.read()
                        self.assertEqual(stderr.count("unredacted metadata"), 1)
                        self.assertNotIn("Traceback", stderr)
                    finally:
                        if proc.poll() is None:
                            proc.kill()
