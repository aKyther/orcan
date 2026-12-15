"""Managed project moves preserve source history and require an explicit apply."""

from __future__ import annotations

import json
import subprocess

import pytest

from ._scripts_loader import load_script

migrate_projects = load_script("migrate_projects.py")


def test_plan_only_moves_projects_outside_managed_root(tmp_path):
    managed = tmp_path / "managed"
    external = {"name": "app", "path": str(tmp_path / "elsewhere/app")}
    internal = {"name": "docs", "path": str(managed / "ws/docs")}
    config = {"workspaces": [{"name": "ws", "projects": [external, internal]}]}

    assert migrate_projects.plan_moves(config, managed) == [
        (external, tmp_path / "elsewhere/app", managed / "ws/app"),
    ]


def test_existing_destination_preserves_both_directories_and_config(tmp_path):
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    destination.mkdir()
    (source / "notes").write_text("source")
    (destination / "notes").write_text("destination")
    project = {"name": "app", "path": str(source)}

    log = migrate_projects.apply_moves([(project, source, destination)], leave_symlink=True)

    assert log == [f"skip (destination already exists): {destination}"]
    assert project["path"] == str(source)
    assert source.is_dir() and not source.is_symlink()
    assert (source / "notes").read_text() == "source"
    assert (destination / "notes").read_text() == "destination"


@pytest.mark.integration
@pytest.mark.parametrize("symlink", [True, False], ids=["compatibility-link", "no-link"])
def test_migration_previews_then_moves_checkout_with_unchanged_git_history(
    tmp_path, tracked_git_repo_factory, monkeypatch, capsys, symlink
):
    source = tracked_git_repo_factory(tmp_path / "external/app")
    managed = tmp_path / "managed"
    destination = managed / "ws/app"
    config_path = tmp_path / "orcan.config.json"
    project = {"name": "app", "path": str(source)}
    config = {"workspaces": [{"name": "ws", "projects": [project]}]}
    config_path.write_text(json.dumps(config))
    before = config_path.read_bytes()
    arguments = [
        "migrate_projects.py", "--root", str(tmp_path), "--config", str(config_path),
        "--managed-root", str(managed),
    ]

    def head(path):
        return subprocess.check_output(
            ["git", "-C", str(path), "rev-parse", "HEAD"], text=True,
        ).strip()

    expected_head = head(source)
    original_readme = (source / "README").read_bytes()
    monkeypatch.setattr("sys.argv", arguments)
    assert migrate_projects.main() == 0
    assert "Dry-run only" in capsys.readouterr().out
    assert source.is_dir()
    assert not managed.exists()
    assert config_path.read_bytes() == before

    apply = ["--yes"] if symlink else ["--yes", "--no-symlink"]
    monkeypatch.setattr("sys.argv", [*arguments, *apply])
    assert migrate_projects.main() == 0
    assert head(destination) == expected_head
    assert (destination / "README").read_bytes() == original_readme
    assert json.loads(config_path.read_text())["workspaces"][0]["projects"] == [
        {"name": "app", "path": str(destination)}
    ]
    assert source.is_symlink() is symlink
    if symlink:
        assert source.resolve() == destination
    else:
        assert not source.exists()
