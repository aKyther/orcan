"""Pane labels from tmux arguments and from the process command line."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
SCRIPT = Path(__file__).resolve().parents[2] / "docker/rootfs/etc/tmux/scripts/pane-label.sh"


@pytest.fixture
def label():
    environment = {key: value for key, value in os.environ.items() if not key.startswith("PANE_LABEL_")}

    def run(*args, **overrides):
        return subprocess.check_output(
            ["/bin/bash", str(SCRIPT), *args],
            env={**environment, **overrides},
            text=True,
        ).strip()

    return run


@pytest.mark.parametrize(
    "arguments, expected",
    [
        (["claude"], "claude"),
        (["codex"], "codex"),
        (["copilot"], "copilot"),
        (["node"], "node"),
        (["/usr/local/bin/Agent"], "agent"),
        (["/usr/bin/bash"], "bash"),
        ([], "zsh"),
    ],
)
def test_label_uses_tmux_command_without_external_tools(label, arguments, expected):
    assert label(*arguments, PATH="/nonexistent") == expected


def test_label_recognizes_module_in_command_line_override(label):
    assert label(PANE_LABEL_CMD="python", PANE_LABEL_CMDLINE="python -m aider") == "aider"


def test_label_resolves_agent_from_live_process(label):
    process = subprocess.Popen(
        ["/bin/bash", "-c", "exec -a 'node /opt/claude/cli.js' sleep 30"]
    )
    try:
        cmdline = Path(f"/proc/{process.pid}/cmdline")
        deadline = time.monotonic() + 3
        while b"cli.js" not in cmdline.read_bytes():
            assert process.poll() is None, "test process exited before exec"
            assert time.monotonic() < deadline, "test process did not publish its exec argv"
            time.sleep(0.01)
        assert label("node", str(process.pid)) == "claude"
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
