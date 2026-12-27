# Project:   HyperI CI
# File:      tests/unit/test_mirror.py
# Purpose:   Which Docker Hub pins the mirror finds, and which input it refuses
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Pin extraction and validation for ``hyperi-ci mirror``.

The fixtures are the shapes the fleet's repos hold on their default branches.
"""

import http.client
import http.server
import json
import threading
import urllib.error
from collections.abc import Iterator
from email.message import Message
from pathlib import Path

import pytest

from hyperi_ci.config import load_org_config
from hyperi_ci.mirror import (
    MirrorError,
    Pin,
    build_contexts,
    dockerhub_name,
    extract,
    is_mirrored,
    load_patterns,
    parse_pins,
    parse_ref,
    renovate_patterns,
    token_problem,
)

KAFKA = "sha256:77e3df9054047a88b520d0cc46e16696d3b22022e1d580aeccd2632df6532837"
ALPINE = "sha256:294b683cb724975bec92580e1e685676bd4b50bda910ddb8c51d4cabeaec77e6"
DEBIAN = "sha256:62bd423aeee912639ca8ee681c2b762cb3e25137e0a92b20be455898a9f034ad"

# renovate-config default.json's custom manager, as the mirror reads it.
SHARED = {
    "customManagers": [
        {
            "customType": "regex",
            "managerFilePatterns": ["/\\.rs$/", "/\\.py$/", "/\\.sh$/"],
            "matchStrings": [
                "(?:#|//)\\s*renovate:\\s*datasource=(?<datasource>[a-z-]+)\\s+"
                "depName=(?<depName>[^\\s]+)[^\\n]*\\n[^\\n\"']*[\"']"
                "(?<currentValue>[^\"'\\s:]+)[\"'](?:[^\\n]*\\n(?:[ \\t]*(?:#|//)"
                "[ \\t]*[^r\\s][^\\n]*\\n)?[^\\n\"'=]*=[ \\t]*(?:\\n[ \\t]*)?[\"']"
                "(?<currentDigest>sha256:[a-f0-9]{64})[\"'])?"
            ],
        },
        {"customType": "jsonata", "fileFormat": "json", "matchStrings": ["x"]},
    ]
}
PATTERNS = renovate_patterns(SHARED)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("alpine", "library/alpine"),
        ("docker.io/alpine", "library/alpine"),
        ("index.docker.io/library/alpine", "library/alpine"),
        ("apache/kafka", "apache/kafka"),
        ("ghcr.io/kafbat/kafka-ui", None),
        ("harbor.example.org:8443/dockerhub/library/alpine", None),
        ("localhost/thing", None),
        ("mcr.microsoft.com/mssql/server", None),
        ("Upper/Case", None),
        ("", None),
    ],
)
def test_dockerhub_name(name: str, expected: str | None) -> None:
    assert dockerhub_name(name) == expected


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        (f"apache/kafka:4.3.1@{KAFKA}", Pin("apache/kafka", "4.3.1", KAFKA)),
        ("python:3.12-slim", Pin("library/python", "3.12-slim", "")),
        ("debian:${DEBIAN_TAG}", None),
        ("scratch", None),
        ("builder", None),
        ("ghcr.io/hyperi-io/dfe-toolbox-base:1.0", None),
        ("alpine:3@sha256:short", None),
        ("{{ .Values.image }}", None),
    ],
)
def test_parse_ref(ref: str, expected: Pin | None) -> None:
    assert parse_ref(ref) == expected


@pytest.mark.parametrize(
    ("path", "text", "expected"),
    [
        pytest.param(
            "scripts/pull-test-images.sh",
            "# renovate: datasource=docker depName=apache/kafka\n"
            'KAFKA_TAG="4.3.1"\n'
            "# The digest of KAFKA_TAG, on its own line.\n"
            f'KAFKA_DIGEST="{KAFKA}"\n',
            {Pin("apache/kafka", "4.3.1", KAFKA)},
            id="shell-tag-comment-digest",
        ),
        pytest.param(
            "crates/fetcher/tests/e2e/container.rs",
            "/// renovate: datasource=docker depName=alpine\n"
            'const ALPINE_TAG: &str = "3.24.2";\n'
            "\n"
            "/// Digest of `ALPINE_TAG`, apart from it.\n"
            "/// This is the multi-arch index digest.\n"
            "const ALPINE_DIGEST: &str =\n"
            f'    "{ALPINE}";\n',
            {Pin("library/alpine", "3.24.2", ALPINE)},
            id="rust-digest-past-the-shared-regex",
        ),
        pytest.param(
            "tests/otel_export.rs",
            "// renovate: datasource=docker depName=otel/opentelemetry-collector\n"
            'const COLLECTOR_TAG: &str = "0.162.0";\n'
            "\n"
            "// renovate: datasource=docker depName=prom/prometheus\n"
            'const PROM_TAG: &str = "v3.15.0";\n'
            f'const PROM_DIGEST: &str = "{KAFKA}";\n',
            {
                Pin("otel/opentelemetry-collector", "0.162.0", ""),
                Pin("prom/prometheus", "v3.15.0", KAFKA),
            },
            id="digest-of-the-next-annotation-not-borrowed",
        ),
        pytest.param(
            "tests/common/peers.rs",
            'pub const FLUENT: &str = "fluent/fluent-bit:5.1.5@' + KAFKA + '";\n'
            'pub const UI: &str = "ghcr.io/kafbat/kafka-ui:v1.5.0@' + KAFKA + '";\n',
            {Pin("fluent/fluent-bit", "5.1.5", KAFKA)},
            id="inline-literal-other-registry-skipped",
        ),
        pytest.param(
            "Dockerfile",
            f"FROM debian:trixie-slim@{DEBIAN}\n"
            "FROM --platform=$BUILDPLATFORM python:3.12-slim AS build\n"
            "FROM debian:${DEBIAN_TAG}\n"
            "FROM build\n",
            {
                Pin("library/debian", "trixie-slim", DEBIAN),
                Pin("library/python", "3.12-slim", ""),
            },
            id="dockerfile-from",
        ),
        pytest.param(
            "docker-compose.dev.yaml",
            f"  kafka:\n    image: apache/kafka:4.3.1@{KAFKA}\n"
            '    image: "python:3.12-slim"\n'
            "    image: {{ .Values.image }}\n",
            {
                Pin("apache/kafka", "4.3.1", KAFKA),
                Pin("library/python", "3.12-slim", ""),
            },
            id="compose-image-lines",
        ),
        pytest.param(
            "tests/e2e/docker-compose.yml",
            "services:\n"
            "  server:\n"
            "    build:\n"
            "      context: ../..\n"
            "    image: culvert:dev\n"
            "  client:\n"
            "    image: alpine:3.24.2\n",
            {Pin("library/alpine", "3.24.2", "")},
            id="compose-built-image-is-not-a-pull",
        ),
        pytest.param(
            "examples/greeter/k8s.yaml",
            "kind: Service\n"
            "---\n"
            "kind: Deployment\n"
            "spec:\n"
            "  containers:\n"
            "    - name: greeter\n"
            "      image: greeter:local\n"
            "      imagePullPolicy: Never\n"
            "    - name: cache\n"
            "      image: redis:8.2\n"
            "      imagePullPolicy: IfNotPresent\n",
            {Pin("library/redis", "8.2", "")},
            id="kubernetes-never-pulled",
        ),
        pytest.param(
            "compose.yaml",
            "services:\n"
            "  app:\n"
            "    image: app:local\n"
            "    pull_policy: never\n"
            "  cache:\n"
            "    image: redis:8.2\n"
            "    pull_policy: always\n",
            {Pin("library/redis", "8.2", "")},
            id="compose-never-pulled",
        ),
        pytest.param(
            ".github/workflows/docker-build.yml",
            "jobs:\n"
            "  app:\n"
            "    steps:\n"
            "      - uses: docker/build-push-action@v7\n"
            "        with:\n"
            "          tags: clickstack:ci\n"
            "      - uses: docker/build-push-action@v7\n"
            "        with:\n"
            "          tags: |\n"
            "            otel:ci\n"
            "            otel:pr, aio:pr\n"
            "      - uses: ./.github/actions/trivy-scan\n"
            "        with:\n"
            "          image: clickstack:ci\n"
            "      - with:\n"
            "          image: otel:pr\n"
            "      - with:\n"
            "          image: aio:pr\n"
            "    services:\n"
            "      redis:\n"
            "        image: redis:8.2\n",
            {Pin("library/redis", "8.2", "")},
            id="workflow-built-tag-is-not-a-pull",
        ),
        pytest.param(
            "bad.yml",
            "image: alpine:3.24.2\n  tags: [\n",
            {Pin("library/alpine", "3.24.2", "")},
            id="unparseable-yaml-still-scanned",
        ),
        pytest.param(
            "src/app.py",
            "# renovate: datasource=github-releases depName=apache/kafka\n"
            'VERSION = "4.3.1"\n'
            f'IMAGE = "apache/kafka:4.3.1@{KAFKA}"\n',
            {Pin("apache/kafka", "4.3.1", KAFKA)},
            id="other-datasource-ignored-tag-only-folded",
        ),
        pytest.param(
            "README.md",
            f"apache/kafka:4.3.1@{KAFKA}\n",
            {Pin("apache/kafka", "4.3.1", KAFKA)},
            id="literal-counts-in-any-scanned-file",
        ),
        pytest.param("empty.rs", "", set(), id="empty"),
    ],
)
def test_extract(path: str, text: str, expected: set[Pin]) -> None:
    assert extract(path, text, PATTERNS) == expected


def test_shared_regex_only_applies_to_its_files() -> None:
    text = "# renovate: datasource=docker depName=alpine\nTAG='3.24.2'\n"
    assert extract("values.toml", text, PATTERNS) == set()
    assert extract("pull.sh", text, PATTERNS) == {Pin("library/alpine", "3.24.2")}


@pytest.mark.parametrize(
    "payload",
    [
        "{}",
        "not json",
        json.dumps([{"name": "ghcr.io/x/y", "tag": "1"}]),
        json.dumps([{"name": "alpine", "tag": "1"}]),
        json.dumps([{"name": "library/alpine", "tag": "1; rm -rf /"}]),
        json.dumps([{"name": "library/alpine", "tag": "1", "digest": "sha256:no"}]),
        json.dumps([{"name": "library/alpine", "tag": "1", "extra": "x"}]),
        json.dumps(["library/alpine:1"]),
        json.dumps([{"name": "library/alpine", "tag": "1"}] * 201),
    ],
)
def test_parse_pins_refuses(payload: str) -> None:
    with pytest.raises(ValueError):
        parse_pins(payload)


def test_parse_pins_round_trip() -> None:
    pins = [Pin("library/alpine", "3.24.2", ALPINE), Pin("prom/prometheus", "v3")]
    payload = json.dumps(
        [{"name": p.name, "tag": p.tag, "digest": p.digest} for p in pins]
    )
    assert parse_pins(payload) == pins
    assert parse_pins("[]") == []


def test_pin_refs() -> None:
    prefix = load_org_config().mirror_prefix
    assert prefix == "ghcr.io/hyperi-io/mirror"
    pin = Pin("library/alpine", "3.24.2", ALPINE)
    assert pin.source == f"docker://docker.io/library/alpine@{ALPINE}"
    assert (
        Pin("prom/prometheus", "v3").source == "docker://docker.io/prom/prometheus:v3"
    )
    assert pin.mirrored(prefix) == "ghcr.io/hyperi-io/mirror/library/alpine:3.24.2"


# A scripted reply that closes the connection without answering.
DROP = 0


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, list[int]]]:
    """A local registry as ``(prefix, replies)``, one status a request.

    It drops every connection once ``replies`` is empty. Only TLS is taken away.
    """
    replies: list[int] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _reply(self, body: bytes) -> None:
            status = replies.pop(0) if replies else DROP
            if status == DROP:
                self.close_connection = True
                return
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)

        def do_GET(self) -> None:
            self._reply(b'{"token": "t"}')

        def do_HEAD(self) -> None:
            self._reply(b"")

        def log_message(self, format: str, *args: object) -> None:
            pass

    def plain(host: str, *, timeout: float, context: object) -> object:
        return http.client.HTTPConnection(host, timeout=timeout)

    monkeypatch.setattr(http.client, "HTTPSConnection", plain)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"127.0.0.1:{server.server_port}/org/mirror", replies
        server.shutdown()


@pytest.mark.parametrize(
    ("script", "expected", "retries"),
    [
        pytest.param([200, 200], True, 0, id="present"),
        pytest.param([200, 404], False, 0, id="absent-tag-asked-once"),
        pytest.param([404], False, 0, id="absent-package-asked-once"),
        pytest.param([403], False, 0, id="no-anonymous-token-asked-once"),
        pytest.param([DROP, 200, 200], True, 1, id="token-dropped"),
        pytest.param([200, DROP, 200, 200], True, 1, id="manifest-dropped"),
        pytest.param([503, 200, 502, 200, 404], False, 2, id="5xx-then-absent"),
        pytest.param([200, 429, 200, 200], True, 1, id="rate-limited"),
        pytest.param([200, 400], "HTTP 400", 0, id="final-status-asked-once"),
        pytest.param([500] * 4, "HTTP 500", 3, id="every-try-5xx"),
        pytest.param([], "closed connection", 3, id="every-try-dropped"),
    ],
)
def test_is_mirrored_retries_only_what_can_change(
    registry: tuple[str, list[int]],
    monkeypatch: pytest.MonkeyPatch,
    script: list[int],
    expected: bool | str,
    retries: int,
) -> None:
    prefix, replies = registry
    replies.extend(script)
    sleeps: list[float] = []
    monkeypatch.setattr("hyperi_ci.mirror.time.sleep", sleeps.append)
    pin = Pin("library/alpine", "3.24.2", ALPINE)
    if isinstance(expected, str):
        with pytest.raises(MirrorError, match=expected):
            is_mirrored(pin, prefix)
    else:
        assert is_mirrored(pin, prefix) is expected
    assert len(sleeps) == retries
    assert replies == []


@pytest.mark.parametrize(
    ("dockerfile", "script", "name"),
    [
        pytest.param(
            f"FROM --platform=$BUILDPLATFORM alpine:3.24.2@{ALPINE} AS a\n",
            [200, 200],
            f"alpine:3.24.2@{ALPINE}",
            id="from",
        ),
        pytest.param(
            f"ARG BASE=docker.io/library/alpine:3.24.2@{ALPINE}\nFROM ${{BASE}}\n",
            [200, 200],
            f"alpine:3.24.2@{ALPINE}",
            id="arg-default",
        ),
        pytest.param(f"FROM alpine:3.24.2@{ALPINE}\n", [200, 404], "", id="absent"),
        pytest.param(f"FROM alpine:3.24.2@{ALPINE}\n", [200, 400], "", id="no-answer"),
        pytest.param("FROM alpine:3.24.2\n", None, "", id="tag-only"),
        pytest.param(f"FROM gcr.io/a/b:1@{ALPINE}\n", None, "", id="other-registry"),
        pytest.param(
            f"# syntax=docker/dockerfile:1@{ALPINE}\n  # FROM a:1@{ALPINE}\nFROM scratch\n",
            None,
            "",
            id="comments",
        ),
        pytest.param(
            f"FROM alpine:3.24.2@{ALPINE} AS a\nFROM debian:13@{DEBIAN}\n",
            [200, 400],
            "",
            id="no-answer-ends-the-asking",
        ),
    ],
)
def test_build_contexts_serve_only_digest_pins_the_mirror_holds(
    registry: tuple[str, list[int]],
    tmp_path: Path,
    dockerfile: str,
    script: list[int] | None,
    name: str,
) -> None:
    """``script`` is None where the registry must not be asked at all."""
    prefix, replies = registry
    replies.extend([200, 200] if script is None else script)
    path = tmp_path / "tmpabc.Dockerfile"
    path.write_text(dockerfile, encoding="utf-8")
    source = f"docker-image://{prefix}/library/alpine:3.24.2@{ALPINE}"
    assert build_contexts(path, prefix) == ({name: source} if name else {})
    assert replies == ([200, 200] if script is None else [])


@pytest.mark.parametrize(
    ("outcomes", "found", "asks"),
    [
        pytest.param(
            [
                http.client.RemoteDisconnected("closed"),
                json.dumps(SHARED).encode(),
            ],
            PATTERNS,
            2,
            id="dropped-then-served",
        ),
        pytest.param(
            [urllib.error.HTTPError("u", 404, "gone", Message(), None)],
            [],
            1,
            id="absent-asked-once",
        ),
        pytest.param([b"not json"], [], 1, id="unparseable"),
        pytest.param([], [], 4, id="unreachable"),
    ],
)
def test_load_patterns_survives_the_network(
    fake_urlopen: tuple[list[Exception | bytes], list[str], list[float]],
    outcomes: list[Exception | bytes],
    found: list,
    asks: int,
) -> None:
    script, asked, _ = fake_urlopen
    script.extend(outcomes)
    assert load_patterns(load_org_config()) == found
    assert len(asked) == asks


_APP = {"HYPERCI_APP_CLIENT_ID": "Iv23x", "HYPERCI_FORK_PR": "false"}


@pytest.mark.parametrize(
    ("env", "names"),
    [
        (
            {
                **_APP,
                "HYPERCI_APP_KEY_PASSED": "false",
                "HYPERCI_MIRROR_MINT": "failure",
            },
            "secrets: inherit",
        ),
        (
            {
                **_APP,
                "HYPERCI_APP_KEY_PASSED": "true",
                "HYPERCI_MIRROR_MINT": "failure",
            },
            "not installed",
        ),
        (
            {
                **_APP,
                "HYPERCI_APP_KEY_PASSED": "true",
                "HYPERCI_MIRROR_MINT": "success",
            },
            None,
        ),
        ({**_APP, "HYPERCI_FORK_PR": "true", "HYPERCI_APP_KEY_PASSED": "false"}, None),
        ({"HYPERCI_APP_CLIENT_ID": "", "HYPERCI_APP_KEY_PASSED": "false"}, None),
        (
            {
                **_APP,
                "HYPERCI_APP_KEY_PASSED": "true",
                "HYPERCI_MIRROR_MINT": "skipped",
            },
            None,
        ),
        ({}, None),
    ],
    ids=[
        "key-not-passed",
        "mint-failed",
        "minted",
        "fork-pr",
        "no-app",
        "mint-skipped",
        "local",
    ],
)
def test_token_problem_names_the_cause(env: dict[str, str], names: str | None) -> None:
    problem = token_problem(env)
    if names is None:
        assert problem is None
    else:
        assert problem is not None and names in problem
