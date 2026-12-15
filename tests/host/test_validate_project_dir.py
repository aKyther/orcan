"""Validate project paths through the shell entry points used for mounts."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
SCRIPT = Path(__file__).resolve().parents[2] / "scripts/repository/validate-project-dir.sh"


def test_sourced_validator_exports_canonical_argument_over_environment():
    with tempfile.TemporaryDirectory(prefix="orcan-validate-", dir="/tmp") as directory:
        project = Path(directory) / "my project"
        project.mkdir()
        alias = Path(directory) / "alias"
        alias.symlink_to(project, target_is_directory=True)
        result = subprocess.run(
            [
                "bash", "-ec",
                'source "$1"; validate_project_dir "$2"; printenv PROJECT_DIR',
                "bash", str(SCRIPT), str(alias),
            ],
            env={**os.environ, "PROJECT_DIR": "/etc"},
            capture_output=True,
            text=True,
            check=False,
        )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [str(project.resolve())]


def test_cli_rejects_environment_path_that_resolves_to_sensitive_directory(tmp_path):
    alias = tmp_path / "alias"
    alias.symlink_to("/etc", target_is_directory=True)
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        env={**os.environ, "PROJECT_DIR": str(alias)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "refusing to mount a sensitive path: /etc" in result.stderr
