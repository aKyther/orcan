"""Read-only, bounded storage reports on temporary trees."""

import json
from pathlib import Path
from unittest.mock import Mock

from orcan_executor import cli, storage, storage_audit


def test_audit_counts_across_categories_once(tmp_path, monkeypatch, capsys):
    runtime = tmp_path / "runtime"
    project = runtime / ("a" * 64) / ("b" * 64)
    project.mkdir(parents=True)
    (project / "rust").mkdir()
    artifact = project / "rust/private-name"
    monkeypatch.setattr(storage_audit, "runtime_labels", lambda: ({"a" * 64: "team"}, {}))
    artifact.write_bytes(b"x" * 8192)
    size = artifact.stat().st_blocks * 512
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "copy").hardlink_to(artifact)
    (cache / "link").symlink_to(tmp_path)
    monkeypatch.setattr(storage_audit, "RUNTIME", runtime)
    monkeypatch.setattr(
        storage_audit,
        "roots",
        lambda: {
            "runtime": runtime,
            "alias": runtime,
            "cache": cache,
            "nested": project,
        },
    )
    assert cli.main(["storage", "audit"]) == 0
    raw = capsys.readouterr().out
    assert "private-name" not in raw and str(tmp_path) not in raw
    report = json.loads(raw)
    assert not report["incomplete"]
    assert report["unique_bytes"] == size
    assert report["repeated_reference_bytes"] == size * 2
    assert [row["unique_bytes"] for row in report["categories"]] == [size, 0, 0]
    assert report["largest_runtimes"] == [
        {
            "workspace_id": "a" * 64,
            "project_id": "b" * 64,
            "unique_bytes": size,
            "workspace": "team",
            "project": None,
            "by_tool_bytes": {"rust": size},
        }
    ]
    assert artifact.read_bytes() == b"x" * 8192


def test_global_budget_and_no_cleanup(tmp_path, monkeypatch):
    (tmp_path / "one").touch()
    monkeypatch.setattr(storage_audit, "roots", lambda: {"a": tmp_path, "b": tmp_path / "one"})
    result = storage_audit.audit(limit=1)
    assert result["incomplete"] and sum(c["entries"] for c in result["categories"]) == 1
    assert storage_audit.audit(seconds=0)["incomplete"]
    assert cli.main(["storage", "audit", "--apply"]) != 0
    assert (tmp_path / "one").is_file()


def test_regular_report_does_not_repeat_scans(tmp_path, monkeypatch):
    scan = Mock(return_value={"entries": 0, "allocated_bytes": 0, "incomplete": False})
    monkeypatch.setattr(storage, "size", scan)
    monkeypatch.setattr(
        storage,
        "categories",
        lambda: {"one": tmp_path, "two": tmp_path, "executor_worktrees": storage.worktree_root()},
    )
    assert len(storage.report()["categories"]) == 3
    assert scan.call_count == 2


def test_audit_category_and_parent_link(tmp_path, monkeypatch, capsys):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache/test").write_bytes(b"x" * 8192)
    (tmp_path / "alias").symlink_to(tmp_path)
    monkeypatch.setattr(
        storage_audit,
        "roots",
        lambda: {
            "ok": tmp_path / "cache",
            "linked": tmp_path / "alias/cache",
        },
    )
    assert cli.main(["storage", "audit", "--category", "ok"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert not data["incomplete"] and len(data["categories"]) == 1
    assert storage_audit.audit(category="linked")["incomplete"]
    assert cli.main(["storage", "audit", "--category", "unknown"]) != 0
    assert cli.main(["storage", "clean", "--category", "ok"]) != 0


def test_runtime_labels_only_match_configured_checkout(tmp_path, monkeypatch):
    lib = Path(__file__).resolve().parents[3] / "docker/rootfs/usr/local/lib"
    monkeypatch.syspath_prepend(str(lib))
    from orcan import project_runtime

    path = tmp_path / "source"
    config = tmp_path / "config.json"
    project = {"path": str(path), "name": "example"}
    config.write_text(json.dumps({"workspaces": [{"name": "team", "projects": [project]}]}))
    monkeypatch.setenv("ORCAN_CONFIG", str(config))
    spaces, names = storage_audit.runtime_labels()
    key = project_runtime.Project("team", path, path).runtime_path.parts
    assert spaces == {key[0]: "team"}
    assert names == {key: "example"}
    assert not path.exists()
