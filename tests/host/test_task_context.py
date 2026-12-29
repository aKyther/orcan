"""Project context must never discover other tasks by reading unrelated worktrees."""

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from orcan import agent_inbox, memory, task_context

ROOT = Path(__file__).resolve().parents[2]
BIN = ROOT / "docker/rootfs/usr/local/bin"
pytestmark = pytest.mark.integration


@pytest.fixture
def project(tmp_path, monkeypatch):
    root, one, two = [tmp_path / p for p in ("space", "checkout", "sibling")]
    root.mkdir()
    one.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ORCAN_WORKSPACE_NAME", "space")
    monkeypatch.setenv("ORCAN_CONFIG", str(tmp_path / "config.json"))

    def git(*args):
        return subprocess.check_output(
            [
                "git",
                "-C",
                one,
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=test@example.invalid",
                *args,
            ],
            text=True,
            timeout=5,
        ).strip()

    git("init", "-q", "-b", "main")
    git("commit", "--allow-empty", "-qm", "private subject")
    git("worktree", "add", "-q", "-b", "branch", two)
    projects = [{"name": "payments", "path": str(one)}, {"name": "copy", "path": str(two)}]
    (root / ".manifest.json").write_text(json.dumps({"projects": projects}))
    (tmp_path / "config.json").write_text(
        json.dumps({"workspaces": [{"name": "space", "root": str(root), "projects": projects}]})
    )
    (one / "tests").mkdir()
    (one / "tests/test_retry.py").write_text("private")
    (one / "retry.py").write_text("private")
    (one / "alias").symlink_to(one / "retry.py")
    return root, one, two, git("rev-parse", "HEAD")


def cli(cwd, *args):
    return subprocess.check_output(
        [BIN / "orcan-task-context", *args], cwd=cwd, text=True, timeout=8
    )


def test_selected_manifest_read_once_before_ranking(project, monkeypatch):
    root, one, two, _ = project
    selected, shared, title = [
        agent_inbox.propose(root, {"project": "payments", "title": name, "files": files})
        for name, files in (
            ("Retry", ["retry.py"]),
            ("Other", ["retry.py"]),
            ("Retry again", []),
        )
    ]
    reads = []
    manifest = task_context.Snapshot.manifest

    def track(snapshot, path):
        record = manifest(snapshot, path)
        if record:
            reads.append(path)
        return record

    monkeypatch.setattr(task_context.Snapshot, "manifest", track)
    result = task_context.select(
        root, one, "payments", {one, two}, selected.stem, "", time.monotonic() + 3
    )
    tasks = [item["source"] for item in result["items"] if item["kind"] == "task"]
    assert tasks == [selected.stem, shared.stem, title.stem]
    assert reads.count(selected) == 1
    assert len(reads) == 3


def test_task_and_query_references(project, tmp_path):
    root, one, two, sha = project
    store = memory.project_store(one)
    memory.remember(
        store,
        "decision",
        "Retry design",
        "private note",
        ["decision"],
        ["tests/test_retry.py:9", "../outside", "alias"],
    )
    memory.remember(store, "protocol", "Retry protocol", "private note", [], ["retry.py"])
    memory.remember(root, "no", "Retry private workspace", "private", [], [])
    previous = agent_inbox.propose(
        root,
        {"project": "payments", "title": "Retry already done", "files": ["retry.py"]},
        policy="auto",
    )
    agent_inbox.claim(root, previous.stem, "worker")
    agent_inbox.complete(
        root, previous.stem, outcome="done", result={"output": "private"}, commit=sha
    )
    other = agent_inbox.propose(root, {"project": "copy", "title": "Retry private task"})
    task = agent_inbox.propose(
        root,
        {
            "project": "payments",
            "title": "Retry change",
            "goal": "private",
            "files": [
                "tests/test_retry.py",
                "/outside",
                "../bad",
                "alias",
                "retry.py",
                "cmd;touch",
            ],
        },
    )
    raw = cli(one, "--id", task.stem, "--json")
    assert len(raw.encode()) <= task_context.MAX_BYTES
    assert all(
        value not in raw
        for value in ("private", str(tmp_path), "alias", "outside", "cmd;", other.stem)
    )
    items = json.loads(raw)["items"]
    assert items[0]["source"] == task.stem
    assert all(item["reason"] for item in items)
    assert {item["kind"] for item in items} == {"note", "decision", "task", "test", "file"}
    assert len({item["source"] for item in items}) == len(items)
    assert (
        next(item for item in items if item["source"] == previous.stem)["git"]["result_commit"]
        == sha
    )
    assert not json.loads(cli(two, "--id", task.stem, "--json"))["items"]
    shared = cli(two, "--query", "retry")
    assert (
        "Retry design" in shared
        and "Retry already done" not in shared
        and "tests/test_retry.py" not in shared
    )
    assert "No matching references" in cli(one, "--query", "zzunmatched")
    assert previous.stem in cli(one, "--query", sha[:12])
    assert previous.stem in cli(one, "--query", "main")
    assert "Retry design" in cli(
        root, "--workspace", "space", "--project", "payments", "--query", "retry"
    )


