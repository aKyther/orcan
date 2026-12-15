"""Contract tests for native workspace tmux attachment."""

from __future__ import annotations

import os
import pty
import subprocess
import unittest
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]


def test_attach_preserves_terminal_and_resolves_container_once(tmp_path: Path) -> None:
    script = r"""
        set -Eeuo pipefail
        trace="$1"
        ORCAN_CLI_DIR="$PWD/cli"
        source cli/lib/compose.sh
        source cli/commands/attach.sh
        orcan_require_docker() { echo 'checked Docker' >> "$trace"; }
        orcan_load_config() {
            echo 'loaded config' >> "$trace"
            ORCAN_INSTANCE=test
        }
        orcan_record_workspace_use() { :; }
        orcan_info() { :; }
        docker() {
            if [[ "$*" == 'ps -q -f name=^orcan-test$' ]]; then
                echo 'resolved container' >> "$trace"
                echo 'test-container-id'
            elif [[ "$*" == "exec orcan-test orcan-workspaces list" ]]; then
                if IFS= read -r line; then return 42; fi
                printf 'Main workspace\t/workspace/main\tmain-session\trepo\n'
            else
                [[ "$1" == exec && "$2" == -it && "$3" == orcan-test && -t 0 && -t 1 ]] || return 43
                IFS= read -r line && [[ "$line" == 'queued input' ]]
            fi
        }
        orcan_cmd_attach 'Main workspace'
    """
    trace = tmp_path / "trace"
    master, terminal = pty.openpty()
    try:
        os.write(master, b"queued input\n")
        result = subprocess.run(
            ["bash", "-c", script, "attach-test", str(trace)],
            cwd=ROOT,
            stdin=terminal,
            stdout=terminal,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
            timeout=10,
        )
    finally:
        os.close(terminal)
        os.close(master)
    assert result.returncode == 0, result.stderr
    assert trace.read_text() == "checked Docker\nloaded config\nresolved container\n"


def run_shell(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-c", script],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


class AttachCliTests(unittest.TestCase):
    def test_attach_resolves_workspace_before_starting_tmux(self) -> None:
        result = run_shell(
            """
            set -Eeuo pipefail
            export ORCAN_ROOT="$PWD"
            export ORCAN_CLI_DIR="$PWD/cli"
            source cli/lib/common.sh
            source cli/commands/attach.sh
            orcan_require_docker() { :; }
            orcan_load_config() { :; }
            orcan_running_container_name() { echo orcan-test; }
            orcan_record_workspace_use() { :; }
            orcan_info() { :; }
            docker() {
                [[ "$*" == "exec orcan-test orcan-workspaces list" ]] || return 1
                printf 'Main workspace\\t/workspace/main\\tmain-session\\trepo\\n'
            }
            orcan_exec_in_container() {
                [[ "$1" == orcan-test ]] || return 1
                shift
                printf '%s|' "$@"
            }
            orcan_cmd_attach 'Main workspace'
            """
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            "cursor-tmux-workspace-attach|main-session|/workspace/main|Main workspace|",
        )

    def test_attach_help_is_available_from_the_public_cli(self) -> None:
        result = subprocess.run(
            ["./bin/orcan", "attach", "--help"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ssh -tt ", result.stdout)
        self.assertIn("orcan attach", result.stdout)

    def test_attach_rejects_an_unknown_workspace_without_starting_tmux(self) -> None:
        result = run_shell(
            """
            set -Eeuo pipefail
            export ORCAN_ROOT="$PWD"
            export ORCAN_CLI_DIR="$PWD/cli"
            source cli/lib/common.sh
            source cli/commands/attach.sh
            orcan_require_docker() { :; }
            orcan_load_config() { :; }
            orcan_running_container_name() { echo orcan-test; }
            docker() {
                [[ "$*" == "exec orcan-test orcan-workspaces list" ]] || return 1
                printf 'Known\\t/workspace/known\\tknown\\trepo\\n'
            }
            orcan_cmd_attach missing
            """
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("workspace not found: missing", result.stderr)


@pytest.mark.parametrize(
    ("arguments", "rows", "expected"),
    [
        (
            "",
            r"Main workspace\t/workspace/main\tmain-session\n",
            "cursor-tmux-workspace-attach|main-session|/workspace/main|Main workspace|",
        ),
        ("", "", "scratch\n"),
        ("--scratch", r"Main workspace\t/workspace/main\tmain-session\n", "scratch\n"),
        ("--launcher", "", "agent-launcher|"),
        ("--tmux main-session", "", "tmux|attach|-t|main-session|"),
    ],
)
def test_enter_routes_to_tmux_by_default(
    arguments: str, rows: str, expected: str
) -> None:
    result = run_shell(
        f"""
        set -Eeuo pipefail
        source cli/commands/enter.sh
        orcan_require_docker() {{ :; }}
        orcan_record_workspace_use() {{ :; }}
        orcan_enter_scratch() {{ echo scratch; }}
        orcan_enter_exec() {{
            if [[ "$*" == "orcan-workspaces bootstrap" ]]; then
                printf '%b' '{rows}'
            else
                printf '%s|' "$@"
            fi
        }}
        orcan_cmd_enter {arguments}
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected


@pytest.mark.parametrize(
    ("arguments", "last", "resumes"),
    [
        ("", "Second workspace", True),
        ("", "Removed workspace", False),
        ("--choose", "Second workspace", False),
    ],
)
def test_enter_resumes_only_a_current_workspace(arguments, last, resumes):
    result = run_shell(
        f"""
        set -Eeuo pipefail
        source cli/lib/common.sh
        source cli/commands/enter.sh
        orcan_require_docker() {{ :; }}
        orcan_record_workspace_use() {{ printf 'recorded %s\n' "$1"; }}
        orcan_enter_exec() {{
            case "$1 $2" in
                "orcan-workspaces bootstrap")
                    printf 'First workspace\t/work/first\tfirst\n'
                    printf 'Second workspace\t/work/second\tsecond\n'
                    ;;
                "tmux show-options") printf '%s\n' '{last}' ;;
                *) printf '%s|' "$@" ;;
            esac
        }}
        orcan_cmd_enter {arguments}
        """
    )
    if resumes:
        assert result.returncode == 0, result.stderr
        assert result.stdout == (
            "recorded Second workspace\n"
            "cursor-tmux-workspace-attach|second|/work/second|Second workspace|"
        )
    else:
        assert result.returncode != 0
        assert "pick a workspace: orcan attach WORKSPACE" in result.stderr
        assert result.stdout == ""


if __name__ == "__main__":
    unittest.main()
