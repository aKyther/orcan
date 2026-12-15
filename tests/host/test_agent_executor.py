"""Structured agent prompts and persisted shell dispatch results."""

from __future__ import annotations

from pathlib import Path

import pytest

from ._orcan_lib_loader import load_orcan_module

agent_inbox = load_orcan_module("agent_inbox")
agent_executor = load_orcan_module("agent_executor")


def test_prompt_only_renders_present_structured_fields():
    prompt = agent_executor.build_prompt(
        {"title": "Check workspace", "goal": "List tracked files", "transcript": "private discussion"}
    )
    assert prompt == "# Check workspace\n\n## Goal\nList tracked files\n"


@pytest.mark.parametrize(
    "command, outcome, returncode, output",
    [
        pytest.param("pwd", "done", 0, None, marks=pytest.mark.integration, id="success"),
        pytest.param(
            "printf 'failed' >&2; exit 3", "failed", 3, "failed",
            marks=pytest.mark.integration, id="command-failed",
        ),
        pytest.param("", "failed", None, "task has no execution.command", id="missing-command"),
    ],
)
def test_dispatch_persists_result_in_terminal_state(tmp_path, command, outcome, returncode, output):
    proposed = agent_inbox.propose(
        tmp_path, {"title": "Check", "execution": {"policy": "auto", "command": command}}
    )
    executor = agent_executor.ShellExecutor()

    completed = agent_executor.dispatch_once(tmp_path, executor, "worker-1")

    assert completed["status"] == outcome
    assert completed["id"] == proposed.stem
    assert completed["claimed_by"] == "worker-1"
    assert Path(completed["_completed_path"]).is_file()
    result, = agent_inbox.list_tasks(tmp_path, outcome)
    assert result["id"] == completed["id"]
    assert result["result"]["returncode"] == returncode
    assert result["result"]["output"].strip() == (str(tmp_path.resolve()) if output is None else output)
    for state in {"inbox", "processing", "done", "failed"} - {outcome}:
        assert agent_inbox.list_tasks(tmp_path, state) == []
    assert agent_executor.dispatch_once(tmp_path, executor, "worker-2") is None
