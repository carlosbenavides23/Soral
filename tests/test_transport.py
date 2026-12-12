"""Focused Task 2 fixtures. Native connections require a loopback-only namespace."""
from contextlib import contextmanager
from dataclasses import replace
import gzip
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
from threading import Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from soral.acquisition import AcquisitionRequest, AcquisitionSettings
from soral.destination import DestinationError, authorize, parse_destination
from soral.fetch import fetch
from soral.http_transport import _target_matches

BODY = b"a" * 4096
COMPRESSED = gzip.compress(BODY, mtime=0)


class DestinationTests(unittest.TestCase):
    def test_literal_policy_and_ambiguous_authorities(self):
        for host in ("127.0.0.1", "[::1]", "[::ffff:127.0.0.1]", "192.168.0.1", "[fc00::1]"):
            dest = parse_destination(f"http://{host}/")
            with self.assertRaisesRegex(DestinationError, "private_destination"):
                authorize(dest, allow_private=False, deadline=monotonic() + 2)
            self.assertIsNotNone(authorize(dest, allow_private=True, deadline=monotonic() + 2))
        for url in ("http://[::1]suffix/", "http://2130706433/", "http://127.1/", "http://0x7f000001/",
                    "http://user@host/", "http://[fe80::1%25eth0]/", "http://host\\@foo/"):
            with self.subTest(url=url), self.assertRaises(DestinationError):
                parse_destination(url)
        for host in ("[::]", "[64:ff9b::7f00:1]", "[ff02::1]", "224.0.0.1"):
            with self.subTest(host=host), self.assertRaisesRegex(DestinationError, "blocked_by_policy"):
                authorize(parse_destination(f"http://{host}/"), allow_private=True, deadline=monotonic() + 2)

    def test_mixed_answers_and_expected_peer(self):
        rows = [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (value, 80))
            for value in ("192.0.2.1", "127.0.0.1")
        ]
        dest = parse_destination("http://fixture.invalid/")
        with patch("socket.getaddrinfo", return_value=rows):
            with self.assertRaisesRegex(DestinationError, "private_destination"):
                authorize(dest, allow_private=False, deadline=monotonic() + 2)
        self.assertTrue(_target_matches("::ffff:127.0.0.2", 80, ip_address("127.0.0.2"), 80))
        self.assertFalse(_target_matches("127.0.0.1", 80, ip_address("127.0.0.2"), 80))
        self.assertFalse(_target_matches("127.0.0.2", 81, ip_address("127.0.0.2"), 80))

    def test_system_resolver_deadline(self):
        def slow(*args, **kwargs):
            sleep(0.2)
            return []

        with patch("socket.getaddrinfo", side_effect=slow):
            with self.assertRaisesRegex(DestinationError, "timeout"):
                authorize(parse_destination("http://fixture.invalid/"), allow_private=False,
                          deadline=monotonic() + 0.025)


class Server(ThreadingHTTPServer):
    connections = 0

    def get_request(self):
        connection = super().get_request()
        self.connections += 1
        return connection


class IPv6Server(Server):
    address_family = socket.AF_INET6


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        path = self.path
        self.server.seen.append((path, self.command, self.headers.get("X-Key"), self.headers["Host"]))
        location = {
            "/start": "/body", "/foreign": self.server.foreign, "/again": "/again",
        }.get(path)
        status = 302 if location else 404
        body = (b"go" if location else COMPRESSED if path == "/gzip" else BODY)
        self.send_response_only(status)
        self.send_header("Connection", "close")
        self.send_header("X-Repeat", "one")
        self.send_header("X-Repeat", "two")
        if location:
            self.send_header("Location", location)
        if path == "/gzip":
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body[:13] if path in {"/cut", "/slow"} else body)
            except OSError:
                return
        if path == "/slow":
            sleep(0.45)

    do_HEAD = do_GET
    do_OPTIONS = do_GET

    def log_message(self, fmt, *args):
        pass


