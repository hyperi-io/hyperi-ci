# Project:   HyperI CI
# File:      tests/unit/test_kubeconform.py
# Purpose:   Tests for the kubeconform k8s schema-validation gate
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""Tests for hyperi_ci.quality.kubeconform."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from hyperi_ci import tools
from hyperi_ci.config import CIConfig
from hyperi_ci.quality import findings as fdg
from hyperi_ci.quality import k8s_schemas, kubeconform


def _cfg(raw: dict | None = None) -> CIConfig:
    return CIConfig(_raw=raw or {})


def _set_ci(monkeypatch: pytest.MonkeyPatch, answer) -> None:  # noqa: ANN001
    """Answer is_ci for the missing-tool rule and the shared runner alike."""
    monkeypatch.setattr(tools, "is_ci", answer)
    monkeypatch.setattr(fdg, "is_ci", answer)


def _stub(
    monkeypatch: pytest.MonkeyPatch,
    stdout: str,
    *,
    exe: str | None = "/usr/bin/kubeconform",
) -> None:
    monkeypatch.setattr(kubeconform, "ci_binary", lambda _name: exe)
    monkeypatch.setattr(
        fdg,
        "run_cmd",
        lambda *a, **k: SimpleNamespace(stdout=stdout, returncode=0),
    )


class TestParse:
    def test_invalid_and_error_are_findings(self) -> None:
        payload = json.dumps(
            {
                "resources": [
                    {
                        "filename": "a.yaml",
                        "kind": "Deployment",
                        "name": "x",
                        "status": "statusInvalid",
                        "msg": "bad",
                    },
                    {
                        "filename": "b.yaml",
                        "kind": "Service",
                        "name": "y",
                        "status": "statusValid",
                        "msg": "",
                    },
                    {
                        "filename": "c.yaml",
                        "kind": "Foo",
                        "name": "z",
                        "status": "statusSkipped",
                        "msg": "",
                    },
                ]
            }
        )
        found = kubeconform._parse(payload) or []
        assert len(found) == 1
        assert found[0].level == "error"
        assert found[0].path == "a.yaml"
        assert "Deployment" in found[0].rule

    def test_uppercase_status(self) -> None:
        payload = json.dumps(
            {
                "resources": [
                    {"filename": "a", "kind": "X", "status": "INVALID", "msg": "m"}
                ]
            }
        )
        assert len(kubeconform._parse(payload) or []) == 1

    def test_blank(self) -> None:
        assert kubeconform._parse("") is None
        assert kubeconform._parse("not json") is None
        assert kubeconform._parse("{}") is None


