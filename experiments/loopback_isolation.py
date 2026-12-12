"""Fedora-only isolation and certificate trust smoke check. Run under unshare -Urn."""
import io
import os
import socket
import ssl
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pycurl


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204)
        self.end_headers()


class IPv6Server(HTTPServer):
    address_family = socket.AF_INET6


def check_fixture(server, tls=False, trusted=None):
    with server:
        server.timeout = 4
        worker = threading.Thread(target=server.handle_request)
        worker.start()
        host = "[::1]" if server.address_family == socket.AF_INET6 else "127.0.0.1"
        url = f"{'https' if tls else 'http'}://{host}:{server.server_port}/"
        try:
            with pycurl.Curl() as client:
                client.setopt(pycurl.URL, url)
                client.setopt(pycurl.TIMEOUT, 3)
                client.setopt(pycurl.WRITEDATA, io.BytesIO())
                if trusted:
                    client.setopt(pycurl.CAINFO, str(trusted))
                try:
                    client.perform()
                except pycurl.error as exc:
                    if tls and not trusted and exc.args[0] == 60:
                        print("Rejected untrusted fixture certificate", exc)
                        return
                    raise
                if tls and not trusted:
                    raise RuntimeError("Untrusted fixture accepted")
                if client.getinfo(pycurl.RESPONSE_CODE) != 204:
                    raise RuntimeError("Unexpected fixture status")
                print(url, "204")
        finally:
            worker.join()


def main():
    if {name for _, name in socket.if_nameindex()} != {"lo"}:
        raise SystemExit("Requires an isolated loopback-only network namespace")
    for key in list(os.environ):
        if key.lower().endswith("_proxy"):
            del os.environ[key]
    print(pycurl.version)
    # Only query the kernel routing table. Never send an off-loopback packet.
    for address in ("192.0.2.1", "2001:db8::1"):
        result = subprocess.run(["ip", "route", "get", address], capture_output=True)
        if result.returncode == 0 or b"Network is unreachable" not in result.stderr:
            raise RuntimeError(result.stderr)
        print(address, "unreachable")
    check_fixture(HTTPServer(("127.0.0.1", 0), Fixture))
    check_fixture(IPv6Server(("::1", 0), Fixture))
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
        for trust in (None, cert):
            server = HTTPServer(("127.0.0.1", 0), Fixture)
            server.socket = context.wrap_socket(server.socket, server_side=True)
            check_fixture(server, tls=True, trusted=trust)


if __name__ == "__main__":
    main()
