"""Optional module lifecycle and generated agent contract; no live Docker changes."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_generated_guidance_enabled_and_disabled():
    # Load through the normal stdlib-only library namespace.
    import sys

    sys.path.insert(0, str(ROOT / "docker/rootfs/usr/local/lib"))
    from orcan.reconcile import executor_guidance

    assert "DISABLED" in executor_guidance(False)
    enabled = executor_guidance(True)
    for text in [
        "ENABLED",
        "doctor",
        "submit --repo",
        "listen --after",
        "next_offset",
        "1 hour",
        "exact SHA",
        "pytest",
        "sbt",
        "Gradle",
        "--junitxml {junit}",
        "profile's junit globs",
        "real exit code",
        "missing XML or zero tests",
        "Do not fetch full logs or passed-case output after success",
        "Set require_junit=true",
        "without\nattaching raw mixed output",
        "1..10 workers",
        "ORCAN_AGENT_INSTANCE_ID",
        "use --notify-tmux",
        '--tmux-instance "$ORCAN_AGENT_INSTANCE_ID"',
        "Without a wrapper instance, keep the standard adapters below",
        "before enqueueing, with no fallback",
        "Claude uses only --notify-tmux in Orcan",
        "do not configure an MCP channel",
        "Do not add .orcan or executor",
        "scaffolds them outside the project",
        "Submission freezes the selected procedure",
    ]:
        assert text in enabled


@pytest.mark.integration
@pytest.mark.parametrize(
    ("enabled", "split", "workers"),
    [
        pytest.param("0", "0", "3", id="disabled"),
        pytest.param("1", "0", "1", id="one-worker"),
        pytest.param("1", "0", "3", id="default-pool"),
        pytest.param("1", "0", "10", id="largest-pool"),
        pytest.param("1", "1", "1", id="split-lanes"),
    ],
)
def test_supervisor_only_installs_module_when_enabled(
    tmp_path, enabled, split, workers
):
    result = subprocess.run(
        ["bash", str(ROOT / "docker/rootfs/usr/local/bin/orcan-supervisord")],
        env={
            **os.environ,
            "ORCAN_REDIS_ENABLED": enabled,
            "ORCAN_EXECUTOR_SPLIT_LANES": split,
            "ORCAN_EXECUTOR_WORKERS": workers,
            "ORCAN_SUPERVISOR_DRY_RUN": "1",
            "ORCAN_SUPERVISOR_PLUGINS_D": str(ROOT / "plugins"),
            "ORCAN_SUPERVISOR_PYTHON": sys.executable,
            "ORCAN_SUPERVISOR_STATE_D": str(tmp_path),
            "ORCAN_SUPERVISOR_CONF_D": str(
                ROOT / "docker/rootfs/etc/orcan/supervisor.d"
            ),
            "ORCAN_SUPERVISOR_CONF_TEMPLATE": str(
                ROOT / "docker/rootfs/etc/orcan/supervisord.conf"
            ),
        },
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    programs = {p.stem for p in (tmp_path / "programs").glob("*.conf")}
    expected = set()
    if enabled == "1":
        expected = {
            "executor-maintenance",
            "executor-notifications",
            "executor-redis",
            "executor-web",
            "executor-worker",
        }
        expected.update(
            f"executor-worker-{slot}" for slot in range(2, int(workers) + 1)
        )
        if split == "1":
            expected.update({"executor-worker-heavy", "executor-worker-light"})
    assert {
        program for program in programs if program.startswith("executor-")
    } == expected
    assert "cache-maintenance" in programs
    assert "keepalive" in programs


@pytest.mark.integration
def test_public_help_is_available_without_docker():
    result = subprocess.run(
        ["bash", str(ROOT / "bin/orcan"), "executor", "help"],
        check=False,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    for text in [
        "submit",
        "doctor",
        "artifacts",
        "logs",
        "--with-redis",
        "No manual uv",
        "--notify-codex-thread",
        "deliveries",
        "stats",
    ]:
        assert text in result.stdout


@pytest.mark.integration
@pytest.mark.parametrize(
    'bind, host',
    [('127.0.0.1', '127.0.0.1'), ('::1', '[::1]'), ('0.0.0.0', 'localhost')],
)
def test_dashboard_url_uses_its_own_bind_and_port(bind, host):
    result = subprocess.run(
        ["bash", "-c", 'source cli/lib/runtime.sh; orcan_executor_url'],
        cwd=ROOT, check=False, text=True, capture_output=True,
        env={**os.environ, 'ORCAN_EXECUTOR_BIND': bind, 'ORCAN_EXECUTOR_PORT': '8877',
             'TTYD_BIND': '127.0.0.2'},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"http://{host}:8877"


@pytest.mark.integration
@pytest.mark.parametrize("workers,split", [("0", "0"), ("11", "0"), ("2", "1")])
def test_redis_package_rejects_invalid_pools_before_installing_programs(
    tmp_path, workers, split
):
    result = subprocess.run(
        ["bash", str(ROOT / "docker/rootfs/usr/local/bin/orcan-supervisord")],
        env={
            **os.environ,
            "ORCAN_REDIS_ENABLED": "1",
            "ORCAN_EXECUTOR_SPLIT_LANES": split,
            "ORCAN_EXECUTOR_WORKERS": workers,
            "ORCAN_SUPERVISOR_DRY_RUN": "1",
            "ORCAN_SUPERVISOR_STATE_D": str(tmp_path),
            "ORCAN_SUPERVISOR_CONF_D": str(
                ROOT / "docker/rootfs/etc/orcan/supervisor.d"
            ),
            "ORCAN_SUPERVISOR_CONF_TEMPLATE": str(
                ROOT / "docker/rootfs/etc/orcan/supervisord.conf"
            ),
            "ORCAN_SUPERVISOR_PLUGINS_D": str(ROOT / "plugins"),
            "ORCAN_SUPERVISOR_PYTHON": sys.executable,
        },
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert not list((tmp_path / "programs").glob("executor-*.conf"))


@pytest.mark.integration
def test_storage_plan_uses_selected_instance_without_redis(tmp_path):
    result = subprocess.run(
        [
            "bash",
            "-ec",
            """
            source "$ORCAN_CLI_DIR/commands/storage.sh"
            orcan_require_running_container() { printf '%s' orcan-sample; }
            docker() { printf '%s\\n' "$@"; }
            orcan_cmd_storage plan
            """,
        ],
        env={"ORCAN_CLI_DIR": str(ROOT / "cli"), "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.splitlines() == [
        "exec", "-i", "orcan-sample", "orcan-executor", "storage", "plan"
    ]