@pytest.mark.usefixtures("no_schema_fetch")
class TestAFailedSchemaDownload:
    """A refused download is asked for again and is never called a bad manifest."""

    _REFUSED = (
        "failed downloading schema at https://example.com/configmap-v1.json: "
        "giving up after 3 attempt(s)"
    )

    @staticmethod
    def _resource(status: str, msg: str = "") -> str:
        item = {"filename": "a.yaml", "kind": "ConfigMap", "name": "x"}
        return json.dumps({"resources": [{**item, "status": status, "msg": msg}]})

    def _run(
        self, monkeypatch: pytest.MonkeyPatch, outputs: list[str], retries: int = 3
    ) -> tuple[int, int, list[float]]:
        """Return the exit code, the runs made and the waits between them."""
        runs: list[str] = []
        waits: list[float] = []

        def _run_cmd(*_a: object, **_k: object) -> SimpleNamespace:
            runs.append(outputs[min(len(runs), len(outputs) - 1)])
            rc = 0 if "statusValid" in runs[-1] else 1
            return SimpleNamespace(stdout=runs[-1], returncode=rc)

        monkeypatch.setattr(kubeconform, "ci_binary", lambda _name: "kubeconform")
        monkeypatch.setattr(kubeconform, "limit", lambda _key: retries)
        monkeypatch.setattr(kubeconform.time, "sleep", waits.append)
        monkeypatch.setattr(fdg, "run_cmd", _run_cmd)
        rc = kubeconform.run([Path("a.yaml")], _cfg())
        return rc, len(runs), waits

    @pytest.mark.parametrize(
        ("later", "rc"),
        [(("statusValid", ""), 0), (("statusInvalid", "bad field"), 1)],
        ids=["valid", "invalid"],
    )
    def test_the_verdict_comes_from_the_run_that_got_the_schema(
        self, monkeypatch: pytest.MonkeyPatch, later: tuple[str, str], rc: int
    ) -> None:
        outputs = [
            self._resource("statusError", self._REFUSED),
            self._resource("statusError", self._REFUSED),
            self._resource(*later),
        ]
        got, runs, waits = self._run(monkeypatch, outputs)
        assert (got, runs) == (rc, 3)
        assert len(waits) == 2
        assert waits[0] <= 1.0 <= waits[1]

    def test_a_download_that_never_works_fails_after_the_last_retry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        refused = self._resource("statusError", self._REFUSED)
        assert self._run(monkeypatch, [refused])[:2] == (1, 4)

    def test_an_invalid_manifest_is_not_retried(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        invalid = self._resource("statusInvalid", "bad field")
        assert self._run(monkeypatch, [invalid]) == (1, 1, [])

    def test_the_finding_names_the_download(self) -> None:
        found = kubeconform._parse(self._resource("statusError", self._REFUSED)) or []
        assert [f.rule for f in found] == ["schema-download"]


@pytest.mark.usefixtures("no_schema_fetch")
class TestSchemaLocations:
    """The first run finds the kinds Kubernetes lacks, and the second checks them."""

    _K8S = "/k8s-strict-True"

    @staticmethod
    def _report(status: str, version: str) -> str:
        item = {"filename": "a", "kind": "X", "version": version, "status": status}
        return json.dumps({"resources": [item]})

    def _run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        outputs: list[str],
        quality: dict | None = None,
    ) -> tuple[int, list[list[str]]]:
        """Return the exit code and the schema locations of each run."""
        seen: list[list[str]] = []

        def _run_cmd(cmd: list[str], **_: object) -> SimpleNamespace:
            flags = [i for i, a in enumerate(cmd) if a == "-schema-location"]
            seen.append([cmd[i + 1] for i in flags])
            stdout = outputs[len(seen) - 1]
            return SimpleNamespace(stdout=stdout, returncode="Invalid" in stdout)

        monkeypatch.setattr(kubeconform, "ci_binary", lambda _name: "kubeconform")
        monkeypatch.setattr(fdg, "run_cmd", _run_cmd)
        cfg = _cfg({"quality": {"kubeconform": quality or {}}})
        return kubeconform.run([Path("a.yaml")], cfg), seen

    @pytest.mark.parametrize("status", ["statusValid", "statusInvalid"])
    def test_one_run_is_enough_when_kubernetes_has_every_kind(
        self, monkeypatch: pytest.MonkeyPatch, status: str
    ) -> None:
        rc, seen = self._run(monkeypatch, [self._report(status, "v1")])
        assert rc == (status == "statusInvalid")
        assert seen == [[self._K8S]]

    def test_an_extra_location_is_always_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # kubeconform prints no report when it cannot parse a location.
        _set_ci(monkeypatch, lambda: True)
        outputs = [self._report("statusValid", "v1"), ""]
        rc, seen = self._run(monkeypatch, outputs, {"schema_locations": ["{{"]})
        assert rc == 1
        assert seen == [[self._K8S], [self._K8S, "{{"]]

    @pytest.mark.parametrize(
        ("mode", "ci", "rc"),
        [("blocking", True, 1), ("blocking", False, 1), ("warn", True, 0)],
    )
    def test_a_failed_crd_fetch_keeps_what_the_first_run_found(
        self, monkeypatch: pytest.MonkeyPatch, mode: str, ci: bool, rc: int
    ) -> None:
        def _fail(_versions: object) -> None:
            raise k8s_schemas.SchemaFetchError("could not fetch X")

        reported: list[int] = []
        monkeypatch.setattr(k8s_schemas, "crds", _fail)
        monkeypatch.setattr(
            fdg, "surface", lambda _t, found, **_: reported.append(len(found))
        )
        _set_ci(monkeypatch, lambda: ci)
        bad, unknown = (
            json.loads(self._report(*r))["resources"]
            for r in (("statusInvalid", "v1"), ("statusSkipped", "a.io/v1"))
        )
        first = json.dumps({"resources": [*bad, *unknown]})
        assert self._run(monkeypatch, [first], {"mode": mode})[0] == rc
        assert reported == [1]

    @pytest.mark.parametrize(
        ("status", "rc"),
        [("statusValid", 0), ("statusSkipped", 0), ("statusInvalid", 1)],
    )
    def test_a_skipped_kind_is_checked_against_the_catalogue_then_the_extras(
        self, monkeypatch: pytest.MonkeyPatch, status: str, rc: int
    ) -> None:
        outputs = [self._report(s, "a.io/v1") for s in ("statusSkipped", status)]
        extra = {"schema_locations": ["/my/crds"]}
        got, seen = self._run(monkeypatch, outputs, extra)
        assert got == rc
        assert seen == [[self._K8S], [self._K8S, "/crds/['a.io/v1']", "/my/crds"]]

    @pytest.mark.parametrize("which", ["kubernetes", "crds"])
    @pytest.mark.parametrize(
        ("mode", "ci", "rc"),
        [("blocking", True, 1), ("blocking", False, 0), ("warn", True, 0)],
    )
    def test_a_failed_fetch_is_one_line_and_no_verdict(
        self,
        monkeypatch: pytest.MonkeyPatch,
        which: str,
        mode: str,
        ci: bool,
        rc: int,
    ) -> None:
        def _fail(*_a: object, **_k: object) -> str:
            raise k8s_schemas.SchemaFetchError("could not fetch X")

        warned: list[str] = []
        monkeypatch.setattr(k8s_schemas, which, _fail)
        monkeypatch.setattr(fdg, "warn", warned.append)
        _set_ci(monkeypatch, lambda: ci)
        skipped = [self._report("statusSkipped", "a.io/v1")]
        assert self._run(monkeypatch, skipped, {"mode": mode})[0] == rc
        assert warned == ["  kubeconform: could not fetch X"]


