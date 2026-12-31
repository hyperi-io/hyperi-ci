# Project:   HyperI CI
# File:      tests/unit/test_runner_record_action.py
# Purpose:   The runner-record composites upload the file the memory watch writes
#
# License:   BUSL-1.1 - HYPERI PTY LIMITED
# Copyright: (c) 2026 HYPERI PTY LIMITED
"""The runner-record composites carry the test record off a runner (issue #1294)."""

import shutil
from pathlib import Path

import pytest
import yaml

from hyperi_ci.common import run_cmd
from hyperi_ci.memwatch import RECORD_FILE

_ACTIONS = Path(__file__).parent.parent.parent / ".github" / "actions"
_BEAT = "hyperi-io/hyperi-ci/.github/actions/runner-record-beat@main"


def _steps(action: str) -> list[dict]:
    path = _ACTIONS / action / "action.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["runs"]["steps"]


def test_every_upload_takes_the_watch_file_and_never_fails_the_job() -> None:
    uploads = [s for s in _steps("runner-record-beat") if "uses" in s]
    assert [s["with"]["name"][-2:] for s in uploads] == ["-a", "-b"]
    for step in uploads:
        assert step["uses"].startswith("actions/upload-artifact@")
        assert step["continue-on-error"] is True
        assert step["with"]["path"] == f"${{{{ runner.temp }}}}/{RECORD_FILE}"
        assert step["with"]["if-no-files-found"] == "ignore"
        # Without it every upload after the first pair fails on the taken name.
        assert step["with"]["overwrite"] is True


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("stopped", [True, False])
@pytest.mark.parametrize("first", [0, 2])
def test_the_stop_file_ends_a_wait_and_skips_its_upload(
    tmp_path: Path, first: int, stopped: bool
) -> None:
    wait, upload = _steps("runner-record-beat")[first : first + 2]
    output = tmp_path / "output"
    output.touch()
    if stopped:
        (tmp_path / "hyperci-test-record.stop").touch()
    slept = tmp_path / "slept"
    slept.touch()
    assert wait["env"] == {"SECONDS_TO_WAIT": "${{ inputs.seconds }}"}
    # A sleep that only counts, so a wait nothing stops runs out at once.
    run_cmd(
        ["bash", "-e", "-c", f"sleep() {{ echo $1 >> '{slept}'; }}\n{wait['run']}"],
        env={
            "RUNNER_TEMP": str(tmp_path),
            "GITHUB_OUTPUT": str(output),
            "SECONDS_TO_WAIT": "30",
        },
    )
    naps = slept.read_text(encoding="utf-8").split()
    assert sum(int(n) for n in naps) == (0 if stopped else 30)
    assert output.read_text(encoding="utf-8") == ("stopped=true\n" if stopped else "")
    assert upload["if"] == f"steps.{wait['id']}.outputs.stopped != 'true'"


def test_the_beats_cover_the_first_hour_and_start_close_together() -> None:
    steps = _steps("runner-record")
    assert {s["uses"] for s in steps} == {_BEAT}
    assert {s["with"]["name"] for s in steps} == {"${{ inputs.name }}"}
    waits = [int(s["with"].get("seconds", 120)) for s in steps]
    assert waits == [30] * 5 + [120] * 14
    assert sum(waits) * 2 >= 3600


def test_the_rust_tests_run_beside_the_record_and_always_end_it() -> None:
    """A step that never ends the record holds the job open for the hour."""
    path = _ACTIONS.parent / "workflows" / "rust-ci.yml"
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    steps = jobs["test"]["steps"]
    names = [s.get("name") for s in steps]
    record = steps[names.index("Keep a test record off the runner")]
    stop = steps[names.index("Stop the test record")]
    assert record["background"] is True
    assert record["continue-on-error"] is True
    assert "job.check_run_id" in record["with"]["name"]
    assert stop["if"] == f"always() && {record['if']}"
    assert stop["continue-on-error"] is True
    assert stop["working-directory"] == "${{ runner.temp }}"
    assert stop["run"] == "touch hyperci-test-record.stop"
    ran = [i for i, n in enumerate(names) if n and n.startswith("Run tests")]
    assert steps.index(record) < min(ran) < max(ran) < steps.index(stop)