def test_budget_unsafe_input_and_scope(project, tmp_path, monkeypatch):
    root, one, _, _ = project
    for i in range(8):
        agent_inbox.propose(root, {"title": "Retry " + "ą" * 150, "project": "payments"})
    raw = cli(one, "--query", "retry", "--json")
    assert len(raw.encode()) <= task_context.MAX_BYTES
    assert json.loads(raw)["warnings"]
    assert not (root / ".orcan/memory").exists()
    assert not (memory.project_store(one) / ".orcan/memory").exists()
    for args in (
        ["--id", "../bad"],
        ["--query", "x" * 501],
        ["--project", "unlisted", "--query", "retry"],
    ):
        with pytest.raises(subprocess.CalledProcessError):
            cli(one, *args)
    with pytest.raises(subprocess.CalledProcessError):
        cli(root, "--query", "retry")
    result = task_context.select(root, one, "payments", set(), "", "retry", 0)
    assert not result["items"] and result["warnings"]
    manifest = root / ".manifest.json"
    manifest.rename(tmp_path / "manifest")
    manifest.symlink_to(tmp_path / "manifest")
    with pytest.raises(subprocess.CalledProcessError):
        cli(one, "--query", "retry")


def test_host_dispatch_uses_literal_arguments(project):
    assert "--query" in subprocess.check_output(
        [ROOT / "bin/orcan", "context", "task", "--help"], text=True
    )
    script = """
    set -eu
    source cli/commands/context.sh
    orcan_require_running_container() { echo fixture; }
    docker() {
        [[ "$1 $2 $3" == "exec fixture orcan-task-context" ]] || return 42
        shift 2
        "$@"
    }
    orcan_cmd_context task --workspace space --project payments --query 'literal; echo bad' --json
    """
    raw = subprocess.check_output(
        ["bash", "-c", script],
        cwd=ROOT,
        text=True,
        env={**os.environ, "PATH": f"{BIN}:{os.environ['PATH']}"},
    )
    assert not json.loads(raw)["items"]


def test_non_git_label_must_be_unique(tmp_path, monkeypatch):
    space = tmp_path / "space"
    project = tmp_path / "first"
    second = tmp_path / "second"
    for path in (space, project, second):
        path.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    config = tmp_path / "config.json"
    monkeypatch.setenv("ORCAN_CONFIG", str(config))
    monkeypatch.setenv("ORCAN_WORKSPACE_NAME", "team")

    def configure(paths):
        projects = [{"name": "payments", "path": str(path)} for path in paths]
        config.write_text(
            json.dumps({"workspaces": [{"name": "team", "root": str(space), "projects": projects}]})
        )
        (space / ".manifest.json").write_text(json.dumps({"projects": projects}))

    configure([project])
    task = agent_inbox.propose(space, {"project": "payments", "title": "Retry plain"})
    assert task.stem in cli(project, "--query", "Retry")
    configure([project, second])
    with pytest.raises(subprocess.CalledProcessError):
        cli(second, "--id", task.stem)


def test_nested_references_excluded_before_ranking(project):
    root, one, _, _ = project
    subprocess.run(["git", "-C", one, "worktree", "add", "-q", "--detach", "nested"], check=True)
    subprocess.run(["git", "init", "-q", one / "repo"], check=True)
    config = Path(os.environ["ORCAN_CONFIG"])
    data = json.loads(config.read_text())
    projects = data["workspaces"][0]["projects"]
    projects.append({"name": "nested", "path": str(one / "nested")})
    (root / ".manifest.json").write_text(json.dumps({"projects": projects}))
    projects.append({"name": "plain", "path": str(one / "plain")})
    config.write_text(json.dumps(data))
    (one / "plain").mkdir()
    files = ["nested/unique.py", "repo/unique.py", "plain/unique.py"]
    for path in files:
        (one / path).touch()
    task = agent_inbox.propose(root, {"project": "payments", "title": "Payment", "files": files})
    memory.remember(memory.project_store(one), "design", "Unique design", "private", [], files)
    for args, expected in [(("--id", task.stem), task.stem), (("--query", "unique"), "design")]:
        items = json.loads(cli(one, *args, "--json"))["items"]
        assert [item["source"] for item in items] == [expected]
    store = memory.project_store(one)
    memory.remember(store, "good", "Body", "onlylinked", [], [])
    for i, folder in enumerate(["nested", "plain", "repo", "nested", "nested"]):
        source = f"{folder}/onlylinked.py"
        (one / source).touch()
        memory.remember(store, f"extra{i}", "Other", "fixture", [], [source])
    result = json.loads(cli(one, "--query", "onlylinked", "--json"))
    assert [item["source"] for item in result["items"]] == ["good"]
    assert not result["warnings"]
    memory.remember(store, "valid", "Other", "fixture", ["pricing"], ["tests/test_retry.py"])
    for query in ("pricing", "retry", "test_retry"):
        assert "valid" in cli(one, "--query", query)
    # The worktree marker alone must suffice after removing its registration.
    projects.pop(-2)
    config.write_text(json.dumps(data))
    (root / ".manifest.json").write_text(json.dumps({"projects": projects}))
    assert "unique.py" not in cli(one, "--id", task.stem)


def test_full_candidate_fields_and_distinct_query_terms(project):
    root, one, _, _ = project
    branch = "feature/" + "part-" * 22 + "edgebranch"
    subprocess.run(["git", "-C", one, "branch", "-m", branch], check=True)
    (one / "lastfile.py").touch()
    task = agent_inbox.propose(
        root, {"project": "payments", "title": "fix " * 20 + "edge", "files": ["lastfile.py"]}
    )
    for word in ("edge", "lastfile", "edgebranch"):
        assert task.stem in cli(one, "--query", word)
    memory.remember(memory.project_store(one), "design", "Unique design", "private", [], [])
    other = agent_inbox.propose(root, {"project": "payments", "title": "Unique"})
    result = cli(one, "--query", "fix " * 20 + "unique")
    assert other.stem in result and "Unique design" in result
