"""Private history fixtures only. No access to the caller's workspace or tmux."""

import json
import os
import sqlite3
import subprocess
from pathlib import Path

import pytest
from orcan import agent_inbox, attention, attention_history, attention_tmux, compact, memory

BIN = Path(__file__).resolve().parents[2] / "docker/rootfs/usr/local/bin"


@pytest.fixture
def spaces(tmp_path, monkeypatch):
    config = tmp_path / "config.json"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ORCAN_CONFIG", str(config))
    monkeypatch.setenv("TMUX", f"{tmp_path}/absent,1,1")
    monkeypatch.setattr(attention_tmux, "live_panes", lambda *_: [])
    result = []
    for name in ("alpha", "beta"):
        root = tmp_path / name
        root.mkdir()
        result.append({"name": name, "root": str(root), "projects": [{"path": str(root / name)}]})
    config.write_text(json.dumps({"workspaces": result}))
    return tmp_path / "alpha", tmp_path / "beta"


def cli(*args):
    return subprocess.check_output(
        [BIN / "orcan-attention", *args], text=True, timeout=8, stderr=subprocess.DEVNULL
    )


@pytest.mark.integration
def test_archive_replacement_and_completed_tasks(spaces, tmp_path):
    root, _ = spaces
    brief = compact.brief_path(root)
    brief.parent.mkdir()
    brief.write_text("Project: Payment\nNext: Change limits\nprivate command\nNext: private body")
    candidate = tmp_path / "candidate"
    candidate.write_text("Project: Billing\nNext: Approve\n")
    backup = compact.apply(root, candidate, compact.check(root)["sha256"], require_smaller=False)
    os.utime(backup["archive"], (1, 1))
    task = agent_inbox.propose(
        root, {"project": "Payment", "title": "Set thresholds", "goal": "private"}, policy="auto"
    )
    agent_inbox.claim(root, task.stem, "worker")
    agent_inbox.complete(root, task.stem, outcome="done", result={"notes": "private"})
    rows = json.loads(cli("--history", "--json"))["items"]
    assert {row["state"] for row in rows} == {"done", "brief", "archived"}
    old = next(row for row in rows if row["state"] == "archived")
    assert old["title"] == "Payment · Change limits"
    assert old["at"][:10].replace("-", "") == Path(backup["archive"]).name[:8]
    assert [row["at"] for row in rows] == sorted((row["at"] for row in rows), reverse=True)
    assert "private" not in str(rows)
    assert "Set thresholds" in cli("--filter", "thresholds ALPHA payment", "--history")
    assert "Change limits" in cli("--history", "--filter=alpha PAYment limits")
    assert not json.loads(cli("--history", "--filter", "private", "--json"))["items"]


