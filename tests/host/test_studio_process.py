"""Studio command deadlines and failure reporting."""

import sys

import pytest
import studio_process as process


def test_mutations_have_a_deadline(monkeypatch):
    seen = {}

    def run(command, **kwargs):
        seen.update(kwargs)
        return process.subprocess.CompletedProcess(command, 0, "done", "")

    monkeypatch.setattr(process.subprocess, "run", run)
    assert process.run_command(["orcan", "sync"]).stdout == "done"
    assert seen["timeout"] == process.MUTATION_TIMEOUT


def test_timeout_is_not_reported_as_rollback(monkeypatch):
    def run(command, **kwargs):
        raise process.subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(process.subprocess, "run", run)
    result = process.run_command(["git", "clone"], timeout=process.IMPORT_TIMEOUT)
    assert result.returncode == 124
    assert "not rolled back" in result.stderr
    assert "Refresh" in result.stderr


@pytest.mark.integration
def test_process_exit_and_launch_failure_have_distinct_results(tmp_path):
    command = [
        sys.executable,
        "-c",
        "import sys; print('started'); print('failed', file=sys.stderr); sys.exit(7)",
    ]
    failed = process.run_command(command)
    assert (failed.args, failed.returncode, failed.stdout, failed.stderr) == (
        command, 7, "started\n", "failed\n",
    )

    missing = str(tmp_path / "missing-program")
    unavailable = process.run_command([missing])
    assert (unavailable.args, unavailable.returncode, unavailable.stdout) == (
        [missing], 127, "",
    )
    assert missing in unavailable.stderr
