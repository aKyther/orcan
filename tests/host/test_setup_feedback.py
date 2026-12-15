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
    session_dir = tmp_path / "session"
    session_dir.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(
        prefix=".orcan-test.setup-", dir=ROOT
    ) as executable:
        runtime = Path(executable) / "sync-runtime.sh"
        runtime.write_text(
            "#!/bin/sh\necho prepared-fixture-runtime\n"
            "for arg do printf 'runtime arg: %s\\n' \"$arg\"; done\n"
        )
        runtime.chmod(0o700)
        (Path(executable) / "sync-timing.sh").symlink_to(ROOT / "scripts/repository/sync-timing.sh")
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
orcan_image_context_agents(){ printf '{}'; }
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

        def run(command, *, timeout=5, **environment):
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
                    "XDG_RUNTIME_DIR": str(session_dir),
                    **environment,
                },
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )

        yield run


@pytest.mark.parametrize(
    "mode",
    ["default", "explicit", "disabled", "zero", "leading-space", "trailing-space", "whitespace",
     "read-only", "symlink", "public", "checkout",
     "checkout-root", "writable-ancestor"],
)
def test_sync_python_cache_respects_boundaries(shell, tmp_path, mode):
    cache = tmp_path / "session" / f"orcan-python-{os.geteuid()}"
    env = {"PYTHONPYCACHEPREFIX": "", "PYTHONDONTWRITEBYTECODE": "", "ORCAN_READ_ONLY": ""}
    if mode == "explicit":
        env["PYTHONPYCACHEPREFIX"] = str(tmp_path / "custom")
    elif mode in ("disabled", "zero", "leading-space", "trailing-space", "whitespace"):
        env["PYTHONDONTWRITEBYTECODE"] = {
            "disabled": "1", "zero": "0", "leading-space": " 0",
            "trailing-space": "0 ", "whitespace": " \t",
        }[mode]
    elif mode == "read-only":
        env["ORCAN_READ_ONLY"] = "1"
    elif mode == "symlink":
        cache.symlink_to(tmp_path / "missing-target")
    elif mode == "public":
        cache.mkdir()
        cache.chmod(0o755)
    elif mode == "checkout":
        env["ORCAN_ROOT"] = str(tmp_path)
    elif mode == "checkout-root":
        cache.mkdir(mode=0o700)
        env["ORCAN_ROOT"] = str(cache)
    elif mode == "writable-ancestor":
        shared = tmp_path / "shared"
        session = shared / "session"
        session.mkdir(mode=0o700, parents=True)
        shared.chmod(0o777)
        env["XDG_RUNTIME_DIR"] = str(session)
        cache = session / cache.name

    result = shell(
        'orcan_sync_python_cache; printf "%s:%s" "$PYTHONPYCACHEPREFIX" "$PYTHONDONTWRITEBYTECODE"',
        **env,
    )
    assert result.returncode == 0, result.stderr
    if mode in ("default", "zero", "leading-space"):
        assert result.stdout == f"{cache}:{env['PYTHONDONTWRITEBYTECODE']}"
        assert cache.stat().st_mode & 0o777 == 0o700
        assert shell(
            'orcan_sync_python_cache; printf "%s" "$PYTHONPYCACHEPREFIX"', **env
        ).stdout == str(cache)
    elif mode == "explicit":
        assert result.stdout == f"{tmp_path / 'custom'}:"
        assert not cache.exists()
    else:
        assert result.stdout == f":{env['PYTHONDONTWRITEBYTECODE'] or '1'}"
        if mode == "checkout-root":
            assert list(cache.iterdir()) == []
        elif mode not in ("symlink", "public"):
            assert not cache.exists()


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
    result = shell("orcan_image_context_agents(){ :; }; orcan_cmd_sync", RUNNING="0")
    assert result.returncode == 0, result.stderr
    assert "installed clients were not confirmed" in result.stdout
    assert "host workspace reconcile complete" in result.stdout


