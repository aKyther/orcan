"""Exercise the setup report through the public host command."""

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration


@pytest.fixture
def setup_cli(tmp_path):
    guard = tmp_path / "docker-fixture.sh"
    guard.write_text(
        """docker() {
    case "$1 $2" in
        'info --format') [[ "${TEST_DOCKER:-available}" == available ]] ;;
        'compose version') [[ "${TEST_COMPOSE:-available}" == available ]] ;;
        'image inspect')
            [[ "$3" == --format && "$4" == '{{json .Config.Labels}}' ]] || return 99
            [[ "${TEST_IMAGE:-present}" == present ]] || return 1
            printf '%s\n' "${TEST_IMAGE_LABELS:-null}"
            ;;
        'inspect --type')
            [[ "$5" == '{{.State.Status}}' ]] || return 99
            printf '%s\n' "${TEST_CONTAINER:-exited}"
            ;;
        *) printf '%s\n' "$*" >>"$TEST_DOCKER_UNEXPECTED"; return 99 ;;
    esac
}
"""
    )
    home = tmp_path / "config"
    data = tmp_path / "data"

    def run(*args, expected_status=0, **overrides):
        result = subprocess.run(
            [str(ROOT / "bin/orcan"), *args],
            cwd=tmp_path,
            env=os.environ
            | {
                "ORCAN_HOME": str(home),
                "ORCAN_DATA": str(data),
                "ORCAN_CONFIG_FILE": str(home / "orcan.config.json"),
                "ORCAN_RUNTIME_DIR": "",
                "ORCAN_WORKSPACES_DIR": "",
                "ORCAN_PROJECTS_ROOT": "",
                "ORCAN_CACHE_DIR": "",
                "ORCAN_NAMED_INSTANCE": "",
                "ORCAN_INSTANCE": "",
                "CONFIG": "",
                "BASH_ENV": str(guard),
                "TEST_DOCKER_UNEXPECTED": str(tmp_path / "unexpected-docker-command"),
            }
            | overrides,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == expected_status, result.stderr
        return result.stderr if expected_status else result.stdout

    yield run, home, data
    assert not (tmp_path / "unexpected-docker-command").exists()


def test_fresh_setup_reports_planned_paths_without_creating_them(setup_cli, tmp_path):
    run, home, data = setup_cli
    bytecode = tmp_path / "bytecode"
    output = run(
        "setup", TEST_DOCKER="unavailable",
        PYTHONPYCACHEPREFIX=str(bytecode), PYTHONDONTWRITEBYTECODE="",
    )
    assert str(home / "orcan.config.json") in output
    assert str(data / "sandbox") in output
    assert str(data / "sandbox" / ".worktrees") in output
    assert "Configuration file missing" in output
    assert "orcan init" in output
    assert not home.exists()
    assert not data.exists()
    assert not bytecode.exists()


@pytest.mark.parametrize(
    "prepared,overrides,status,next_step",
    [
        (False, {}, "runtime files missing", "orcan sync"),
        (True, {"TEST_DOCKER": "unavailable"}, "Docker unavailable", "orcan doctor"),
        (
            True,
            {"TEST_COMPOSE": "unavailable"},
            "Docker Compose unavailable",
            "orcan doctor",
        ),
        (True, {"TEST_IMAGE": "missing"}, "image missing", "orcan build --agent codex"),
        (True, {}, "Configured; container stopped", "orcan up"),
        (True, {"TEST_CONTAINER": "running"}, "Configured and running", "orcan enter"),
        (
            True,
            {"TEST_CONTAINER": "paused"},
            "Configured; container paused",
            "docker unpause orcan-1",
        ),
        (
            True,
            {"TEST_CONTAINER": "restarting"},
            "Configured; container restarting",
            "orcan status",
        ),
    ],
)
def test_configured_setup_reports_state_and_next_step(
    setup_cli, prepared, overrides, status, next_step
):
    run, home, _ = setup_cli
    home.mkdir()
    (home / "orcan.config.json").write_text('{"workspaces":[]}')
    mounts = home / "mounts"
    if prepared:
        mounts.mkdir()
        (mounts / "runtime-config.json").write_text('{"workspaces":[]}')
        (mounts / "compose-projects.generated.yml").write_text("services: {}\n")

    output = run("setup", **overrides)
    assert status in output
    assert next_step in output
    assert "orcan settings" in output
    assert "orcan init" in output
    assert mounts.exists() == prepared


def test_missing_image_build_uses_saved_agent_selection(setup_cli):
    run, home, _ = setup_cli
    mounts = home / "mounts"
    mounts.mkdir(parents=True)
    (home / "orcan.config.json").write_text('{"build":{"agents":["claude"]}}')
    (mounts / "runtime-config.json").write_text('{"workspaces":[]}')
    (mounts / "compose-projects.generated.yml").write_text("services: {}\n")

    output = run("setup", TEST_IMAGE="missing")
    next_step = next(line for line in output.splitlines() if "Next step" in line)
    assert next_step.endswith("orcan build")


@pytest.mark.parametrize(
    "labels,complete,running,summary,next_step",
    [
        (None, False, False, "unknown (agent labels unavailable)", "orcan up"),
        (
            {"codex": "1"},
            False,
            False,
            "unknown (agent labels unavailable)",
            "orcan up",
        ),
        (
            {"codex": "1", "claude": "true"},
            True,
            False,
            "claude, codex (includes configured agents)",
            "orcan up",
        ),
        ({}, True, False, "none (missing configured: codex)", "orcan build"),
        ({}, True, True, "none (missing configured: codex)", "orcan enter"),
    ],
)
def test_setup_reports_local_image_agents(
    setup_cli, labels, complete, running, summary, next_step
):
    run, home, _ = setup_cli
    mounts = home / "mounts"
    mounts.mkdir(parents=True)
    (home / "orcan.config.json").write_text(
        '{"workspaces":[],"build":{"agents":["codex"]}}'
    )
    (mounts / "runtime-config.json").write_text('{"workspaces":[]}')
    (mounts / "compose-projects.generated.yml").write_text("services: {}\n")
    if complete:
        labels = (
            dict.fromkeys(("cursor", "claude", "codex", "gemini", "copilot"), "0")
            | labels
        )
    if labels is not None:
        labels = {f"io.orcan.agent.{name}": value for name, value in labels.items()}
    output = run(
        "setup",
        TEST_IMAGE_LABELS=json.dumps(labels),
        TEST_CONTAINER="running" if running else "exited",
    )
    assert f"Image agents      {summary}" in output
    assert next_step in next(
        line for line in output.splitlines() if "Next step" in line
    )


def test_named_setup_uses_config_override_and_detects_stale_runtime(
    setup_cli, tmp_path
):
    run, home, data = setup_cli
    custom = tmp_path / "custom config.json"
    mounts = tmp_path / "custom-runtime"
    workspaces = tmp_path / "custom-workspaces"
    custom.write_text(
        json.dumps(
            {
                "workspaces": [],
                "runtime_root": str(mounts),
                "workspaces_root": str(workspaces),
            }
        )
    )
    os.utime(custom, (100, 100))
    mounts.mkdir()
    for name in ("runtime-config.json", "compose-projects.generated.yml"):
        artifact = mounts / name
        artifact.write_text("{}")
        os.utime(artifact, (50, 50))

    output = run(
        "--instance",
        "daily",
        "setup",
        ORCAN_INSTANCES_ROOT=str(home),
        CONFIG=custom.name,
    )
    assert str(custom) in output
    assert str(workspaces) in output
    assert str(mounts) in output
    assert str(data / "sandbox" / ".worktrees" / "instances" / "daily") in output
    assert "Configuration changed since the last sync" in output
    prefix = (
        f"CONFIG={tmp_path}/custom\\ config.json ORCAN_DATA={data} "
        f"ORCAN_INSTANCES_ROOT={home} orcan --instance daily"
    )
    assert f"{prefix} sync" in output
    assert f"{prefix} settings" in output
    (workspace_row,) = (
        line
        for line in output.splitlines()
        if line.strip().startswith("Workspaces menu")
    )
    assert workspace_row.split("Workspaces menu", 1)[1].strip() == f"{prefix} settings"
    assert not (home / "instances").exists()


@pytest.mark.parametrize(
    "named,custom_config", [(False, False), (False, True), (True, True)]
)
def test_copied_setup_command_selects_same_config_in_new_shell(
    setup_cli, tmp_path, named, custom_config
):
    run, _, _ = setup_cli
    home = tmp_path / "custom home"
    projects = tmp_path / "managed projects"
    runtime = tmp_path / "generated runtime"
    other_cwd = tmp_path / "elsewhere"
    other_cwd.mkdir()
    if named:
        instance = ("--instance", "daily")
        selected = home / "instances" / "daily" / "orcan.config.json"
        selector = {"ORCAN_INSTANCES_ROOT": home.name}
    else:
        instance = ()
        selected = home / "orcan.config.json"
        selector = {"ORCAN_HOME": home.name, "ORCAN_CONFIG_FILE": ""}
    if custom_config:
        selected = tmp_path / "separate configuration.json"
        selector["CONFIG"] = selected.name
    selected.parent.mkdir(parents=True, exist_ok=True)
    selected.write_text('{"workspaces":[]}')
    original = run(
        *instance,
        "setup",
        **selector,
        ORCAN_PROJECTS_ROOT=str(projects),
        ORCAN_RUNTIME_DIR=str(runtime),
    )
    command = next(
        line.strip().removeprefix("Next step").strip()
        for line in original.splitlines()
        if line.strip().startswith("Next step")
    )
    # Execute the copied shell text with a read-only probe in place of sync.
    result = subprocess.run(
        [
            "bash",
            "-c",
            (
                'orcan() { [[ "${@: -1}" == sync ]] || return 2; '
                '"$ORCAN_TEST_CLI" "${@:1:$#-1}" setup; }; eval "$1"'
            ),
            "copy-test",
            command,
        ],
        cwd=other_cwd,
        env={
            "HOME": str(other_cwd),
            "PATH": os.environ["PATH"],
            "ORCAN_TEST_CLI": str(ROOT / "bin/orcan"),
        },
        capture_output=True,
        text=True,
        check=True,
    )

    def row(report, label):
        return next(
            line.strip()
            for line in report.splitlines()
            if line.strip().startswith(f"{label}  ")
        )

    for label in (
        "Configuration",
        "Config directory",
        "Data",
        "Managed projects",
        "Runtime files",
    ):
        assert row(original, label) == row(result.stdout, label)


def test_missing_override_explains_how_to_return_to_default_config(setup_cli, tmp_path):
    run, home, _ = setup_cli
    output = run("setup", CONFIG="missing.json")
    assert str(tmp_path / "missing.json") in output
    assert "Restore the selected file, or clear the config override and run " in output
    assert f"ORCAN_HOME={home} orcan init" in output
    assert not home.exists()


def test_config_directory_is_reported_as_the_wrong_file_type(setup_cli, tmp_path):
    run, home, _ = setup_cli
    selected = tmp_path / "settings-directory"
    selected.mkdir()
    error = run("setup", CONFIG=selected.name, expected_status=1)
    assert "selected configuration path must be a regular JSON file" in error
    assert str(selected) in error
    assert not home.exists()


def test_invalid_active_config_is_reported_without_rewriting_it(setup_cli, tmp_path):
    run, home, _ = setup_cli
    selected = tmp_path / "broken.json"
    broken = b'{"workspaces":'
    selected.write_bytes(broken)
    error = run("setup", CONFIG=selected.name, expected_status=1)
    assert str(selected) in error
    assert "invalid JSON" in error
    assert selected.read_bytes() == broken
    assert not home.exists()


@pytest.mark.parametrize("runtime", ['{"incomplete":', '{"workspaces": [null]}'])
def test_invalid_runtime_still_reports_paths_and_sync(setup_cli, runtime):
    run, home, _ = setup_cli
    mounts = home / "mounts"
    mounts.mkdir(parents=True)
    (home / "orcan.config.json").write_text('{"workspaces":[]}')
    (mounts / "runtime-config.json").write_text(runtime)
    (mounts / "compose-projects.generated.yml").write_text("{}")
    output = run("setup", TEST_CONTAINER="running")
    assert str(mounts) in output
    assert "Runtime configuration unreadable or invalid" in output
    assert "orcan sync" in output
    assert (mounts / "runtime-config.json").read_text() == runtime
