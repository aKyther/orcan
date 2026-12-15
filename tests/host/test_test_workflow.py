"""Regression checks for source scanning and the developer test runner."""

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
STALE_REFERENCE = (Path("scripts") / "init-project.sh").as_posix()


@pytest.fixture
def repository(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def scan(repository):
    source = (ROOT / "scripts/repository/validate.sh").read_text()
    body = source[source.index("# One scan") : source.index("if (( fail )); then")]
    return subprocess.run(
        ["bash", "-c", "set -euo pipefail\nfail=0\n" + body + "\nexit $fail"],
        cwd=repository,
        capture_output=True,
        text=True,
        check=False,
    )


def test_scan_checks_tracked_and_new_sources(repository):
    path = repository / "source.txt"
    path.write_text(STALE_REFERENCE)
    assert scan(repository).returncode == 1
    subprocess.run(["git", "add", "source.txt"], cwd=repository, check=True)
    assert scan(repository).returncode == 1
    path.write_text("current source\n")
    assert scan(repository).returncode == 0


def test_scan_excludes_even_tracked_build_output_and_secrets(repository):
    for name in [
        "studio/target/build.txt",
        "node_modules/dependency.txt",
        "dist/bundle.txt",
        "site/page.txt",
        ".venv-docs/file.txt",
        ".env",
        "secrets/test.txt",
        "test.key",
        ".ssh/test",
        "keys/test",
    ]:
        path = repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(STALE_REFERENCE)
        subprocess.run(["git", "add", name], cwd=repository, check=True)
    assert scan(repository).returncode == 0


def test_scan_does_not_treat_git_errors_as_success(tmp_path):
    assert scan(tmp_path).returncode == 1


@pytest.fixture
def runner_environment(tmp_path):
    # Do not inherit exported shell functions (including a uv wrapper), tokens
    # or startup hooks. Tests need only executables and a disposable user home.
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path / "home"),
        "LANG": "C.UTF-8",
    }


def run_runner(environment, *arguments, check=True):
    # Mock uv in the same shell so shell/PATH startup policies cannot launch
    # nested real pytest runs while testing the runner itself.
    return subprocess.run(
        [
            "/bin/bash",
            "--noprofile",
            "--norc",
            "-c",
            (
                'uv() { printf "%s\\n" "$@"; }; '
                'mktemp() { if [[ ${FAIL_MKTEMP:-0} == 1 ]]; then return 73; fi; command mktemp "$@"; }; '
                'source "$1" "${@:2}"'
            ),
            "test-runner",
            str(ROOT / "tests/host/run.sh"),
            *arguments,
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=check,
        timeout=10,
    )


@pytest.mark.parametrize("mode", ["all", "fast", "integration"])
def test_runner_forwards_module_filters_and_selection(runner_environment, mode):
    result = run_runner(
        {**runner_environment, "ORCAN_TEST_MODE": mode},
        "tests/host/test_config_io.py",
        "-k",
        "name",
    )
    assert "tests/host/test_config_io.py\n-k\nname" in result.stdout
    assert "--with\n" not in result.stdout
    arguments = result.stdout.split("\npytest\n", 1)[1].splitlines()
    temporary_base = Path(arguments[arguments.index("--basetemp") + 1])
    assert temporary_base.is_relative_to("/tmp")
    assert not temporary_base.parent.exists()
    if mode == "fast":
        assert "-m\nnot integration" in result.stdout
    elif mode == "integration":
        assert "-m\nintegration" in result.stdout
    else:
        assert "-m" not in arguments


@pytest.mark.parametrize("option", [("--basetemp", "/custom"), ("--basetemp=/custom",)])
def test_runner_skips_temp_allocation_for_explicit_basetemp(runner_environment, option):
    result = run_runner(
        {**runner_environment, "FAIL_MKTEMP": "1"},
        "tests/host/test_config_io.py",
        *option,
    )
    arguments = result.stdout.split("\npytest\n", 1)[1]
    assert arguments.split("\n==> release.sh check", 1)[0].splitlines() == [
        "-q",
        "tests/host/test_config_io.py",
        *option,
    ]


@pytest.mark.parametrize(
    "target",
    [
        (),
        ("plugins/cockpit/tests",),
        (
            str(ROOT / "plugins/cockpit/tests/test_cockpit_status.py")
            + "::test_clock_returns_hours_and_minutes",
        ),
    ],
    ids=["default", "directory", "test-node"],
)
def test_runner_installs_cockpit_dependencies_for_cockpit_targets(
    runner_environment, target
):
    result = run_runner(runner_environment, *target)
    assert f"--with\n{ROOT / 'plugins/cockpit'}\npython\n-m\npytest" in result.stdout


@pytest.mark.parametrize(
    "subprocess_coverage, message",
    [
        ("0", "Coverage: test process only"),
        ("1", "compatible source-file subprocesses"),
    ],
    ids=["process", "subprocesses"],
)
def test_coverage_runs_pytest_once_then_reports(
    runner_environment, subprocess_coverage, message
):
    result = run_runner(
        {**runner_environment, "ORCAN_SUBPROCESS_COVERAGE": subprocess_coverage},
        "--coverage",
    )
    assert result.stdout.count("pytest\n-q") == 1
    assert "coverage\nrun\n-m\npytest" in result.stdout
    assert "coverage\nerase" in result.stdout
    assert "coverage\ncombine" in result.stdout
    assert "coverage\nreport\n--show-missing" in result.stdout
    assert message in result.stdout


def test_runner_rejects_unknown_selection(runner_environment):
    result = run_runner({**runner_environment, "ORCAN_TEST_MODE": "typo"}, check=False)
    assert result.returncode == 2
    assert "Unknown ORCAN_TEST_MODE" in result.stderr
