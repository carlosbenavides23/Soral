"""Controlled production transport fixtures. Native connections require a loopback-only namespace."""
from base64 import b64decode
from contextlib import contextmanager
from dataclasses import replace
import gzip
from hashlib import sha256
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import os
from pathlib import Path
import select
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from soral.acquisition import AcquisitionRequest, AcquisitionSettings
from soral.destination import DestinationError, authorize, parse_destination
from soral.fetch import fetch
from soral.http_transport import _target_matches

BODY = b"a" * 4096
COMPRESSED = gzip.compress(BODY, mtime=0)
PUBLIC_FIXTURE = "2001:db9::7"  # Assigned only to loopback in the test namespace.
EARLY = b"HTTP/1.1 103 Early Hints\r\nX-Hint: first\r\n\r\n"
CHUNKED = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nTrailer: X-End\r\nConnection: close\r\n\r\n"
TRAILER = b"X-End: last\r\n\r\n"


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

    def test_scoped_answer_rejects_entire_set(self):
        rows = [
            (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (PUBLIC_FIXTURE, 80, 0, 0)),
            (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("fe80::1", 80, 0, 1)),
        ]
        with patch("socket.getaddrinfo", return_value=rows):
            with self.assertRaisesRegex(DestinationError, "blocked_by_policy"):
                authorize(parse_destination("http://fixture.invalid/"), allow_private=True,
                          deadline=monotonic() + 2)

    def test_resolver_failure_is_reported_without_waiting_for_timeout(self):
        with patch("socket.getaddrinfo", side_effect=socket.gaierror(socket.EAI_NONAME, "fixture")):
            with self.assertRaisesRegex(DestinationError, "dns_error"):
                authorize(parse_destination("http://fixture.invalid/"), allow_private=False,
                          deadline=monotonic() + 2)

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
        if path in {"/status-000", "/status-099"}:
            self.close_connection = True
            code = path.removeprefix("/status-").encode("ascii")
            self.wfile.write(b"HTTP/1.1 " + code + b" Fixture\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        if path == "/chunked":
            self.close_connection = True
            self.wfile.write(EARLY + CHUNKED + b"3\r\nabc\r\n0\r\n" + TRAILER)
            return
        if path in {"/wait-redirect", "/wait-body"}:
            sleep(0.15)
        self.server.request_headers = list(self.headers.raw_items())
        self.server.seen.append((path, self.command, self.headers.get("X-Key"), self.headers["Host"]))
        location = {
            "/start": "/body", "/foreign": self.server.foreign, "/again": "/again",
            "/keep-alive": "/body", "/wait-redirect": "/wait-body",
        }.get(path)
        status = 302 if location else 404
        body = (b"go" if location else COMPRESSED if path == "/gzip" else BODY)
        self.send_response_only(status)
        self.send_header("Connection", "keep-alive" if path == "/keep-alive" else "close")
        self.send_header("X-Repeat", "one")
        self.send_header("X-Repeat", "two")
        if path == "/metadata?query=fixture-query-secret":
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Set-Cookie", "session=fixture-cookie-secret")
            self.send_header("X-Sensitive", "fixture-response-secret")
            self.send_header("X-Control", "before\x1b[31mafter")
        if location:
            self.send_header("Location", location)
        if path == "/gzip":
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body[:13] if path in {"/cut", "/slow", "/batch-hold"} else body)
            except OSError:
                return
        if path == "/slow":
            sleep(0.45)
        if path == "/batch-hold":
            self.server.partial_sent.set()
            self.server.release.wait(6)

    do_HEAD = do_GET
    do_OPTIONS = do_GET

    def log_message(self, fmt, *args):
        pass