@pytest.mark.parametrize(
    "labels,expected_run",
    [
        (
            {"cursor": "0", "claude": "0", "codex": "1", "gemini": "0", "copilot": "0"},
            False,
        ),
        ({"codex": "1"}, True),
        ({}, True),
        (None, True),
    ],
)
def test_sync_image_metadata_uses_labels_and_falls_back_for_old_images(
    tmp_path, labels, expected_run
):
    import json

    calls = tmp_path / "docker-calls"
    result = subprocess.run(
        [
            "bash",
            "-c",
            """
source cli/lib/image.sh
orcan_host_python(){ python3 "$@"; }
docker(){
    printf '%s\n' "$*" >>"$CALLS"
    case "$1" in
        image) [[ -n "$LABELS" ]] && printf '%s\n' "$LABELS" ;;
        run) printf '%s\n' '{"agents":{"codex":true}}' ;;
    esac
}
orcan_image_context_agents fixture:local
""",
        ],
        cwd=ROOT,
        env={
            **os.environ,
            "ORCAN_SCRIPTS": str(ROOT / "scripts/repository"),
            "CALLS": str(calls),
            "LABELS": json.dumps({f"io.orcan.agent.{key}": value for key, value in labels.items()})
            if labels is not None else "",
        },
        capture_output=True,
        text=True,
        timeout=5,
        check=True,
    )
    commands = calls.read_text().splitlines()
    assert commands[0].startswith("image inspect --format ")
    assert commands[1:] == (
        ["run --pull=never --rm --entrypoint cat fixture:local /etc/orcan/agents.json"]
        if expected_run
        else []
    )
    assert json.loads(result.stdout)["agents"]["codex"] is True


@pytest.mark.parametrize(
    "docker_env, expected",
    [
        ({"RUNNING": "1"}, "live reconcile complete"),
        ({"RUNNING": "0"}, "container not running"),
        ({"DOCKER_MISSING": "1"}, "Docker/Compose unavailable"),
    ],
)
def test_sync_optionally_reports_host_and_container_timings(shell, docker_env, expected):
    result = shell(
        'orcan_cmd_sync --timings --no-chown "external*" --chown-exclude "/with space"',
        **docker_env,
    )
    assert result.returncode == 0, result.stderr
    assert expected in result.stdout
    forwarded = [
        line.removeprefix("runtime arg: ")
        for line in result.stdout.splitlines()
        if line.startswith("runtime arg: ")
    ]
    assert forwarded == [
        "--no-chown", "external*", "--chown-exclude", "/with space", "--timings",
    ]
    timings = [line for line in result.stderr.splitlines() if line.startswith("sync timing:")]
    assert len(timings) == 2
    phases = ("host workspace reconcile", "container check and live reconcile")
    for line, phase in zip(timings, phases, strict=True):
        prefix = f"sync timing: {phase} "
        assert line.startswith(prefix)
        assert line.endswith(" ms")
        assert int(line[len(prefix) : -3]) >= 0
    assert "sync timing:" not in result.stdout
    plain = shell("orcan_cmd_sync", **docker_env)
    assert plain.returncode == 0, plain.stderr
    assert "sync timing:" not in plain.stderr
    assert "runtime arg:" not in plain.stdout


@pytest.mark.parametrize(
    "env, status, completed",
    [
        ({"HOST_CODE": "7"}, 7, []),
        ({"LIVE_CODE": "9"}, 9, ["host workspace reconcile"]),
    ],
)
def test_failed_sync_keeps_status_and_only_reports_completed_phases(shell, env, status, completed):
    result = shell("orcan_cmd_sync --timings", **env)
    assert result.returncode == status
    assert "sync complete" not in result.stdout
    timings = [line for line in result.stderr.splitlines() if line.startswith("sync timing:")]
    assert [line.removeprefix("sync timing: ").rsplit(" ", 2)[0] for line in timings] == completed


def test_sync_reports_all_four_phases_in_one_run(shell, tmp_path):
    result = shell(
        """mkdir -p "$ORCAN_HOME"
printf '{"workspaces": []}\n' > "$ORCAN_CONFIG_FILE"
orcan_cmd_sync --timings
""",
        timeout=30,
        ORCAN_SCRIPTS=str(ROOT / "scripts/repository"),
        ORCAN_DATA=str(tmp_path / "data"),
        ORCAN_PROJECTS_ROOT=str(tmp_path / "projects"),
    )
    assert result.returncode == 0, result.stderr
    timings = [line for line in result.stderr.splitlines() if line.startswith("sync timing:")]
    assert [line.removeprefix("sync timing: ").rsplit(" ", 2)[0] for line in timings] == [
        "runtime preparation", "data ownership", "host workspace reconcile",
        "container check and live reconcile",
    ]
    assert "sync timing:" not in result.stdout
