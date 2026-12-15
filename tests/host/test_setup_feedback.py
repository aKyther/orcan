"""CLI setup failures must remain failures; all external boundaries are fixtures."""

import os
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration


@pytest.fixture
def shell(tmp_path):
    with tempfile.TemporaryDirectory(
        prefix=".orcan-test.setup-", dir=ROOT
    ) as executable:
        runtime = Path(executable) / "sync-runtime.sh"
        runtime.write_text("#!/bin/sh\necho prepared-fixture-runtime\n")
        runtime.chmod(0o700)
        common = r"""
source cli/commands/sync.sh
source cli/commands/init.sh
orcan_info(){ printf '%s\n' "$*"; }
orcan_warn(){ printf 'WARN %s\n' "$*" >&2; }
orcan_ok(){ printf 'OK %s\n' "$*"; }
orcan_require_python(){ :; }
orcan_require_docker(){ return "${DOCKER_MISSING:-0}"; }
orcan_config_path(){ return 1; }
orcan_load_config(){ :; }
orcan_container_name(){ printf fixture; }
orcan_image_agents_manifest(){ printf '{}'; }
orcan_host_python(){
 case "$1" in
  */reconcile-host.py) printf 'host fixture diagnostic\n'; return "${HOST_CODE:-0}";;
  */context_tui.py|*/config-wizard.py) printf 'editor: %s\n' "${1##*/}"; return "${EDITOR_CODE:-0}";;
  */config-show.py) printf 'configuration summary\n';;
  *) :;;
 esac
}
docker(){
 case "$1" in
  ps) [ "${DOCKER_PS_CODE:-0}" = 0 ] || return "$DOCKER_PS_CODE"; [ "${RUNNING:-1}" = 0 ] || printf fixture;;
  exec) printf 'live fixture diagnostic\n'; return "${LIVE_CODE:-0}";;
 esac
}
"""

        def run(command, **environment):
            return subprocess.run(
                ["bash", "-c", common + command],
                cwd=ROOT,
                env={
                    **os.environ,
                    "ORCAN_HOME": str(tmp_path / "home"),
                    "ORCAN_RUNTIME_DIR": str(tmp_path / "home/mounts"),
                    "ORCAN_CONFIG_FILE": str(tmp_path / "home/orcan.config.json"),
                    "ORCAN_ROOT": str(ROOT),
                    "ORCAN_SCRIPTS": executable,
                    **environment,
                },
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )

        yield run


def test_public_help_points_to_setup_and_session_help(tmp_path):
    result = subprocess.run(
        [str(ROOT / "bin/orcan"), "--help"],
        cwd=ROOT,
        env={
            **os.environ,
            "ORCAN_HOME": str(tmp_path / "home"),
            "ORCAN_CONFIG_FILE": str(tmp_path / "home/orcan.config.json"),
            "ORCAN_RUNTIME_DIR": str(tmp_path / "mounts"),
        },
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    commands = {
        line.split()[0] for line in result.stdout.splitlines() if line.startswith("  ")
    }
    assert {"doctor", "init", "sync", "build", "up", "enter", "down"} <= commands
    assert "/getting-started/quickstart/" in result.stdout
    assert "/reference/cli/" in result.stdout
    assert not (tmp_path / "mounts").exists()


@pytest.mark.parametrize(
    "mode,editor,code",
    [
        pytest.param("", "context_tui.py", 1, id="tui-error"),
        pytest.param("", "context_tui.py", 130, id="tui-cancelled"),
        pytest.param(" --cli", "config-wizard.py", 7, id="cli-error"),
        pytest.param(" --cli", "config-wizard.py", 130, id="cli-cancelled"),
    ],
)
def test_init_stops_on_editor_error_or_cancellation(shell, mode, editor, code):
    result = shell("orcan_cmd_init" + mode, EDITOR_CODE=str(code))
    cancelled = code == 130
    assert result.returncode == (0 if cancelled else code)
    assert ("cancelled" in result.stdout) is cancelled
    assert ("workspace editor failed" in result.stderr) is not cancelled
    assert "init done" not in result.stdout
    assert f"editor: {editor}" in result.stdout
    assert "configuration summary" not in result.stdout


def test_failed_host_reconcile_propagates_exit_and_keeps_final_diagnostics(shell):
    result = shell(
        "orcan_host_python(){ printf 'detail-%s\\n' {1..40}; return 7; }; orcan_cmd_sync"
    )
    assert result.returncode == 7
    details = [line for line in result.stderr.splitlines() if line.startswith("detail-")]
    assert details == [f"detail-{number}" for number in range(21, 41)]
    assert "sync complete" not in result.stdout
    assert "live fixture diagnostic" not in result.stdout
    assert "down &&" not in result.stderr


def test_failed_live_reconcile_reports_partial_state_and_propagates_exit(shell):
    result = shell("orcan_cmd_sync", LIVE_CODE="9")
    assert result.returncode == 9
    assert "live fixture diagnostic" in result.stderr
    assert "host workspace reconcile complete" in result.stdout
    assert "sync complete" not in result.stdout
    assert "down &&" not in result.stderr


def test_docker_state_failure_is_not_a_stopped_container(shell):
    result = shell("orcan_cmd_sync", DOCKER_PS_CODE="4")
    assert result.returncode != 0
    assert "could not be checked" in result.stderr
    assert "container not running" not in result.stdout


@pytest.mark.parametrize("running", ["0", "1"])
def test_success_distinguishes_prepared_metadata_and_live_runtime(shell, running):
    result = shell("orcan_cmd_sync", RUNNING=running)
    assert result.returncode == 0, result.stderr
    assert "sync complete" in result.stdout
    assert "orcan up --plan" in result.stdout
    assert ("live reconcile complete" in result.stdout) == (running == "1")
    assert "down && orcan up" not in result.stdout


def test_manifest_probe_forbids_implicit_pulls(tmp_path):
    calls = tmp_path / "calls"
    result = subprocess.run(
        [
            "bash",
            "-c",
            'source cli/lib/image.sh; docker(){ printf "%s\\n" "$@" > "$CALLS"; return 1; }; orcan_image_agents_manifest fixture:missing',
        ],
        cwd=ROOT,
        env={**os.environ, "CALLS": str(calls)},
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert result.returncode == 0
    assert "--pull=never" in calls.read_text().splitlines()


def test_missing_image_metadata_is_visible_without_blocking_host_preparation(shell):
    result = shell("orcan_image_agents_manifest(){ :; }; orcan_cmd_sync", RUNNING="0")
    assert result.returncode == 0, result.stderr
    assert "installed clients were not confirmed" in result.stdout
    assert "host workspace reconcile complete" in result.stdout