@contextmanager
def serving(address="127.0.0.1", *, tls=None, port=0):
    server_type = IPv6Server if ":" in address else Server
    with server_type((address, port), Handler) as server:
        if tls:
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.seen = []
        server.foreign = None
        server.partial_sent = Event()
        server.release = Event()
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.015}, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.release.set()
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

    def test_socket_guard_rejects_wrong_native_candidate(self):
        import pycurl

        real_curl = pycurl.Curl

        with serving("127.0.0.2") as origin, serving("127.0.0.1", port=origin.server_port) as forbidden:
            port = origin.server_port
            records = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.2", port))]

            class IncorrectPin:
                # Fault injection alters the native address while application authorization
                # continues to select 127.0.0.2. The socket guard must deny the wrong IP.
                def __enter__(self):
                    self.client = real_curl()
                    return self

                def __exit__(self, *exc):
                    self.client.close()

                def setopt(self, option, value):
                    if option == pycurl.RESOLVE:
                        value = [f"soral-fixture.invalid:{port}:127.0.0.1"]
                    self.client.setopt(option, value)

                def __getattr__(self, name):
                    return getattr(self.client, name)

            with patch("socket.getaddrinfo", return_value=records), patch.object(pycurl, "Curl", IncorrectPin):
                blocked = run(f"http://soral-fixture.invalid:{port}/body")
            self.assertEqual((blocked.exit_code, blocked.error.code), (1, "blocked_by_policy"))
            self.assertEqual((origin.connections, forbidden.connections), (0, 0))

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

    def test_changed_resolution_and_no_reuse(self):
        # Address assignment is confined to the same namespace as the local servers.
        subprocess.run(["ip", "-6", "addr", "add", f"{PUBLIC_FIXTURE}/128", "dev", "lo", "nodad"],
                       check=True, capture_output=True)
        self.addCleanup(subprocess.run, ["ip", "-6", "addr", "del", f"{PUBLIC_FIXTURE}/128", "dev", "lo"],
                        check=True, capture_output=True)
        with serving(PUBLIC_FIXTURE) as origin, serving("::1", port=origin.server_port) as forbidden:
            port = origin.server_port
            url = f"http://soral-fixture.invalid:{port}/keep-alive"

            def records(value):
                return [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (value, port, 0, 0))]

            with patch("socket.getaddrinfo", side_effect=[records(PUBLIC_FIXTURE), records(PUBLIC_FIXTURE)]) as dns:
                fresh = run(url, allow_private=False, redirect_mode="follow")
                self.assertEqual(dns.call_count, 2)
            self.assertEqual((fresh.exit_code, fresh.response.remote_ip, origin.connections),
                             (0, PUBLIC_FIXTURE, 2))
            with patch("socket.getaddrinfo", side_effect=[records(PUBLIC_FIXTURE), records("::1")]) as dns:
                blocked = run(url, allow_private=False, redirect_mode="follow")
                self.assertEqual(dns.call_count, 2)
            self.assertEqual((blocked.exit_code, blocked.error.code, blocked.response.status),
                             (1, "private_destination", 302))
            self.assertEqual(blocked.redirects[0].decision, "blocked")
            self.assertEqual(origin.connections, 3)
            self.assertEqual(forbidden.connections, 0)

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

    def test_exact_budgets_and_interim_and_trailer_metadata(self):
        with serving() as origin:
            base = f"http://127.0.0.1:{origin.server_port}"
            header_bytes = len(EARLY + CHUNKED + TRAILER)
            complete = run(base + "/chunked", max_header_size=header_bytes, max_body_size=3)
            self.assertEqual((complete.exit_code, complete.response.body), (0, b"abc"))
            self.assertEqual(complete.response.transferred_bytes, 3)
            self.assertEqual([block.kind for block in complete.response.header_blocks],
                             ["interim", "final", "trailer"])
            self.assertEqual(complete.response.header_blocks[-1].headers, (("X-End", "last"),))
            self.assertEqual(complete.response.header_bytes_encountered, header_bytes)
            self.assertEqual(complete.response.header_bytes_retained, header_bytes)

            short = run(base + "/chunked", max_header_size=header_bytes - 1)
            self.assertEqual((short.exit_code, short.error.code, short.response.body),
                             (3, "header_limit", b"abc"))
            self.assertEqual(short.response.header_bytes_encountered, header_bytes)
            self.assertEqual(short.response.header_bytes_retained, header_bytes - 2)

            cumulative = run(base + "/wait-redirect", redirect_mode="follow", timeout=0.25)
            self.assertEqual((cumulative.exit_code, cumulative.error.code, cumulative.response.status),
                             (3, "timeout", 302))
            self.assertEqual(cumulative.error.hop_index, 1)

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

    def test_cli_redaction_status_and_pipes_with_proxy_environment(self):
        with serving() as origin, serving() as proxy, tempfile.TemporaryDirectory() as directory:
            base = f"http://127.0.0.1:{origin.server_port}"
            decoy = f"http://127.0.0.1:{proxy.server_port}"
            env = dict(os.environ, SORAL_CONFIG_HOME=directory, NO_PROXY="", no_proxy="")
            for name in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
                env[name] = decoy
            for fmt in ("text", "json", "jsonl"):
                for path, exit_code in (("/metadata?query=fixture-query-secret", 0), ("/cut", 3)):
                    with self.subTest(fmt=fmt, path=path):
                        proc = subprocess.run(
                            [sys.executable, "-m", "soral", "fetch", base + path,
                             "--allow-private", "--verbose", "--body", "--format", fmt,
                             "--header", "Authorization: Bearer fixture-auth-secret",
                             "--header", "X-Key: fixture-header-secret"],
                            capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env, timeout=5,
                        )
                        self.assertEqual(proc.returncode, exit_code, proc.stderr)
                        self.assertIn("servers may log your activity", proc.stderr)
                        self.assertNotIn("fixture-", proc.stdout + proc.stderr)
                        self.assertNotIn("\x1b", proc.stdout + proc.stderr)
                        if exit_code == 0:
                            self.assertIn("/metadata", proc.stdout)
                            self.assertIn("text/plain; charset=utf-8", proc.stdout)
                        if fmt != "text":
                            data = json.loads(proc.stdout)
                            self.assertEqual(data["response"]["status"], 404)
                            self.assertEqual(data["response"]["http_version"], "1.1")
                            self.assertEqual(data["outcome"], "complete" if exit_code == 0 else "partial")
                            self.assertEqual(b64decode(data["response"]["body"]["data"]),
                                             BODY if exit_code == 0 else BODY[:13])
            non_interactive = subprocess.run(
                [sys.executable, "-m", "soral", "fetch", base + "/start", "--allow-private", "--format", "json"],
                capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env, timeout=5,
            )
            self.assertEqual(non_interactive.returncode, 0)
            self.assertEqual(json.loads(non_interactive.stdout)["redirects"][0]["decision"], "not_followed")
            self.assertNotIn("[y/N]", non_interactive.stderr)
            self.assertEqual(proxy.connections, 0)
            self.assertEqual(origin.connections, 7)

    def test_batch_targets_keep_independent_budgets_headers_and_policy(self):
        with serving() as origin, serving() as receiver, tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, SORAL_CONFIG_HOME=directory)
            base = f"http://127.0.0.1:{origin.server_port}"
            receiver_base = f"http://127.0.0.1:{receiver.server_port}"
            origin.foreign = receiver_base + "/via-redirect"
            command = [sys.executable, "-m", "soral", "fetch", base + "/foreign", receiver_base + "/direct",
                       "--follow", "--format", "json", "--max-body-size", "5", "--header", "X-Key: private"]
            blocked = subprocess.run(command, capture_output=True, text=True, env=env, timeout=5)
            self.assertEqual(blocked.returncode, 1)
            self.assertEqual((origin.connections, receiver.connections), (0, 0))
            self.assertTrue(all(item["error"]["code"] == "private_destination" for item in json.loads(blocked.stdout)))
            self.assertNotIn("servers may log", blocked.stderr)

            done = subprocess.run([*command, "--allow-private"], capture_output=True, text=True, env=env, timeout=5)
            self.assertEqual(done.returncode, 3, done.stderr)
            items = {item["original_url"]: item for item in json.loads(done.stdout)}
            self.assertEqual(items[base + "/foreign"]["response"]["retained_bytes"], 3)
            self.assertEqual(items[receiver_base + "/direct"]["response"]["retained_bytes"], 5)
            self.assertEqual({path: value for path, _, value, _ in receiver.seen},
                             {"/via-redirect": None, "/direct": "private"})
            self.assertEqual(done.stderr.count("servers may log"), 1)
            self.assertNotIn('["X-Key", "private"]', done.stdout)

    def test_batch_interrupt_keeps_complete_and_partial_results(self):
        with serving() as origin, tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, SORAL_CONFIG_HOME=directory)
            base = f"http://127.0.0.1:{origin.server_port}"
            command = [sys.executable, "-m", "soral", "fetch", base + "/fast", base + "/batch-hold",
                       base + "/never", "--concurrency", "1", "--allow-private", "--format", "json", "--body"]
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  stdin=subprocess.DEVNULL, text=True, env=env) as proc:
                try:
                    self.assertTrue(origin.partial_sent.wait(4))
                    # The server has sent the partial prefix and remains stalled.
                    self.assertTrue(select.select([proc.stdout], [], [], 4)[0])
                    proc.send_signal(signal.SIGINT)
                    stdout, stderr = proc.communicate(timeout=4)
                finally:
                    if proc.poll() is None:
                        proc.kill()
            self.assertEqual(proc.returncode, 130, stderr)
            complete, partial = json.loads(stdout)
            self.assertEqual(complete["outcome"], "complete")
            self.assertEqual((partial["outcome"], partial["error"]["code"]), ("partial", "cancelled"))
            self.assertEqual(b64decode(partial["response"]["body"]["data"]), BODY[:13])
            self.assertEqual([entry[0] for entry in origin.seen], ["/fast", "/batch-hold"])

    def test_batch_jsonl_emits_before_stdin_eof_and_can_stop_waiting(self):
        with serving() as origin, tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, SORAL_CONFIG_HOME=directory)
            base = f"http://127.0.0.1:{origin.server_port}"
            command = [sys.executable, "-m", "soral", "fetch", "--input", "-", "--format", "jsonl", "--allow-private"]
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  stdin=subprocess.PIPE, text=True, env=env) as proc:
                try:
                    proc.stdin.write(base + "/fast\n")
                    proc.stdin.flush()
                    self.assertTrue(select.select([proc.stdout], [], [], 4)[0])
                    self.assertEqual(json.loads(proc.stdout.readline())["outcome"], "complete")
                    proc.send_signal(signal.SIGINT)
                    self.assertEqual(proc.wait(timeout=4), 130)
                    self.assertEqual(proc.stdout.read(), "")
                    self.assertNotIn("Traceback", proc.stderr.read())
                finally:
                    if proc.poll() is None:
                        proc.kill()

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
                # Install trust only on the fixture's Curl handles. Production verification
                # and hostname checks still run inside the adapter.
                import pycurl
                real_curl = pycurl.Curl

                def trusted_curl():
                    client = real_curl()
                    client.setopt(pycurl.CAINFO, str(cert))
                    return client

                with serving() as proxy, patch.object(pycurl, "Curl", trusted_curl), patch.dict(os.environ, {
                    "https_proxy": f"http://127.0.0.1:{proxy.server_port}",
                    "HTTPS_PROXY": f"http://127.0.0.1:{proxy.server_port}",
                    "no_proxy": "", "NO_PROXY": "",
                }):
                    trusted = run(url)
                    self.assertEqual(proxy.connections, 0)
                self.assertEqual((trusted.exit_code, trusted.response.tls.verification), (0, "verified"))
                self.assertEqual(trusted.response.effective_url, url)
                self.assertEqual(trusted.response.tls.certificate_sha256,
                                 (sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest(),))
                self.assertEqual(trusted.missing["/response/tls/protocol"], "unsupported")
                self.assertEqual(trusted.missing["/response/tls/cipher"], "unsupported")
                timings = trusted.response.timings
                self.assertTrue(0 < timings.connect_ms <= timings.tls_ms <= timings.first_byte_ms <= timings.total_ms)
                self.assertEqual(trusted.response.sent_headers,
                                 tuple(origin.request_headers))
                accepted = run(url, verify_tls=False)
                self.assertEqual((accepted.exit_code, accepted.response.tls.verification), (0, "disabled"))
                self.assertIsNotNone(accepted.response.tls.certificate_sha256)

        with socket.create_server(("127.0.0.1", 0)) as listener:
            slow = run(f"https://127.0.0.1:{listener.getsockname()[1]}/", connect_timeout=0.07)
            self.assertEqual((slow.exit_code, slow.error.code, slow.error.phase), (1, "timeout", "tls"))
