"""Fixed local regression cases for the Fedora feasibility review."""
import gzip
import os
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pycurl as c

ALLOWED = "127.0.0.2"
DECOY = "127.0.0.1"
DATA = b"abcd" * 1024
PACKED = gzip.compress(DATA, mtime=0)


class LocalServer(ThreadingHTTPServer):
    connections = 0

    def get_request(self):
        sock, addr = super().get_request()
        self.connections += 1
        return sock, addr


class Cases(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.server.received = self.raw_requestline + b"".join(
            f"{name}: {value}\r\n".encode("latin-1")
            for name, value in self.headers.raw_items()
        ) + b"\r\n"
        code = 302 if self.path in ("/first", "/second") else 404
        self.send_response_only(code)
        self.send_header("Connection", "close")
        self.send_header("X-Test", "one")
        self.send_header("X-Test", "two")
        if self.path == "/first":
            self.send_header("Location", "/second")
        if self.path == "/second":
            self.send_header("Location", f"http://{DECOY}:{self.server.server_port}/deny")
        if self.path == "/headers":
            for _ in range(8):
                self.send_header("X-Padded", "x" * 32)
        body = DATA
        if self.path == "/gzip":
            body = PACKED
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.path in ("/slow", "/cut"):
            self.wfile.write(body[:13])
            if self.path == "/slow":
                time.sleep(1)
        elif self.path != "/headers":
            self.wfile.write(body)


@contextmanager
def running(server):
    with server:
        worker = threading.Thread(target=server.serve_forever, args=(0.05,))
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def check_routes():
    resolved = socket.gethostbyname_ex("localhost")[2]
    assert DECOY in resolved and ALLOWED not in resolved
    with running(LocalServer((ALLOWED, 0), Cases)) as origin:
        port = origin.server_port
        with running(LocalServer((DECOY, port), Cases)) as trap:
            os.environ["http_proxy"] = f"http://{DECOY}:{port}"
            base = f"http://localhost:{port}"
            with c.Curl() as control:
                control.setopt(c.URL, base + "/control")
                control.setopt(c.TIMEOUT, 2)
                control.setopt(c.WRITEFUNCTION, len)
                control.perform()
                assert trap.connections == 1 and b"GET http://" in trap.received
            # A fresh handle on each hop. Only the first two fixture URLs are allowed.
            url = base + "/first"
            permitted = {base + "/first", base + "/second"}
            for _ in range(3):
                if url not in permitted:
                    break
                with c.Curl() as client:
                    client.setopt(c.URL, url)
                    client.setopt(c.TIMEOUT, 2)
                    client.setopt(c.PROXY, "")
                    client.setopt(c.RESOLVE, [f"localhost:{port}:{ALLOWED}"])
                    client.setopt(c.FOLLOWLOCATION, False)
                    client.setopt(c.WRITEFUNCTION, len)
                    client.perform()
                    assert client.getinfo(c.PRIMARY_IP) == ALLOWED
                    assert client.getinfo(c.RESPONSE_CODE) == 302
                    url = client.getinfo(c.REDIRECT_URL)
            assert url == f"http://{DECOY}:{port}/deny"
            assert url not in permitted
            assert trap.connections == 1 and origin.connections == 2
            print("redirects: 2 allowed, last destination rejected, 0 extra trap connections")
            del os.environ["http_proxy"]


def check_limits():
    with running(LocalServer((DECOY, 0), Cases)) as server:
        for path, expected, retained in (
            ("/cut", 18, 13), ("/slow", 28, 13), ("/body", 23, 31),
            ("/gzip", 23, 31), ("/headers", 23, 0),
        ):
            headers, body = bytearray(), bytearray()

            def header(line):
                if len(headers) + len(line) > 160:
                    return 0
                headers.extend(line)
                return len(line)

            def write(chunk):
                room = 31 - len(body)
                body.extend(chunk[:room])
                return min(len(chunk), room)

            with c.Curl() as client:
                client.setopt(c.URL, f"http://{DECOY}:{server.server_port}{path}")
                client.setopt(c.TIMEOUT_MS, 350)
                client.setopt(c.ACCEPT_ENCODING, "gzip")
                client.setopt(c.HEADERFUNCTION, header)
                client.setopt(c.WRITEFUNCTION, write)
                try:
                    client.perform()
                except c.error as error:
                    assert error.args[0] == expected, error
                else:
                    raise AssertionError(path)
                assert client.getinfo(c.RESPONSE_CODE) == 404
                assert headers.count(b"X-Test:") == 2 and len(headers) <= 160
                assert body == DATA[:retained]
                print(path, expected, len(headers), len(body), client.getinfo(c.SIZE_DOWNLOAD_T))
    print("gzip source bytes", len(PACKED))


def check_handshake():
    with socket.create_server((DECOY, 0)) as listener, c.Curl() as client:
        client.setopt(c.URL, f"https://{DECOY}:{listener.getsockname()[1]}/")
        client.setopt(c.CONNECTTIMEOUT_MS, 300)
        client.setopt(c.TIMEOUT_MS, 2500)
        start = time.monotonic()
        try:
            client.perform()
        except c.error as error:
            elapsed = time.monotonic() - start
            assert error.args[0] == 28 and 0.2 < elapsed < 2
            assert client.getinfo(c.RESPONSE_CODE) == 0
            print("stalled TLS handshake", round(elapsed, 3), error)
        else:
            raise AssertionError("unexpected handshake")


def check_metadata():
    with tempfile.TemporaryDirectory() as directory:
        cert = Path(directory) / "cert.pem"
        key = Path(directory) / "key.pem"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-days", "1", "-subj", "/CN=localhost", "-addext",
            "subjectAltName=IP:127.0.0.1", "-keyout", key, "-out", cert,
        ], check=True, stderr=subprocess.PIPE)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        with LocalServer((DECOY, 0), Cases) as server:
            server.socket = context.wrap_socket(server.socket, server_side=True)
            with running(server), c.Curl() as client:
                url = f"https://{DECOY}:{server.server_port}/metadata"
                sent, received = bytearray(), bytearray()
                client.setopt(c.URL, url)
                client.setopt(c.TIMEOUT, 3)
                client.setopt(c.CAINFO, str(cert))
                client.setopt(c.OPT_CERTINFO, True)
                client.setopt(c.VERBOSE, True)
                client.setopt(c.DEBUGFUNCTION, lambda kind, buf:
                              sent.extend(buf) if kind == c.INFOTYPE_HEADER_OUT else None)
                client.setopt(c.WRITEFUNCTION, received.extend)
                client.perform()
                info = client.getinfo
                assert sent == server.received and received == DATA
                assert info(c.EFFECTIVE_URL) == url and info(c.EFFECTIVE_METHOD) == "GET"
                assert info(c.RESPONSE_CODE) == 404 and info(c.PRIMARY_IP) == DECOY
                assert info(c.INFO_HTTP_VERSION) == c.CURL_HTTP_VERSION_1_1
                assert info(c.SIZE_DOWNLOAD_T) == len(DATA)
                assert info(c.INFO_CERTINFO)
                times = [info(k) for k in (c.CONNECT_TIME_T, c.APPCONNECT_TIME_T,
                                           c.STARTTRANSFER_TIME_T, c.TOTAL_TIME_T)]
                assert 0 < times[0] <= times[1] <= times[2] <= times[3]
                print("HTTPS 404", len(sent), len(received), len(info(c.INFO_CERTINFO)), times)


if __name__ == "__main__":
    if not __debug__ or {name for _, name in socket.if_nameindex()} != {"lo"}:
        raise SystemExit("Requires assertions and a loopback-only network namespace")
    for name in list(os.environ):
        if name.lower().endswith("_proxy"):
            del os.environ[name]
    check_routes()
    check_limits()
    check_handshake()
    check_metadata()
