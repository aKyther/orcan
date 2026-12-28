"""Git observations use only disposable configured checkouts."""

import json
import subprocess
from pathlib import Path

import pytest
from orcan import agent_inbox, attention, attention_tmux

BIN = Path(__file__).resolve().parents[2] / "docker/rootfs/usr/local/bin"
pytestmark = pytest.mark.integration


def git(path, *args):
    return subprocess.check_output(
        ["git", "-C", path, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
        text=True,
        timeout=6,
    ).strip()


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    root, repo, tree = [tmp_path / p for p in ("space", "private", "payment-tree")]
    root.mkdir()
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "--allow-empty", "-qm", "secret subject")
    git(repo, "worktree", "add", "-q", "-b", "feature/billing", tree)
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "workspaces": [
                    {
                        "name": "space",
                        "root": str(root),
                        "projects": [{"name": "payment", "path": str(tree)}],
                    }
                ]
            }
        )
    )
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ORCAN_CONFIG", str(config))
    monkeypatch.setenv("TMUX", f"{tmp_path}/absent,1,1")
    monkeypatch.setattr(attention_tmux, "live_panes", lambda *_: [])
    return root, tree, config


def test_worktree_commit_and_detached_history(checkout, tmp_path):
    root, tree, _ = checkout

    def inbox(*args):
        return subprocess.check_output(
            [BIN / "orcan-inbox", "--workspace-root", root, *args], text=True, timeout=6
        )

    first = git(tree, "rev-parse", "HEAD")
    inbox("propose", "--title", "Set threshold", "--project", "payment")
    (task,) = agent_inbox.list_tasks(root, "proposals")
    key = task["id"]
    inbox("approve", key)
    git(tree, "switch", "-qc", "changed")
    inbox("claim", key)
    git(tree, "commit", "--allow-empty", "-qm", "private")
    final = git(tree, "rev-parse", "HEAD")
    git(tree, "switch", "-q", "--detach")
    for invalid in (
        "HEAD",
        "",
        first[:10],
        "0" * 40,
        git(tree, "rev-parse", "HEAD^{tree}"),
        "--help",
    ):
        with pytest.raises(subprocess.CalledProcessError):
            inbox("complete", key, "--outcome", "done", "--commit", invalid)
    inbox("complete", key, "--outcome", "done", "--commit", first)
    git(tree, "switch", "-q", "changed")
    git(tmp_path / "private", "worktree", "remove", tree)
    raw = subprocess.check_output(
        [
            BIN / "orcan-attention",
            "--history",
            "--json",
            "--filter",
            "changed payment-tree detached " + first,
        ],
        text=True,
        timeout=8,
    )
    assert str(tmp_path) not in raw and "private" not in raw
    (item,) = json.loads(raw)["items"]
    saved = item["git"]
    assert saved["created"]["branch"] == "feature/billing"
    assert saved["approved"]["revision"] == first
    assert saved["claimed"]["branch"] == "changed"
    assert saved["completed"]["revision"] == final and saved["completed"]["branch"] is None
    assert saved["result_commit"] == first and "checkout" not in saved


def test_legacy_or_ambiguous_never_inferred(checkout):
    root, tree, config = checkout
    data = json.loads(config.read_text())
    data["workspaces"][0]["projects"].append(
        {"name": "payment", "path": str(tree.parent / "missing")}
    )
    config.write_text(json.dumps(data))
    path = agent_inbox.propose(
        root, {"project": "payment", "git": {"result_commit": "a" * 40}}, policy="auto"
    )
    data["workspaces"][0]["projects"].pop()
    config.write_text(json.dumps(data))
    assert "git" not in agent_inbox.claim(root, path.stem, "fixture")
    agent_inbox.complete(
        root, path.stem, outcome="done", result={"commit": git(tree, "rev-parse", "HEAD")}
    )
    assert not attention.snapshot(history=True).items[0].git


def test_changed_checkout_rejects_result(checkout):
    root, tree, config = checkout
    path = agent_inbox.propose(root, {"project": "payment"}, policy="auto")
    agent_inbox.claim(root, path.stem, "fixture")
    config.write_text(config.read_text().replace(str(tree), str(tree.parent / "private")))
    with pytest.raises(ValueError):
        agent_inbox.complete(root, path.stem, outcome="done", commit=git(tree, "rev-parse", "HEAD"))
    agent_inbox.complete(root, path.stem, outcome="done")
    saved = attention.snapshot(history=True).items[0].git
    assert "claimed" in saved and "completed" not in saved and "result_commit" not in saved


def test_redirected_worktree_pointer_cannot_claim_another_repository(checkout, tmp_path):
    root, tree, _ = checkout
    task = agent_inbox.propose(root, {"project": "payment"}, policy="auto")
    agent_inbox.claim(root, task.stem, "worker")
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q")
    git(other, "commit", "--allow-empty", "-qm", "unrelated")
    revision = git(other, "rev-parse", "HEAD")
    pointer = tree / ".git"
    inode = pointer.stat().st_ino
    pointer.write_text("gitdir: " + git(other, "rev-parse", "--absolute-git-dir") + "\n")
    assert pointer.stat().st_ino == inode
    assert git(tree, "rev-parse", "HEAD") == revision
    with pytest.raises(ValueError):
        agent_inbox.complete(root, task.stem, outcome="done", commit=revision)
    assert agent_inbox.list_tasks(root, "processing")
    agent_inbox.complete(root, task.stem, outcome="done")
    (row,) = attention.snapshot(history=True).items
    assert "completed" not in row.git and revision not in row.line()
