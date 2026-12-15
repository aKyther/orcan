"""Selective explicit memory, provenance, concurrency guards and bounded output."""

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docker/rootfs/usr/local/lib"))
from orcan import compact, memory


def test_retrieval_returns_relevant_notes_with_sources_and_budget(tmp_path):
    memory.remember(
        tmp_path,
        "tests",
        "Pytest setup",
        "Run selected pytest cases with locked uv dependencies.",
        ["pytest"],
        ["README.md:20"],
    )
    memory.remember(
        tmp_path,
        "ssh",
        "SSH transport",
        "SSH mounts require --with-ssh.",
        ["ssh"],
        ["docs/ssh.md"],
    )
    result = memory.search(tmp_path, "pytest", budget=1000)
    assert [v["id"] for v in result["matches"]] == ["tests"]
    assert result["matches"][0]["sources"] == ["README.md:20"]
    assert len(json.dumps(result, ensure_ascii=False).encode()) <= 1000
    assert memory.search(tmp_path, "unrelatedword")["matches"] == []


def test_search_on_missing_store_does_not_create_it(tmp_path):
    assert memory.search(tmp_path, "settings")["matches"] == []
    assert not (tmp_path / ".orcan").exists()


def test_updates_require_current_revision_and_refresh_index(tmp_path):
    first = memory.remember(tmp_path, "tests", "Tests", "pytest old", [], [])
    with pytest.raises(ValueError):
        memory.remember(tmp_path, "tests", "Tests", "new runner", [], [])
    memory.remember(tmp_path, "tests", "Tests", "new runner", [], [], first["sha256"])
    assert memory.search(tmp_path, "pytest")["matches"] == []
    assert memory.search(tmp_path, "runner")["matches"][0]["id"] == "tests"


def test_recap_from_file_then_stdin_archives_only_successful_updates(tmp_path, monkeypatch, capsys):
    (tmp_path / ".manifest.json").write_text("{}")
    command = ["--workspace", str(tmp_path), "recap", "--file"]
    candidate = tmp_path / "candidate"
    original = "First handoff"
    candidate.write_text(original)
    assert memory.main([*command, str(candidate)]) == 0
    capsys.readouterr()
    brief = compact.brief_path(tmp_path)
    assert brief.read_text() == original
    expected = compact.check(tmp_path)["sha256"]

    def recap(data, *flags):
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
        status = memory.main([*command, "-", *flags])
        return status, json.loads(capsys.readouterr().out)

    def rejected(data, message, *flags):
        status, response = recap(data, *flags)
        assert status == 2
        assert message in response["message"]

    digest = ("--expected-sha256", expected)
    rejected(b"Unreviewed handoff", "pass --expected-sha256")
    rejected(b"x" * (compact.MAX_BYTES + 1), "Candidate must be non-empty", *digest)
    assert brief.read_text() == original

    updated = "Current goal, evidence, decisions and next action"
    status, response = recap(updated.encode(), *digest)
    assert status == 0, response
    assert Path(response["archive"]).read_text() == original

    rejected(b"Stale handoff", "Brief changed", *digest)
    assert brief.read_text() == updated
    assert sorted(p.read_text() for p in (brief.parent / "brief-history").glob("*.md")) == ["", original]


def test_limits_and_symlink_guard(tmp_path):
    with pytest.raises(ValueError):
        memory.remember(tmp_path, "oversize", "Title", "x" * 8001, [], [])
    (tmp_path / ".orcan").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError):
        memory.search(tmp_path, "query")


def test_forget_is_guarded_and_updates_search(tmp_path):
    note = memory.remember(tmp_path, "fact", "Fact", "Important build fact", [], [])
    with pytest.raises(ValueError):
        memory.forget(tmp_path, "fact", "stale")
    assert memory.forget(tmp_path, "fact", note["sha256"]) == {"removed": "fact"}
    assert memory.search(tmp_path, "build")["matches"] == []


@pytest.mark.integration
def test_project_memory_survives_task_worktree_removal(tmp_path):
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "Initial",
        ],
        check=True,
    )
    task = tmp_path / "task"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "--detach", str(task)],
        check=True,
        capture_output=True,
    )
    shared = memory.project_store(task)
    memory.remember(
        shared, "fact", "Build", "Use the locked build profile", [], ["README.md"]
    )
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "remove", str(task)], check=True
    )
    assert memory.project_store(repo) == shared
    assert memory.search(shared, "profile")["matches"][0]["id"] == "fact"


def test_strict_project_store_fails_instead_of_switching_scope(tmp_path, monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("git", 2)

    monkeypatch.setattr(memory.subprocess, "run", timeout)
    assert memory.project_store(tmp_path) == tmp_path
    with pytest.raises(ValueError, match="Git common directory"):
        memory.project_store(tmp_path, require_git=True)
