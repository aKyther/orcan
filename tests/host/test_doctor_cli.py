"""Readiness and exit status through the public doctor command."""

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
        ("sync", "up", "Ready for setup", "orcan setup"),
        ("build", "up", "Ready for setup", "orcan up"),
        ("running", "up", "Ready to enter", "orcan enter"),
    ],
)
def test_doctor_readiness(tmp_path, stage, daemon, verdict, next_step):
    home = tmp_path / "config"
    data = tmp_path / "data"
    if stage != "fresh":
        home.mkdir()
        (home / "orcan.config.json").write_text('{"workspaces":[]}')
    if stage in {"sync", "build", "running"}:
        mounts = home / "mounts"
        mounts.mkdir()
        (mounts / "runtime-config.json").write_text('{"workspaces":[]}')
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
    result = subprocess.run(
        [ROOT / "bin/orcan", "doctor"],
        cwd=tmp_path,
        env=os.environ
        | {
            "HOME": str(tmp_path),
            "ORCAN_HOME": str(home),
            "ORCAN_DATA": str(data),
            "ORCAN_CONFIG_FILE": "",
            "ORCAN_RUNTIME_DIR": "",
            "ORCAN_NAMED_INSTANCE": "",
            "CONFIG": "",
            "BASH_ENV": str(fixture),
            "TEST_STAGE": stage,
            "TEST_DAEMON": daemon,
        },
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"Readiness: {verdict}\nNext step: {next_step}" in result.stdout
    assert "Workspace mapping" in result.stdout
    if stage == "fresh":
        assert "TODO config file" in result.stdout
