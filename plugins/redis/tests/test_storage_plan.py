"""Private runtime trees and a private tmux socket. No broker or live sessions."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from orcan_executor import cli, storage_audit, storage_plan

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "docker/rootfs/usr/local/lib"))
    from orcan import project_runtime as runtime

    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "workspaces": [
                    {"name": "current", "projects": [{"path": "/checkout"}]},
                    {"name": "disabled", "enabled": False},
                ]
            }
        )
    )
    base = tmp_path / "runtime"
    base.mkdir()
    monkeypatch.setenv("ORCAN_CONFIG", str(config))
    monkeypatch.setenv("ORCAN_REDIS_ENABLED", "0")
    monkeypatch.setattr(storage_audit, "RUNTIME", base)
    monkeypatch.setattr(runtime, "clean_removed_workspaces", lambda *_: pytest.fail("cleanup"))
    monkeypatch.setattr(runtime, "tmux_workspace_ids", lambda **kw: set())

    def seed(name, *, lease=True):
        project = runtime.Project(name, Path("/checkout"), Path("/checkout/nested"))
        directory = base / project.runtime_path / "rust"
        directory.mkdir(parents=True)
        if lease:
            with runtime.workspace_lease(base, runtime.workspace_id(name)):
                pass
        file = directory / "private-artifact"
        file.write_bytes(b"x" * 8192)
        return file

    return runtime, base, seed


def indexed(result):
    return {row["workspace_id"]: row for row in result["workspaces"]}


def test_workspace_scope_locks_and_hardlinks(tree, tmp_path, capsys, monkeypatch):
    runtime, base, seed = tree
    key = runtime.workspace_id
    current = seed("current")
    seed("disabled")
    seed("busy")
    orphan = seed("removed")
    size = orphan.stat().st_blocks * 512
    (orphan.parent / "internal").hardlink_to(orphan)
    (orphan.parent / "shared").hardlink_to(current)
    (orphan.parent / "external").hardlink_to(current)
    (tmp_path / "cache").hardlink_to(current)
    (orphan.parent / "link").symlink_to(tmp_path)
    before = {path: path.lstat() for path in base.rglob("*")}
    with runtime.workspace_lease(base, key("busy")):
        monkeypatch.setattr(runtime, "workspace_lease", lambda *_: pytest.fail("creates leases"))
        assert cli.main(["storage", "plan"]) == 0
    raw = capsys.readouterr().out
    assert "private-artifact" not in raw and str(tmp_path) not in raw
    report = json.loads(raw)
    assert report["read_only"] and not report["incomplete"]
    rows = indexed(report)
    assert rows[key("current")]["state"] == rows[key("disabled")]["state"] == "protected"
    assert rows[key("busy")]["state"] == "active"
    assert rows[key("busy")]["reasons"] == ["lease_held"]
    assert rows[key("removed")]["state"] == "candidate"
    assert rows[key("removed")]["shared_bytes"] == current.stat().st_blocks * 512
    assert rows[key("removed")]["potential_bytes"] == report["potential_bytes"] == size
    assert {path: path.lstat() for path in base.rglob("*")} == before
    assert not (tmp_path / "state").exists()


@pytest.mark.parametrize("flag", ["--apply", "--archived-reports", "--category=project_runtime"])
def test_plan_has_no_mutating_options(flag, monkeypatch):
    monkeypatch.setattr(storage_plan, "plan", lambda: pytest.fail("invalid options"))
    assert cli.main(["storage", "plan", flag]) == 1


@pytest.mark.parametrize(
    "failure",
    [
        "missing",
        "malformed",
        "empty",
        "session",
        "timeout",
        "limit",
        "missing_root",
        "symlink",
        "lease_link",
        "stat",
        "parent_link",
        "blocks",
        "shape",
        "changed",
    ],
)
def test_uncertainty_never_suggests_recovery(tree, tmp_path, monkeypatch, failure):
    runtime, base, seed = tree
    file = seed("removed")
    config = tmp_path / "config.json"
    options = {}
    if failure == "missing":
        config.unlink()
    elif failure == "malformed":
        config.write_text('{"workspaces":[{"name":"ok"},{}]}')
    elif failure == "empty":
        config.write_text('{"workspaces":[]}')
    elif failure == "session":

        def unavailable(**kw):
            raise OSError

        monkeypatch.setattr(runtime, "tmux_workspace_ids", unavailable)
    elif failure == "timeout":
        options["seconds"] = 0
    elif failure == "limit":
        options["limit"] = 2
    elif failure == "missing_root":
        monkeypatch.setattr(storage_audit, "RUNTIME", tmp_path / "missing")
    elif failure == "symlink":
        (base / runtime.workspace_id("other")).symlink_to(tmp_path)
    elif failure == "lease_link":
        lease = base / ".leases" / runtime.workspace_id("removed")
        lease.unlink()
        lease.symlink_to(config)
    elif failure == "parent_link":
        alias = tmp_path / "alias"
        alias.symlink_to(tmp_path)
        monkeypatch.setattr(storage_audit, "RUNTIME", alias / "runtime")
    elif failure == "shape":
        (file.parents[2] / "not-a-project").mkdir()
    elif failure == "changed":

        def mutate(**kw):
            (base / "changed").mkdir()
            return set()

        monkeypatch.setattr(runtime, "tmux_workspace_ids", mutate)
    elif failure in {"stat", "blocks"}:
        real = os.DirEntry.stat

        def fail(entry, **kwargs):
            if entry.name == file.name:
                if failure == "blocks":
                    return os.stat_result(tuple(real(entry, **kwargs)))
                raise FileNotFoundError
            return real(entry, **kwargs)

        monkeypatch.setattr(os.DirEntry, "stat", fail)
    report = storage_plan.plan(**options)
    assert report["incomplete"] and report["potential_bytes"] is None
    assert all(
        r["state"] == "unknown" and r["potential_bytes"] is None for r in report["workspaces"]
    )


def test_missing_lease_is_not_created(tree):
    runtime, base, seed = tree
    seed("old", lease=False)
    report = storage_plan.plan()
    row = indexed(report)[runtime.workspace_id("old")]
    assert row["state"] == "unknown" and "lease_unavailable" in row["reasons"]
    assert not (base / ".leases").exists()


@pytest.fixture
def private_socket():
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="plan-") as directory:
        yield str(Path(directory) / "t")


@pytest.mark.skipif(not shutil.which("tmux"), reason="requires tmux")
def test_detached_renamed_session(tmp_path, monkeypatch, private_socket):
    monkeypatch.syspath_prepend(str(ROOT / "docker/rootfs/usr/local/lib"))
    from orcan import project_runtime as runtime

    config = tmp_path / "config.json"
    config.write_text(json.dumps({"workspaces": [{"name": "configured"}]}))
    monkeypatch.setenv("ORCAN_CONFIG", str(config))
    base = tmp_path / "runtime"
    monkeypatch.setattr(storage_audit, "RUNTIME", base)
    for name in ("łódź", "renamed", "unrelated"):
        with runtime.workspace_lease(base, runtime.workspace_id(name)):
            (base / runtime.workspace_id(name) / ("b" * 64)).mkdir(parents=True)
    prefix = [shutil.which("tmux"), "-S", private_socket, "-f", "/dev/null"]
    run = subprocess.run
    env = {"HOME": str(tmp_path), "LANG": "C.UTF-8", "TERM": "xterm"}

    def private(command, **kwargs):
        assert command[0] == "tmux"
        kwargs["env"] = {**env, "LC_ALL": "C"}
        return run([*prefix, *command[1:]], **kwargs)

    run(
        [*prefix, "new-session", "-ds", "łódź", "-e", "ORCAN_WORKSPACE_NAME=łódź", "sleep 30"],
        check=True,
        env=env,
    )
    try:
        run([*prefix, "rename-session", "-t", "łódź", "renamed"], check=True, env=env)
        monkeypatch.setattr(runtime.subprocess, "run", private)
        rows = indexed(storage_plan.plan())
        assert rows[runtime.workspace_id("łódź")]["state"] == "active"
        assert rows[runtime.workspace_id("renamed")]["state"] == "active"
        assert rows[runtime.workspace_id("unrelated")]["state"] == "candidate"
        run(
            [*prefix, "set-environment", "-ut", "renamed", "ORCAN_WORKSPACE_NAME"],
            env=env,
            check=True,
        )
        report = storage_plan.plan()
        assert "sessions_without_workspace_marker" in report["warnings"]
        assert indexed(report)[runtime.workspace_id("łódź")]["state"] == "unknown"
    finally:
        run([*prefix, "kill-server"], env=env, check=False)


def test_partial_inventory_keeps_known_protections(tree):
    runtime, base, seed = tree
    seed("current")
    seed("busy")
    seed("removed")
    with runtime.workspace_lease(base, runtime.workspace_id("busy")):
        result = storage_plan.plan(limit=5)
    assert result["incomplete"] and result["potential_bytes"] is None
    rows = indexed(result)
    assert rows[runtime.workspace_id("current")]["state"] == "protected"
    assert rows[runtime.workspace_id("busy")]["state"] == "active"
    assert rows[runtime.workspace_id("removed")]["state"] == "unknown"


def test_empty_scan_is_distinct_from_unknown(tree):
    report = storage_plan.plan()
    assert not report["incomplete"] and report["potential_bytes"] == 0
    assert not report["workspaces"] and not list(tree[1].iterdir())
