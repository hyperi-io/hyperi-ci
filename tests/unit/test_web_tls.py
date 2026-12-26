# Project:   HyperI CI
# File:      tests/unit/test_web_tls.py
# Purpose:   Tests for the TLS profile of our public-site fetches
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for ``hyperi_ci.web_tls``, against a real TLS server on loopback."""

import contextlib
import http.server
import ssl
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from hyperi_ci import web_tls
from hyperi_ci.common import run_cmd, url_read

type Serve = Callable[..., tuple[str, list[tuple[str, str]]]]


@pytest.fixture
def web_context() -> Iterator[None]:
    """Build the context afresh, so it reads the test's own CA file."""
    web_tls.web_context.cache_clear()
    yield
    web_tls.web_context.cache_clear()


@pytest.fixture
def serve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, web_context: None
) -> Iterator[Serve]:
    """Return a factory that starts an https server and trusts its certificate.

    The factory takes the server's TLS limits and returns its URL and a list
    that gains each handshake's TLS version and key-exchange group.
    """
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    run_cmd(
        [
            *("openssl", "req", "-x509", "-newkey", "ec", "-sha384", "-nodes"),
            *("-pkeyopt", "ec_paramgen_curve:secp384r1", "-days", "1"),
            *("-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1"),
            *("-keyout", str(key), "-out", str(cert)),
        ],
        capture=True,
    )
    monkeypatch.setenv("SSL_CERT_FILE", str(cert))
    servers: list[http.server.ThreadingHTTPServer] = []

    def start(
        *, groups: str = "", maximum: ssl.TLSVersion | None = None, ciphers: str = ""
    ) -> tuple[str, list[tuple[str, str]]]:
        agreed: list[tuple[str, str]] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                agreed.append((self.request.version(), self.request.group()))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, format: str, *args: object) -> None:
                pass

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        if groups:
            context.set_groups(groups)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        if maximum is not None:
            context.maximum_version = maximum
        if ciphers:
            context.set_ciphers(ciphers)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.handle_error = lambda *_: None  # ty: ignore[invalid-assignment]
        server.socket = context.wrap_socket(server.socket, server_side=True)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return f"https://127.0.0.1:{server.server_port}/", agreed

    yield start
    for server in servers:
        with contextlib.suppress(OSError):
            server.shutdown()
            server.server_close()


def _read(url: str) -> bytes:
    return url_read(urllib.request.Request(url), timeout=10, attempts=1)


@pytest.mark.parametrize(
    ("limits", "agreed"),
    [
        pytest.param(
            {"groups": "x25519:X25519MLKEM768:MLKEM1024"},
            ("TLSv1.3", "MLKEM1024"),
            id="ml-kem-first",
        ),
        pytest.param({"groups": "x25519"}, ("TLSv1.3", "x25519"), id="classical"),
        pytest.param(
            {"groups": "secp256r1", "maximum": ssl.TLSVersion.TLSv1_2},
            ("TLSv1.2", "secp256r1"),
            id="tls12",
        ),
    ],
)
def test_url_read_takes_the_profile_to_the_server(
    serve: Serve, limits: dict[str, object], agreed: tuple[str, str]
) -> None:
    url, handshakes = serve(**limits)
    assert _read(url) == b"ok"
    assert handshakes == [agreed]


@pytest.mark.parametrize(
    "limits",
    [
        pytest.param({"groups": "secp521r1"}, id="group"),
        pytest.param(
            {
                "maximum": ssl.TLSVersion.TLSv1_2,
                "ciphers": "ECDHE-ECDSA-CHACHA20-POLY1305",
            },
            id="cipher",
        ),
    ],
)
def test_a_server_outside_the_profile_is_refused(
    serve: Serve, limits: dict[str, object]
) -> None:
    url, handshakes = serve(**limits)
    with pytest.raises(urllib.error.URLError, match="(?i)handshake"):
        _read(url)
    assert handshakes == []


def test_an_untrusted_certificate_is_refused(
    serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    url, handshakes = serve()
    monkeypatch.delenv("SSL_CERT_FILE")
    with pytest.raises(urllib.error.URLError, match="CERTIFICATE_VERIFY_FAILED"):
        _read(url)
    assert handshakes == []


def test_a_consumers_own_tls_config_changes_nothing(
    serve: Serve, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "settings.yaml").write_text(
        "tls:\n  profiles:\n    public-web:\n      allow_tls12: true\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    url, handshakes = serve(groups="MLKEM1024")
    assert _read(url) == b"ok"
    assert handshakes == [("TLSv1.3", "MLKEM1024")]


def test_an_openssl_without_the_profile_keeps_verified_defaults(
    monkeypatch: pytest.MonkeyPatch, web_context: None
) -> None:
    class OldOpenSsl(ssl.SSLContext):
        def set_groups(self, groups: str, /) -> None:
            raise ssl.SSLError("unsupported group")

    monkeypatch.setattr(
        web_tls.ssl,
        "create_default_context",
        lambda: OldOpenSsl(ssl.PROTOCOL_TLS_CLIENT),
    )
    context = web_tls.web_context()
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert context.check_hostname