@pytest.mark.integration
def test_shared_worktree_decision_and_workspace_note(spaces, tmp_path, monkeypatch):
    first, second = spaces
    repo, task = first / "alpha", second / "beta"

    def git(*args):
        subprocess.run(["git", *args], check=True, capture_output=True, timeout=8)

    git("init", "-q", repo)
    git(
        "-C",
        repo,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "--allow-empty",
        "-qm",
        "fixture",
    )
    git("-C", repo, "worktree", "add", "--detach", task)
    store = memory.project_store(repo)
    memory.remember(
        store, "api", "Use RPC", "private text", ["decision", "private tag"], ["private source"]
    )
    memory.remember(first, "api", "Workspace choice", "private", ["decision"], [])
    memory.remember(first, "other", "private title", "private", ["not-decision"], [])
    assert not (second / ".orcan").exists()
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("notes.sqlite")}
    raw = cli("--history", "--json")
    assert "private" not in raw
    assert len(json.loads(raw)["items"]) == 2
    filtered = json.loads(cli("--history", "--json", "--filter", "beta RPC"))["items"]
    assert len(filtered) == 1
    assert filtered[0]["related"] == [{"workspace": "beta", "project": "beta"}]
    assert filtered[0]["source"] == "memory" and filtered[0]["reference"] == "api"
    assert before == {p: p.stat().st_mtime_ns for p in tmp_path.rglob("notes.sqlite")}
    assert not (second / ".orcan").exists()
    assert not list(tmp_path.rglob("notes.sqlite-*"))
    connect = sqlite3.connect
    calls = []

    def readonly(path, **kwargs):
        assert path.endswith("?mode=ro") and kwargs["uri"]
        calls.append(path)
        return connect(path, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", readonly)
    data = attention.snapshot(history=True)
    assert len(calls) == len(set(calls)) == 2
    assert next(item for item in data.items if item.project).workspaces == {"alpha", "beta"}
    assert not data.rows(False)


def test_unreadable_and_linked_data(spaces, tmp_path):
    first, second = spaces
    folder = first / ".orcan/brief-history"
    folder.mkdir(parents=True)
    secret = tmp_path / "outside"
    secret.write_text("Next: private")
    (folder / "20250101T120000.000000Z-00000000.md").symlink_to(secret)
    (folder / "20250101T120000.000000Z-00000001.md").write_bytes(b"\xff")
    (folder / "20250101T120000.000000Z-00000002.md").write_text("Other body\nNext: private")
    (folder / "20250101T120000.000000Z-00000003.md").write_text("Next: visible")
    (folder / "20250101T120000.000000Z-00000004.md").write_bytes(b"x" * 65537)
    os.mkfifo(folder / "20250101T120000.000000Z-00000005.md")
    (second / ".orcan").mkdir()
    (second / ".orcan/brief-history").symlink_to(folder)
    (first / ".orcan/memory").mkdir()
    (first / ".orcan/memory/notes.sqlite").write_text("invalid")
    (second / ".orcan/memory").symlink_to(first / ".orcan/memory")
    data = attention.snapshot(history=True)
    assert [item.title for item in data.items] == ["visible"]
    assert {
        "Decision memory unavailable",
        "Brief archive unavailable",
        "Invalid archive entries skipped",
    } <= data.warnings


def test_limits_and_malformed_decisions(spaces, monkeypatch):
    first, _ = spaces
    memory.remember(first, "good", "Public", "private", ["decision"], [])
    memory.remember(first, "bad", "private", "private", ["decision"], [])
    with memory.database(first) as db:
        db.execute("UPDATE notes SET tags='broken' WHERE id='bad'")
    folder = first / ".orcan/brief-history"
    folder.mkdir()
    for i in range(520):
        (folder / f"20250101T120000.{i:06d}Z-00000000.md").write_text("Next: sample")
    data = attention.snapshot(history=True)
    assert len(data.items) == attention_history.MAX_ARCHIVES + 1
    assert "private" not in str(data.items)
    assert {
        "Invalid memory metadata skipped",
        "Archive directory scan limited",
        "Showing recent archived briefs per workspace",
    } <= data.warnings
    monkeypatch.setattr(attention_history, "MAX_DECISIONS", 0)
    assert "Decision limit reached" in attention.snapshot(history=True).warnings


def test_no_extra_reads_outside_history(spaces, monkeypatch):
    monkeypatch.setattr(attention_history, "extend", lambda *_: pytest.fail("unexpected scan"))
    assert not attention.snapshot().items
    for args in ([], ["--agents"]):
        monkeypatch.setattr("sys.argv", ["orcan-attention", *args])
        assert attention.main() == 0


def test_wal_and_linked_database_do_not_create_sidecars(spaces):
    first, second = spaces
    memory.remember(first, "one", "private", "private", ["decision"], [])
    with memory.database(first) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    folder = first / ".orcan/memory"
    link = second / ".orcan/memory/notes.sqlite"
    link.parent.mkdir(parents=True)
    link.symlink_to(folder / "notes.sqlite")
    before = set(folder.iterdir())
    data = attention.snapshot(history=True)
    assert not data.items
    assert "Decision memory unavailable" in data.warnings
    assert set(folder.iterdir()) == before


@pytest.mark.integration
@pytest.mark.parametrize("separator", ["\r", "\n", "\r\n", "\u2028"])
def test_brief_separators_never_expose_body(spaces, separator):
    root, _ = spaces
    (root / ".manifest.json").write_text("{}")
    recap = [BIN / "orcan-memory", "--workspace", root, "recap", "--file", "-"]
    content = separator.join(("Project: Alpha", "Next: Test", "BODY_SENTINEL"))
    saved = json.loads(subprocess.check_output(recap, input=content.encode(), timeout=6))
    for state in ("brief", "archived"):
        if state == "archived":
            subprocess.check_output(
                [*recap, "--expected-sha256", saved["sha256"]],
                input=b"Project: Replacement\n",
                timeout=6,
            )
        raw = cli("--history", "--json")
        assert "BODY_SENTINEL" not in raw
        rows = [row for row in json.loads(raw)["items"] if row["state"] == state]
        assert [row["title"] for row in rows] == ["Alpha · Test"]
        assert not json.loads(cli("--history", "--filter", "BODY_SENTINEL", "--json"))["items"]