@contextmanager
def serving(address="127.0.0.1", *, tls=None):
    server_type = IPv6Server if ":" in address else Server
    with server_type((address, 0), Handler) as server:
        if tls:
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.seen = []
        server.foreign = None
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.015}, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def run(url, *, confirm=lambda url: False, **options):
    default = AcquisitionSettings(allow_private=True, timeout=2)
    request = AcquisitionRequest(url, "GET", "soral-test", (("X-Key", "secret"),),
                                 replace(default, **options))
    return fetch(request, confirm=confirm, on_start=lambda: None)


@unittest.skipUnless(os.environ.get("SORAL_LOOPBACK_TESTS") == "1", "requires loopback-only network namespace")
class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if {name for _, name in socket.if_nameindex()} != {"lo"}:
            raise RuntimeError("Refusing native tests outside a loopback-only network namespace")

    def test_pin_and_block_before_connection(self):
        with serving("127.0.0.2") as origin:
            port = origin.server_port
            url = f"http://soral-fixture.invalid:{port}/body"
            records = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.2", port))]
            with patch("socket.getaddrinfo", return_value=records) as lookup:
                denied = run(url, allow_private=False)
                self.assertEqual((denied.exit_code, denied.error.code), (1, "private_destination"))
                self.assertEqual(origin.connections, 0)
                accepted = run(url)
                self.assertEqual(lookup.call_count, 2)
            self.assertEqual((accepted.exit_code, accepted.error), (0, None))
            self.assertEqual((accepted.response.remote_ip, accepted.response.status), ("127.0.0.2", 404))
            self.assertEqual(origin.seen, [("/body", "GET", "secret", f"soral-fixture.invalid:{port}")])
            self.assertEqual(accepted.response.body, BODY)
            self.assertIn(("X-Key", "secret"), accepted.response.sent_headers)
            self.assertIn(("X-Repeat", "two"), accepted.response.header_blocks[-1].headers)

    def test_ipv6_literal_and_pin(self):
        with serving("::1") as origin:
            port = origin.server_port
            url = f"http://[::1]:{port}/body"
            self.assertEqual(run(url, allow_private=False).error.code, "private_destination")
            self.assertEqual(origin.connections, 0)
            literal = run(url)
            self.assertEqual((literal.exit_code, literal.response.remote_ip), (0, "::1"))
            records = [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("::1", port, 0, 0))]
            with patch("socket.getaddrinfo", return_value=records):
                named = run(f"http://soral-fixture.invalid:{port}/body")
            self.assertEqual((named.exit_code, named.response.remote_ip), (0, "::1"))

    def test_redirect_decisions_and_cumulative_budget(self):
        with serving() as origin, serving() as next_origin:
            base = f"http://127.0.0.1:{origin.server_port}"
            origin.foreign = f"http://127.0.0.1:{next_origin.server_port}/body"
            default = run(base + "/start")
            self.assertEqual((default.exit_code, default.redirects[0].decision), (0, "not_followed"))
            prompted = run(base + "/start", redirect_mode="prompt")
            self.assertEqual((prompted.exit_code, prompted.redirects[0].decision), (0, "declined"))

            def yes(_):
                sleep(0.21)
                return True

            partial = run(base + "/start", redirect_mode="prompt", confirm=yes,
                          timeout=0.2, max_body_size=5)
            self.assertEqual((partial.exit_code, partial.error.code), (3, "body_limit"))
            self.assertEqual(partial.response.body, BODY[:3])
            self.assertLess(partial.elapsed_ms, 200)
            self.assertEqual(partial.redirects[0].reason, "confirmed")
            header_limit = run(base + "/start", redirect_mode="follow",
                               max_header_size=default.response.header_bytes_encountered + 60)
            self.assertEqual((header_limit.exit_code, header_limit.error.code), (3, "header_limit"))
            self.assertLessEqual(header_limit.response.header_bytes_retained, 60)
            limited = run(base + "/again", redirect_mode="follow", max_redirects=0)
            self.assertEqual((limited.exit_code, limited.error.code), (1, "redirect_limit"))
            self.assertEqual(limited.response.status, 302)

            foreign = run(base + "/foreign", redirect_mode="follow")
            self.assertEqual((foreign.exit_code, foreign.response.status), (0, 404))
            self.assertEqual(next_origin.seen[0][2], None)
            origin.foreign = f"http://user@127.0.0.1:{next_origin.server_port}/body"
            blocked = run(base + "/foreign", redirect_mode="follow")
            self.assertEqual((blocked.exit_code, blocked.error.code), (1, "blocked_by_policy"))
            self.assertEqual(blocked.redirects[0].decision, "blocked")
            self.assertEqual((next_origin.connections, blocked.response.status), (1, 302))

    def test_partial_bodies_headers_and_timeout(self):
        with serving() as origin:
            base = f"http://127.0.0.1:{origin.server_port}"
            complete = run(base + "/gzip")
            self.assertEqual(complete.response.body, BODY)
            self.assertEqual(complete.response.transferred_bytes, len(COMPRESSED))
            for path, options, code, kept in (
                ("/gzip", {"max_body_size": 31}, "body_limit", 31),
                ("/cut", {}, "premature_close", 13),
                ("/slow", {"timeout": 0.2}, "timeout", 13),
            ):
                with self.subTest(path=path):
                    item = run(base + path, **options)
                    self.assertEqual((item.exit_code, item.error.code), (3, code))
                    self.assertEqual(item.response.body, BODY[:kept])
                    self.assertIsNone(item.response.transferred_bytes)
                    self.assertGreaterEqual(item.response.decoded_bytes, kept)
            headers = run(base + "/body", max_header_size=60)
            self.assertEqual((headers.exit_code, headers.error.code), (3, "header_limit"))
            self.assertLessEqual(headers.response.header_bytes_retained, 60)
            self.assertGreater(headers.response.header_bytes_encountered, 60)

    def test_cli_with_transport_and_config(self):
        with serving() as origin, tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, SORAL_CONFIG_HOME=directory)
            url = f"http://127.0.0.1:{origin.server_port}/body"
            command = [sys.executable, "-m", "soral"]
            fetched = subprocess.run(
                [*command, "fetch", url, "--allow-private", "--format", "jsonl", "--method", "HEAD"],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env, timeout=5,
            )
            self.assertEqual(fetched.returncode, 0, fetched.stderr)
            self.assertIn("Soral makes real HTTP requests", fetched.stderr)
            payload = json.loads(fetched.stdout)
            self.assertEqual((payload["response"]["method"], payload["response"]["retained_bytes"]), ("HEAD", 0))
            subprocess.run([*command, "config", "set", "warning", "false"], check=True, env=env, timeout=5)
            quiet = subprocess.run(
                [*command, "fetch", url, "--allow-private", "--format", "json", "--method", "OPTIONS"],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env, timeout=5,
            )
            self.assertEqual((quiet.returncode, quiet.stderr), (0, ""))
            self.assertEqual(json.loads(quiet.stdout)["response"]["method"], "OPTIONS")

    def test_tls_verification_and_connect_timeout_phase(self):
        with tempfile.TemporaryDirectory() as directory:
            cert = Path(directory) / "cert.pem"
            key = Path(directory) / "key.pem"
            subprocess.run([
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                "-keyout", str(key), "-out", str(cert),
            ], check=True, capture_output=True)
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            with serving(tls=tls) as origin:
                url = f"https://127.0.0.1:{origin.server_port}/body"
                rejected = run(url)
                self.assertEqual((rejected.exit_code, rejected.error.code), (1, "tls_verification"))
                self.assertEqual(rejected.response.tls.verification, "failed")
                self.assertEqual(origin.seen, [])
                accepted = run(url, verify_tls=False)
                self.assertEqual((accepted.exit_code, accepted.response.tls.verification), (0, "disabled"))
                self.assertIsNotNone(accepted.response.tls.certificate_sha256)

        with socket.create_server(("127.0.0.1", 0)) as listener:
            slow = run(f"https://127.0.0.1:{listener.getsockname()[1]}/", connect_timeout=0.07)
            self.assertEqual((slow.exit_code, slow.error.code, slow.error.phase), (1, "timeout", "tls"))
