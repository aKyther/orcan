"""End-to-end tests, no broker, image, model or live repository."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "docker/rootfs/usr/local/bin/orcan-verify"
PASS = '<testsuite><testcase name="ok"/></testsuite>'


def run(root, xml, *flags, code=0, extra=""):
    script = (
        """
import sys
from pathlib import Path
assert not Path(sys.argv[1]).exists()
print("NOISE" * 100000)
print("STDERR",file=sys.stderr)
"""
        + extra
    )
    if xml is not None:
        script += f"\nPath(sys.argv[1]).write_text({xml!r})"
    script += f"\nsys.exit({code})"
    proc = subprocess.run(
        [SCRIPT, "--json", *flags, "--", sys.executable, "-c", script, "{junit}"],
        cwd=root,
        capture_output=True,
        timeout=20,
    )
    assert not proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def test_quiet_pass_and_no_persistence(repo):
    status, summary = run(repo, PASS)
    assert status == 0 and summary["status"] == "PASS"
    assert (
        summary["head"]
        == subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    )
    assert summary["dirty"] is False
    assert summary["output_bytes"] == 500008 and summary["passed"] == 1
    assert len(json.dumps(summary)) < 300
    assert "NOISE" not in str(summary)
    assert not (repo / "results.xml").exists()


@pytest.mark.parametrize(
    "xml",
    [
        None,
        "",
        "bad",
        "<other/>",
        "<testsuite/>",
        "<testsuite><testcase><skipped/></testcase></testsuite>",
    ],
)
def test_invalid_evidence_cannot_pass(tmp_path, xml):
    status, summary = run(tmp_path, xml)
    assert status == 2 and summary["status"] == "FAIL" and summary["head"] is None


def test_exit_status_and_minimum(tmp_path):
    assert run(tmp_path, PASS, code=17)[0] == 17
    assert run(tmp_path, None, code=12)[0] == 12
    assert run(tmp_path, PASS, "--minimum", "2")[0] == 2


def test_dirty_and_concurrent_change(repo):
    assert run(repo, PASS, extra="Path('new').touch()")[0] == 2
    assert run(repo, PASS)[1]["dirty"] is True


def test_xml_failure_overrides_zero_exit_and_bounds_cases(tmp_path):
    case = '<testcase name="case"><failure message="private"/></testcase>'
    status, summary = run(tmp_path, "<testsuite>" + case * 10 + "</testsuite>")
    assert status == 1 and summary["failed"] == 10
    assert len(summary["cases"]) == 3 and "private" not in str(summary)


def test_no_implicit_command_or_report(tmp_path):
    for args in ([], ["--", "touch", "marker"], ["--", "touch", "{junit}", "{junit}"]):
        assert subprocess.run([SCRIPT, *args], cwd=tmp_path, capture_output=True).returncode == 2
    assert not (tmp_path / "marker").exists()


def test_tail_is_bounded_and_only_for_failure(tmp_path):
    assert "tail" not in run(tmp_path, PASS, "--failure-tail")[1]
    result = run(tmp_path, None, "--failure-tail", code=9)[1]
    assert len(result["tail"]) == 1024 and "NOISE" in result["tail"]


def test_missing_runner(tmp_path):
    proc = subprocess.run(
        [SCRIPT, "--", "/no/such/runner", "{junit}"], cwd=tmp_path, capture_output=True
    )
    assert proc.returncode == 127 and json.loads(proc.stdout)["status"] == "FAIL"


def test_default_summary(tmp_path):
    script = f"import sys,pathlib;pathlib.Path(sys.argv[1]).write_text({PASS!r})"
    output = subprocess.check_output(
        [SCRIPT, "--", sys.executable, "-c", script, "{junit}"], cwd=tmp_path
    )
    assert output.startswith(b"PASS 1/1 0 skipped unknown ") and output.endswith(b"ms 0B\n")
