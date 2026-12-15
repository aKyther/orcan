"""Persistence and selection of recent projects and workspaces."""

from __future__ import annotations

import subprocess

import history
import pytest


def test_record_use_creates_then_updates_one_row(tmp_path):
    store = history.store_path(tmp_path)
    assert history.recent(store) == []

    history.record_use(store, workspace="ws-a", now=100.0)
    first, = history.load(store)
    assert (first["workspace"], first["usage_count"], first["last_used"]) == (
        "ws-a", 1, 100.0,
    )

    history.record_use(store, workspace="ws-a", now=200.0)
    assert history.load(store) == [{**first, "usage_count": 2, "last_used": 200.0}]


def test_recent_sorts_and_filters_before_applying_limit(tmp_path):
    store = history.store_path(tmp_path)
    history.record_use(store, workspace="ws-a", worktree="old", now=1.0)
    history.record_use(store, workspace="ws-b", now=3.0)
    history.record_use(store, workspace="ws-a", worktree="new", now=2.0)

    assert [row["workspace"] for row in history.recent(store, limit=2)] == ["ws-b", "ws-a"]
    assert [row["worktree"] for row in history.recent(store, workspace="ws-a")] == ["new", "old"]
    assert [row["worktree"] for row in history.recent(store, workspace="ws-a", limit=1)] == ["new"]


@pytest.mark.integration
def test_linked_checkouts_share_project_id_and_keep_distinct_worktree_rows(
    tmp_path, committed_git_repo_factory
):
    repository = committed_git_repo_factory(tmp_path / "main")
    linked = tmp_path / "linked"
    subprocess.run(
        ["git", "-C", str(repository), "worktree", "add", "--detach", str(linked)],
        check=True,
        capture_output=True,
    )
    store = history.store_path(tmp_path)
    for project, worktree in [(repository, "main"), (linked, "linked")]:
        history.record_use(store, workspace="ws", project_path=project, worktree=worktree)

    rows = history.load(store)
    assert [row["worktree"] for row in rows] == ["main", "linked"]
    assert rows[0]["project_id"]
    assert rows[0]["project_id"] == rows[1]["project_id"]
