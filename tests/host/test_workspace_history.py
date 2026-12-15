"""Per-workspace Bash and Zsh history paths."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
SCRIPT = Path(__file__).resolve().parents[2] / "docker/rootfs/etc/orcan/shell/workspace-history.sh"


def test_workspace_history_uses_sanitized_name_and_shell_specific_path(tmp_path):
    result = subprocess.run(
        [
            "bash", "-ec",
            (
                'source "$1"; orcan_workspace_histfile_path demo zsh; '
                'orcan_apply_workspace_histfile; printf "%s\\n" "$HISTFILE"'
            ),
            "bash", str(SCRIPT),
        ],
        env={
            "HOME": str(tmp_path),
            "PATH": os.defpath,
            "ORCAN_WORKSPACE_NAME": "feat/foo",
            "WORKSPACE_NAME": "fallback",
        },
        capture_output=True,
        text=True,
        check=True,
    )
    history_root = tmp_path / ".local/share/orcan/history/workspaces"
    assert result.stdout.splitlines() == [
        str(history_root / "demo/.zsh_history"),
        str(history_root / "feat_foo/.bash_history"),
    ]
    assert [path.name for path in history_root.iterdir()] == ["feat_foo"]
