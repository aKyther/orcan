"""Worktree creation reports distinguish resumable and failed attachments."""

import subprocess
from unittest.mock import Mock

import pytest

from ._scripts_loader import load_script

worktree = load_script("studio-worktree.py")


def test_partial_bind_preserves_completed_steps_and_pending_order(
    monkeypatch, tmp_path
):
    calls = []

    def run(command):
        calls.append(command)
        failed = command[-1] == "second"
        return worktree.subprocess.CompletedProcess(
            command, int(failed), "", "blocked" if failed else ""
        )

    monkeypatch.setattr(worktree, "run_command", run)
    report = worktree.apply_worktree(
        tmp_path / "repo",
        "feature",
        tmp_path / "tree",
        ["first", "second", "second", "third"],
        "repo--feature",
    )
    assert report["ok"] is True
    assert report["outcome"] == "partial"
    assert report["result"]["completed"] == ["worktree created", "attached to first"]
    assert report["result"]["pending_workspaces"] == ["second", "third"]
    assert report["result"]["retry"] == "attachments_only"
    assert calls == [
        ["orcan", "context", "worktree", "create", "--repo", str(tmp_path / "repo"),
         "--branch", "feature", "--path", str(tmp_path / "tree"),
         "--workspace", "first", "--project", "repo--feature"],
        ["orcan", "context", "add", str(tmp_path / "tree"), "--workspace", "second"],
    ]


def test_failure_before_creation_is_not_resumable(monkeypatch, tmp_path):
    monkeypatch.setattr(
        worktree,
        "run_command",
        lambda command: worktree.subprocess.CompletedProcess(command, 1, "", "blocked"),
    )
    report = worktree.apply_worktree(
        tmp_path / "repo", "feature", tmp_path / "absent", ["first"], "repo--feature"
    )
    assert report == {"ok": False, "error": "blocked"}


@pytest.mark.integration
def test_first_attachment_failure_is_resumable_only_for_matching_real_worktree(
    monkeypatch, tmp_path, committed_git_repo_factory
):
    repository = committed_git_repo_factory(tmp_path / "repository")
    destination = tmp_path / "tree"
    subprocess.run(
        ["git", "-C", str(repository), "worktree", "add", "-b", "feature", str(destination)],
        check=True,
        capture_output=True,
    )
    failed = Mock(side_effect=lambda command: subprocess.CompletedProcess(command, 1, "", "bind failed"))
    monkeypatch.setattr(worktree, "run_command", failed)

    report = worktree.apply_worktree(
        repository, "feature", destination, ["first", "second"], "repo--feature",
    )
    assert report["outcome"] == "partial"
    assert report["result"]["completed"] == ["worktree created"]
    assert report["result"]["pending_workspaces"] == ["first", "second"]
    assert report["result"]["retry"] == "attachments_only"

    mismatch = worktree.apply_worktree(
        repository, "different-branch", destination, ["first", "second"], "repo--feature",
    )
    assert mismatch == {"ok": False, "error": "bind failed"}
    assert failed.call_count == 2
    assert destination.is_dir()
