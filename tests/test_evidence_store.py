"""D-018 codec, publication, filesystem and verified-consumption tests."""
from dataclasses import replace
from datetime import datetime, timezone
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from soral.acquisition import (
    AcquisitionError, AcquisitionRequest, AcquisitionResult, AcquisitionSettings,
    Exchange, HeaderBlock, ObservedExchange, Redirect, Timings, TLSInfo, TransportProvenance,
)
from soral.destination import parse_destination
from soral.evidence import CHUNK, MAX_MANIFEST, EvidenceError, decode_manifest, encode_manifest
from soral.evidence_fs import write_all, write_file
from soral.evidence_reader import EvidenceReader, EvidenceRecord
from soral.evidence_store import EvidenceWriter

URL = "https://example.invalid/token/path-secret?query-secret#fragment-secret"
START = datetime(2026, 12, 12, 14, 5, 13, tzinfo=timezone.utc)
BODY = b"secret\x00\xff\r\n\x1b\rdata"
REQUEST = AcquisitionRequest(URL, "GET", "Fixture", (("Authorization", "request-secret"),),
                             AcquisitionSettings())
PRODUCER = TransportProvenance("7.49.1", "8.24.0", "test", ("1.1",))


def result(body=BODY, *, complete=True, error=None, method="GET", status=200, url=URL):
    requested = parse_destination(url).url
    decoded = None if body is None else len(body)
    if error is not None and error.code == "body_limit":
        decoded += 1  # The last callback delivered more than the remaining budget.
    exchange = Exchange(
        requested, requested, method, (("Cookie", "sent-secret"),), "192.0.2.10", "1.1", status,
        (HeaderBlock(103, (("Link", "/preload"),), "interim"),
         HeaderBlock(status, (("Set-Cookie", "id=one"), ("Set-Cookie", "id=two")), "final"),
         HeaderBlock(None, (("X-Trailer", "value"),), "trailer")),
        body, complete, decoded if complete else None, decoded,
        160, 160, TLSInfo("verified", certificate_sha256=("a" * 64,)), Timings(1.1, 2.2, 3.3, 4.4),
    )
    missing = {"/response/tls/protocol": "unsupported", "/response/tls/cipher": "unsupported"}
    return AcquisitionResult(url, START, 6.2, exchange, error=error, missing=missing,
                             history=(ObservedExchange(0, exchange, missing),),
                             selected_exchange_index=0, producer=PRODUCER)


def publish(root, value=None, *, request=REQUEST, **options):
    with EvidenceWriter.open(root, **options) as writer:
        return writer.save(request, result() if value is None else value)["id"]


def rewrite(folder, transform):
    path = folder / "manifest.json"
    data = json.loads(path.read_bytes())
    transform(data)
    raw = json.dumps(data).encode()
    path.write_bytes(raw)
    (folder / "manifest.sha256").write_text(sha256(raw).hexdigest() + "\n")


class EvidenceStoreTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)

    def rejects(self, code, operation):
        with self.assertRaises(EvidenceError) as caught:
            operation()
        self.assertEqual(caught.exception.code, code)

    def check(self, evidence_id, verify=True):
        with EvidenceReader.open(self.root) as reader, reader.record(evidence_id) as record:
            if verify:
                list(record.verify_artifacts())
            return record.manifest

    def test_versioned_contract_fixtures(self):
        fixtures = Path(__file__).with_name("fixtures")
        record = "3f0be580e1904e2c8d61f937ced335ce"
        valid = (fixtures / "http-evidence-v1-failed.json").read_bytes()
        self.assertEqual(decode_manifest(valid, record)["exchanges"], [])
        invalid = (fixtures / "http-evidence-v1-invalid.json").read_bytes()
        self.rejects("invalid_manifest", lambda: decode_manifest(invalid, record))

    def test_complete_empty_partial_absent_and_failed(self):
        for body, complete, error in (
            (BODY, True, None), (b"", True, None),
            (BODY[:3], False, AcquisitionError("body_limit", "body", 0)),
            (b"", False, AcquisitionError("body_limit", "body", 0)),
            (None, False, AcquisitionError("timeout", "transfer", 0)),
            (BODY[:5], False, AcquisitionError("premature_close", "body", 0)),
        ):
            with self.subTest(body=body, error=error):
                value = result(body, complete=complete, error=error,
                               method="HEAD" if complete and not body else "GET")
                request = replace(REQUEST, method=value.response.method)
                if error is not None and error.code == "body_limit":
                    request = replace(request, settings=replace(request.settings, max_body_size=len(body)))
                item = publish(self.root, value, request=request)
                manifest = self.check(item)
                self.assertEqual(manifest["acquisition"]["outcome"], value.outcome)
                self.assertEqual(manifest["exchanges"][0]["retained_bytes"], value.response.retained_bytes)
                self.assertEqual(manifest["exchanges"][0]["complete"], complete)
                self.assertEqual(manifest["missing"]["/exchanges/0/tls/protocol"], "unsupported")
                with EvidenceReader.open(self.root) as reader, reader.record(item) as record:
                    with record.verified_body() as stream:
                        self.assertEqual(None if stream is None else stream.read(), body)
        for code, phase in (("dns_error", "destination"), ("blocked_by_policy", "destination"),
                            ("transport_unavailable", "setup"), ("timeout", "connect")):
            failed = AcquisitionResult(URL, START, error=AcquisitionError(code, phase))
            manifest = self.check(publish(self.root, failed))
            self.assertEqual(manifest["exchanges"], [])
            self.assertEqual(manifest["acquisition"]["error"]["code"], code)

    def test_prior_selected_response_and_later_failed_exchange(self):
        first = result(body=b"go", status=302).response
        destination = "https://second.invalid/"
        first = replace(first, header_blocks=(HeaderBlock(302, (("Location", destination),), "final"),))
        second = Exchange(destination, tls=TLSInfo("failed"), timings=Timings(connect_ms=4))
        failed = replace(
            result(), response=first, error=AcquisitionError("tls_verification", "tls", 1),
            redirects=(Redirect(first.requested_url, 302, destination, "followed", "automatic"),),
            history=(ObservedExchange(0, first, {}),
                     ObservedExchange(1, second, {"/response/tls/cipher": "unsupported"})),
        )
        item = publish(self.root, failed, request=replace(REQUEST, settings=replace(REQUEST.settings, redirect_mode="follow")))
        manifest = self.check(item)
        self.assertEqual(manifest["acquisition"]["outcome"], "partial")
        self.assertEqual(manifest["acquisition"]["selected_exchange_index"], 0)
        self.assertEqual(manifest["redirects"][0]["next_exchange_index"], 1)
        self.assertEqual(manifest["exchanges"][1]["tls"]["verification"], "failed")
        self.assertEqual(manifest["missing"]["/exchanges/1/tls/cipher"], "unsupported")
        self.assertIsNone(manifest["exchanges"][1]["body"])

    def test_provenance_header_order_privacy_and_relocation(self):
        item = publish(self.root)
        manifest = self.check(item)
        exchange, = manifest["exchanges"]
        self.assertEqual(manifest["request"]["original_url"], URL)
        self.assertEqual(manifest["request"]["headers"], [["Authorization", "request-secret"]])
        self.assertEqual(manifest["request"]["settings"]["timeout"], REQUEST.settings.timeout)
        self.assertEqual(exchange["sent_headers"], [["Cookie", "sent-secret"]])
        self.assertEqual(exchange["header_blocks"][1]["headers"],
                         [["Set-Cookie", "id=one"], ["Set-Cookie", "id=two"]])
        self.assertEqual(exchange["header_blocks"][2]["headers"], [["X-Trailer", "value"]])
        self.assertEqual(exchange["transferred_bytes"], len(BODY))
        self.assertEqual(exchange["timings"]["tls_ms"], 2.2)
        self.assertEqual(manifest["producer"]["http_versions"], ["1.1"])
        folder = self.root / item
        for path in [folder, *folder.rglob("*")]:
            self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)
        with TemporaryDirectory() as other:
            shutil.move(folder, Path(other) / item)
            code = ("from soral.evidence_reader import EvidenceReader; import sys\n"
                    "with EvidenceReader.open(sys.argv[1]) as reader, reader.record(sys.argv[2]) as record:\n"
                    " assert list(record.verify_artifacts()) == ['000000.bin']")
            task = subprocess.run([sys.executable, "-c", code, other, item], capture_output=True, text=True)
            self.assertEqual(task.returncode, 0, task.stderr)

    def test_manifest_corruption_and_strict_codec(self):
        transformations = (
            ("unsupported_schema", lambda d: d.update(schema_version="2")),
            ("invalid_manifest", lambda d: d.update(input_index=True)),
            ("invalid_manifest", lambda d: d["acquisition"].update(selected_exchange_index=9)),
            ("invalid_manifest", lambda d: d["acquisition"].update(outcome="failed")),
            ("invalid_manifest", lambda d: d["exchanges"][0].update(retained_bytes=0)),
            ("invalid_manifest", lambda d: d["exchanges"][0]["body"].update(complete=False)),
            ("invalid_manifest", lambda d: d["exchanges"][0]["body"].update(path="../manifest.json")),
            ("invalid_manifest", lambda d: d["exchanges"][0]["body"].update(path="/etc/passwd")),
            ("invalid_manifest", lambda d: d["acquisition"].update(elapsed_ms=float("nan"))),
            ("manifest_limit", lambda d: d.update(extra=json.loads("[" * 25 + "0" + "]" * 25))),
        )
        for code, transform in transformations:
            with self.subTest(code=code, transform=transform):
                item = publish(self.root)
                rewrite(self.root / item, transform)
                self.rejects(code, lambda: self.check(item))
        item = publish(self.root)
        path = self.root / item / "manifest.json"
        raw = path.read_bytes()
        path.write_bytes(raw + b" ")
        self.rejects("evidence_changed", lambda: self.check(item))
        path.write_bytes(raw)
        digest = self.root / item / "manifest.sha256"
        digest.write_bytes(digest.read_bytes().upper())
        self.rejects("evidence_changed", lambda: self.check(item))
        self.rejects("invalid_manifest", lambda: decode_manifest(b'{"a":1,"a":2}', item))
        self.rejects("invalid_manifest", lambda: decode_manifest(b"\xff", item))
        self.rejects("manifest_limit", lambda: decode_manifest(b" " * (MAX_MANIFEST + 1), item))
        item = publish(self.root)
        rewrite(self.root / item, lambda d: d.update(optional_future={"unknown": None}))
        self.assertEqual(self.check(item)["optional_future"], {"unknown": None})

    def test_contradictory_manifests_fail_with_matching_digests(self):
        def block_redirect(data):
            entry = data["exchanges"][0]
            target = "https://blocked.invalid/"
            entry["status"] = 302
            final = entry["header_blocks"][1]
            final.update(status=302, headers=[["Location", target]])
            data["request"]["settings"]["redirect_mode"] = "follow"
            data["redirects"].append({
                "source_url": entry["requested_url"], "status": 302, "proposed_url": target,
                "decision": "blocked", "reason": "blocked_by_policy",
                "source_exchange_index": 0, "next_exchange_index": None,
            })
            data["missing"]["/redirects/0/next_exchange_index"] = "unavailable"

        transforms = {
            "exchange status contradicts final status": lambda d: d["exchanges"][0].update(status=403),
            "complete response has no status": lambda d: (
                d["exchanges"][0].update(status=None, header_blocks=[]),
                d["missing"].update({"/exchanges/0/status": "unavailable"}),
                d["missing"].pop("/exchanges/0/header_blocks/2/status"),
            ),
            "unsupported method": lambda d: d["exchanges"][0].update(method="POST"),
            "observed method differs from configured": lambda d: d["exchanges"][0].update(method="OPTIONS"),
            "TLS verification contradicts configuration": lambda d: d["exchanges"][0]["tls"].update(verification="disabled"),
            "identity response has zero transferred bytes": lambda d: d["exchanges"][0].update(transferred_bytes=0),
            "missing reason points at present field": lambda d: d["missing"].update({"/exchanges/0/status": "unavailable"}),
            "nonexistent missing pointer": lambda d: d["missing"].update({"/exchanges/9/status": "unavailable"}),
            "invalid pointer escaping": lambda d: d["missing"].update({"/producer/~2": "unavailable"}),
            "missing reason omitted": lambda d: d["missing"].pop("/exchanges/0/tls/cipher"),
            "blocked redirect has no policy failure": block_redirect,
        }
        for name, transform in transforms.items():
            with self.subTest(name=name):
                item = publish(self.root)
                rewrite(self.root / item, transform)
                self.rejects("invalid_manifest", lambda: self.check(item))

        item = publish(self.root)
        rewrite(self.root / item, lambda d: d["producer"].update(future={"libcurl": None}))
        self.assertEqual(self.check(item)["producer"]["future"], {"libcurl": None})

    def test_writer_rejects_invalid_observations_before_publication(self):
        value = result()
        inconsistent = replace(value.response, status=403)
        value = replace(value, response=inconsistent,
                        history=(replace(value.history[0], exchange=inconsistent),))
        with EvidenceWriter.open(self.root) as writer:
            self.rejects("invalid_manifest", lambda: writer.save(REQUEST, value))
            self.assertEqual(list(self.root.iterdir()), [])

    def test_oversized_snapshot_rejected_before_allocation_and_verify_still_works(self):
        data = b"x" * (CHUNK + 1)
        item = publish(self.root, result(data))
        with EvidenceReader.open(self.root) as reader, reader.record(item) as record:
            with patch("soral.evidence_reader.TemporaryFile") as create:
                def over_limit():
                    with record.verified_body(max_read_bytes=CHUNK):
                        self.fail("An over-limit snapshot became readable")
                self.rejects("snapshot_limit", over_limit)
                self.assertEqual(list(record.verify_artifacts()), ["000000.bin"])
                create.assert_not_called()
            with record.verified_body(max_read_bytes=len(data)) as body:
                self.assertEqual(b"".join(iter(body.read, b"")), data)

    def test_membership_sizes_and_artifact_digest(self):
        item = publish(self.root)
        body = self.root / item / "bodies/000000.bin"
        body.write_bytes(b"a" + BODY[1:])
        self.rejects("evidence_changed", lambda: self.check(item))
        body.write_bytes(BODY[:-1])
        self.rejects("evidence_changed", lambda: self.check(item))
        body.unlink()
        self.rejects("evidence_missing", lambda: self.check(item))
        write_file_for_test(body, BODY)
        write_file_for_test(body.parent / "other", BODY)
        self.rejects("invalid_manifest", lambda: self.check(item))

    def test_symlinks_unsafe_modes_and_special_objects(self):
        real = self.root / "real"
        real.mkdir(mode=0o700)
        link = self.root / "shortcut"
        link.symlink_to(real, target_is_directory=True)
        self.rejects("unsafe_storage", lambda: publish(link))
        self.rejects("unsafe_storage", lambda: publish(link / "new"))
        with patch("soral.evidence_fs.os.geteuid", return_value=os.geteuid() + 1):
            self.rejects("unsafe_storage", lambda: publish(real))
        real.chmod(0o755)
        self.rejects("unsafe_storage", lambda: publish(real))
        item = publish(self.root)
        directory = self.root / item
        directory.chmod(0o755)
        self.rejects("unsafe_storage", lambda: self.check(item))
        directory.chmod(0o700)
        body = directory / "bodies/000000.bin"
        body.chmod(0o644)
        self.rejects("unsafe_storage", lambda: self.check(item))
        body.unlink()
        body.symlink_to("/etc/passwd")
        self.rejects("unsafe_storage", lambda: self.check(item))
        body.unlink()
        os.mkfifo(body, 0o600)
        self.rejects("unsafe_storage", lambda: self.check(item))
        body.unlink()
        body.mkdir(mode=0o700)
        self.rejects("unsafe_storage", lambda: self.check(item))
        body.rmdir()
        write_file_for_test(body, BODY)
        os.link(body, self.root / "hardlink")
        self.rejects("unsafe_storage", lambda: self.check(item))
        directory.rename(self.root / "moved")
        directory.symlink_to(self.root / "moved", target_is_directory=True)
        self.rejects("unsafe_storage", lambda: self.check(item))
        self.rejects("unsafe_storage", lambda: self.check("../real"))

    def test_collision_and_concurrent_invocations(self):
        item = publish(self.root)
        original = self.check(item)
        with EvidenceWriter.open(self.root) as writer, patch("soral.evidence_store.uuid4") as uuid:
            uuid.return_value.hex = item
            self.rejects("storage_collision", lambda: writer.save(REQUEST, result(body=b"other")))
        self.assertEqual(self.check(item), original)
        command = [sys.executable, "-c",
                   "from test_evidence_store import publish; import sys; print(publish(sys.argv[1]))",
                   str(self.root)]
        env = dict(os.environ, PYTHONPATH=os.environ.get("PYTHONPATH", "src") + os.pathsep + "tests")
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env) as first:
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env) as second:
                ids = []
                for proc in (first, second):
                    out, err = proc.communicate(timeout=10)
                    self.assertEqual(proc.returncode, 0, err)
                    ids.append(out.decode().strip())
        self.assertEqual(len(set([item, *ids])), 3)
        for new in ids:
            self.check(new)

    def test_write_failures_and_publication_uncertainty(self):
        old = publish(self.root)
        stream = Mock()
        stream.write.return_value = 1
        self.rejects("storage_write", lambda: write_all(stream, b"abc"))
        for target in ("000000.bin", "manifest.json", "manifest.sha256"):
            for error, expected in ((errno.ENOSPC, "storage_full"), (errno.EACCES, "storage_permission")):
                def failing(parent, name, data, chunk):
                    if name == target:
                        raise OSError(error, "private text")
                    write_file(parent, name, data, chunk)
                with self.subTest(target=target, error=error), EvidenceWriter.open(self.root) as writer:
                    with patch("soral.evidence_store.write_file", side_effect=failing):
                        self.rejects(expected, lambda: writer.save(REQUEST, result()))
                self.assertEqual(set(self.root.iterdir()), {self.root / old})
        with EvidenceWriter.open(self.root) as writer:
            with patch("soral.evidence_fs.write_all", side_effect=EvidenceError("storage_write")):
                self.rejects("storage_write", lambda: writer.save(REQUEST, result()))
            real_sync = os.fsync

            def failing_sync(fd):
                if fd == writer.root:
                    raise OSError(errno.EIO, "private text")
                real_sync(fd)

            with patch("soral.evidence_store.os.fsync", side_effect=failing_sync):
                self.rejects("publication_uncertain", lambda: writer.save(REQUEST, result()))
        items = list(self.root.iterdir())
        self.assertEqual(len(items), 2)
        for path in items:
            self.check(path.name)

    def test_abrupt_interruption_before_publication(self):
        stages = {
            "staging": "with patch('soral.evidence_store.os.mkdir', side_effect=die): save()",
            "body": "with patch('soral.evidence_store.write_file', side_effect=stop_at('000000.bin')): save()",
            "manifest": "with patch('soral.evidence_store.write_file', side_effect=stop_at('manifest.json')): save()",
            "checksum": "with patch('soral.evidence_store.write_file', side_effect=stop_at('manifest.sha256')): save()",
            "publish": "writer.publish = die\n " + "save()",
        }
        prefix = """from test_evidence_store import REQUEST, result, EvidenceWriter, write_file
from unittest.mock import Mock, patch
import os, sys
def die(*args, **kwargs): os._exit(77)
def stop_at(target):
 def write(parent, name, data, chunk):
  if name == target: die()
  write_file(parent, name, data, chunk)
 return write
with EvidenceWriter.open(sys.argv[1]) as writer:
 def save(): writer.save(REQUEST, result())
 """
        env = dict(os.environ, PYTHONPATH=os.environ.get("PYTHONPATH", "src") + os.pathsep + "tests")
        for stage, action in stages.items():
            with self.subTest(stage=stage):
                work = self.root / stage
                value = subprocess.run([sys.executable, "-c", prefix + action, str(work)], env=env)
                self.assertEqual(value.returncode, 77)
                with EvidenceReader.open(work) as reader:
                    self.assertEqual(list(reader.entries()), [])
                    self.assertEqual(list(reader.entries(unfinished=True)), [] if stage == "staging" else [None])

    def test_verified_consumption_uses_buffer_or_snapshot_and_cleans_up(self):
        for data in (BODY, BODY * CHUNK):
            with self.subTest(size=len(data)):
                item = publish(self.root, result(data))
                path = self.root / item / "bodies/000000.bin"
                check_body = EvidenceRecord._check_body

                def change_source(*args, **kwargs):
                    check_body(*args, **kwargs)
                    replacement = path.with_suffix(".changed")
                    write_file_for_test(replacement, b"X" * len(data))
                    replacement.replace(path)

                with EvidenceReader.open(self.root) as reader, reader.record(item) as record:
                    with patch.object(EvidenceRecord, "_check_body", side_effect=change_source):
                        with record.verified_body() as stream:
                            with self.assertRaises(ValueError):
                                stream.read(CHUNK + 1)
                            self.assertEqual(b"".join(iter(stream.read, b"")), data)
                        self.assertTrue(stream.closed)
                    if len(data) > CHUNK:
                        from tempfile import TemporaryFile
                        with TemporaryFile() as snapshot:
                            # Restore correct bytes so checking reaches the failing snapshot write.
                            path.write_bytes(data)
                            with patch("soral.evidence_reader.TemporaryFile", return_value=snapshot):
                                with patch("soral.evidence_reader.write_all",
                                           side_effect=OSError(errno.ENOSPC, "private text")):
                                    def read():
                                        with record.verified_body():
                                            self.fail("Snapshot leaked")
                                    self.rejects("storage_full", read)
                            self.assertTrue(snapshot.closed)
                path.write_bytes(b"X" * len(data))
                self.rejects("evidence_changed", lambda: self.check(item))

    def test_manifest_encoding_limit(self):
        with patch("soral.evidence.MAX_MANIFEST", 100):
            self.assertEqual(len(encode_manifest({"a": "x" * 91})), 99)
            self.assertEqual(len(encode_manifest({"a": "x" * 92})), 100)
            self.rejects("manifest_limit", lambda: encode_manifest({"a": "x" * 93}))
        item = publish(self.root)
        folder = self.root / item
        raw = (folder / "manifest.json").read_bytes()
        for delta in (-1, 0, 1):
            expanded = raw.ljust(MAX_MANIFEST + delta)
            (folder / "manifest.json").write_bytes(expanded)
            (folder / "manifest.sha256").write_text(sha256(expanded).hexdigest() + "\n")
            if delta > 0:
                self.rejects("manifest_limit", lambda: self.check(item))
            else:
                self.assertEqual(self.check(item)["evidence_id"], item)



def write_file_for_test(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