@pytest.mark.usefixtures("no_schema_fetch")
class TestRun:
    def test_no_manifests_skips(self) -> None:
        assert kubeconform.run([], _cfg()) == 0

    def test_disabled(self) -> None:
        assert (
            kubeconform.run(
                [Path("a.yaml")], _cfg({"quality": {"kubeconform": "disabled"}})
            )
            == 0
        )

    def test_blocking_fails_on_invalid(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _stub(
            monkeypatch,
            json.dumps(
                {
                    "resources": [
                        {
                            "filename": "a",
                            "kind": "X",
                            "status": "statusInvalid",
                            "msg": "m",
                        }
                    ]
                }
            ),
        )
        assert kubeconform.run([Path("a.yaml")], _cfg()) == 1

    def test_valid_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _stub(
            monkeypatch,
            json.dumps(
                {"resources": [{"filename": "a", "kind": "X", "status": "statusValid"}]}
            ),
        )
        assert kubeconform.run([Path("a.yaml")], _cfg()) == 0

    def test_warn_never_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _stub(
            monkeypatch,
            json.dumps(
                {
                    "resources": [
                        {
                            "filename": "a",
                            "kind": "X",
                            "status": "statusInvalid",
                            "msg": "m",
                        }
                    ]
                }
            ),
        )
        assert (
            kubeconform.run(
                [Path("a.yaml")], _cfg({"quality": {"kubeconform": "warn"}})
            )
            == 0
        )

    def test_missing_tool_blocks_in_ci(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(kubeconform, "ci_binary", lambda _name: None)
        _set_ci(monkeypatch, lambda: True)
        assert kubeconform.run([Path("a.yaml")], _cfg()) == 1

    def test_missing_tool_warn_skips_locally(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(kubeconform, "ci_binary", lambda _name: None)
        _set_ci(monkeypatch, lambda: False)
        assert kubeconform.run([Path("a.yaml")], _cfg()) == 0

    def test_tool_error_blocks_in_ci(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Non-zero exit with no parseable resources = a tool error (bad schema
        # location, unreadable input), not "all valid" - blocking gate fails.
        monkeypatch.setattr(
            kubeconform, "ci_binary", lambda _name: "/usr/bin/kubeconform"
        )
        monkeypatch.setattr(
            fdg,
            "run_cmd",
            lambda *a, **k: SimpleNamespace(stdout="", returncode=2),
        )
        _set_ci(monkeypatch, lambda: True)
        assert kubeconform.run([Path("a.yaml")], _cfg()) == 1

    def test_exec_oserror_does_not_crash(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            kubeconform, "ci_binary", lambda _name: "/usr/bin/kubeconform"
        )

        def _boom(*a, **k):  # noqa: ANN002, ANN003
            raise OSError("exec failed")

        monkeypatch.setattr(fdg, "run_cmd", _boom)
        _set_ci(monkeypatch, lambda: False)
        assert kubeconform.run([Path("a.yaml")], _cfg()) == 0
