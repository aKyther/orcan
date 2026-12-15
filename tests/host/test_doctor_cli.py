"""Readiness and exit status through the public doctor command."""

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "stage,daemon,verdict,next_step",
    [
        ("fresh", "up", "Ready for setup", "orcan init"),
        ("fresh", "down", "Blocked", "Start Docker or restore daemon access"),
        ("init", "up", "Ready for setup", "orcan sync"),
        ("truncated", "up", "Repair needed", "orcan sync"),
        ("null", "up", "Repair needed", "orcan sync"),
        ("bad-workspaces", "up", "Repair needed", "orcan sync"),
        ("sync", "up", "Ready for setup", "orcan setup"),
        ("build", "up", "Ready for setup", "orcan up"),
        ("running", "up", "Ready to enter", "orcan enter"),
    ],
)
def test_doctor_readiness(tmp_path, stage, daemon, verdict, next_step):
    home = tmp_path / "config"
    data = tmp_path / "data"
    invalid_runtime = {"truncated": "{", "null": "null", "bad-workspaces": '{"workspaces":{}}'}
    repair = stage in invalid_runtime
    config = home / ("alternate config.json" if repair else "orcan.config.json")
    if stage != "fresh":
        home.mkdir()
        config.write_text('{"workspaces":[]}')
    if repair or stage in {"sync", "build", "running"}:
        mounts = home / "mounts"
        mounts.mkdir()
        runtime = mounts / "runtime-config.json"
        runtime.write_text(invalid_runtime.get(stage, '{"workspaces":[]}'))
        (mounts / "compose-projects.generated.yml").write_text("services: {}\n")
    fixture = tmp_path / "docker-fixture.sh"
    fixture.write_text(
        """docker() {
    case "$1 $2" in
        'compose version') echo 2.40 ;;
        'info --format') [[ "$TEST_DAEMON" == up ]] ;;
        'ps -q') if [[ "$TEST_STAGE" == running ]]; then echo test-container; fi ;;
        'image inspect') [[ "$TEST_STAGE" == build || "$TEST_STAGE" == running ]] ;;
        'run --rm') echo '{"codex":true}' ;;
        *) return 1 ;;
    esac
}
"""
    )
    base_env = os.environ | {
        "HOME": str(tmp_path),
        "PATH": f"{ROOT / 'bin'}:{os.environ['PATH']}",
        "ORCAN_CONFIG_FILE": "",
        "ORCAN_RUNTIME_DIR": "",
        "ORCAN_NAMED_INSTANCE": "",
        "CONFIG": "",
        "BASH_ENV": str(fixture),
        "TEST_STAGE": stage,
        "TEST_DAEMON": daemon,
    }
    result = subprocess.run(
        [ROOT / "bin/orcan", "doctor"],
        cwd=tmp_path,
        env=base_env | {
            "ORCAN_HOME": str(home),
            "ORCAN_DATA": str(data),
            "CONFIG": str(config) if repair else "",
        },
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"Readiness: {verdict}" in result.stdout
    suggested = next(
        line.removeprefix("Next step: ")
        for line in result.stdout.splitlines()
        if line.startswith("Next step: ")
    )
    assert next_step in suggested
    assert "Workspace mapping" in result.stdout
    if stage == "fresh":
        assert "TODO config file" in result.stdout
    if repair:
        replay = subprocess.run(
            ["bash", "-c", suggested],
            cwd="/tmp",
            env={**base_env, "ORCAN_HOME": "", "ORCAN_DATA": ""},
            capture_output=True,
            text=True,
            check=False,
        )
        assert replay.returncode == 0, replay.stdout + replay.stderr
        assert json.loads(runtime.read_text())["workspaces"] == []
        assert not (home / "orcan.config.json").exists()
