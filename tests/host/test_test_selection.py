"""Fast tests cannot run commands through a shared helper."""

import pytest
from git_worktrees import run_git


def test_fast_test_cannot_launch_git_through_a_shared_helper(tmp_path):
    with pytest.raises(AssertionError, match="mark this test integration"):
        run_git(tmp_path, "--version")


@pytest.mark.integration
def test_integration_marker_allows_the_same_git_helper(tmp_path):
    assert run_git(tmp_path, "--version").stdout.startswith("git version ")
