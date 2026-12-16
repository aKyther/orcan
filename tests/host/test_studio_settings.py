"""Contract tests for Orcan Studio workspace membership plans."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]


def run_settings(home: Path, *arguments: str) -> dict[str, object]:
    result = subprocess.run(
        ["./bin/orcan", "studio", "settings", *arguments],
        cwd=ROOT,
        env={**os.environ, "ORCAN_HOME": str(home)},
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def make_home(tmp_path: Path, git_repo_factory) -> tuple[Path, Path]:
    home = tmp_path / "home"
    home.mkdir()
    project = git_repo_factory(tmp_path / "app")
    (home / "orcan.config.json").write_text(
        json.dumps(
            {
                "workspaces": [
                    {"name": "dev", "projects": [{"name": "app", "path": str(project)}]}
                ]
            }
        ),
        encoding="utf-8",
    )
    return home, project


def test_add_plan_rejects_workspace_metadata_but_accepts_checkout_links(
    tmp_path: Path, git_repo_factory
) -> None:
    home, project = make_home(tmp_path, git_repo_factory)
    metadata = home / "workspaces" / "dev"
    metadata.mkdir(parents=True)
    config = home / "orcan.config.json"
    original = config.read_bytes()
    report = run_settings(
        home,
        "project-add-plan",
        "--workspace",
        "review",
        "--project",
        str(metadata),
        "--project-mode",
        "mount",
    )
    assert report["plan"]["ready"] is False
    assert any("workspace meta" in blocker for blocker in report["plan"]["blockers"])
    link = metadata / "app"
    link.symlink_to(project, target_is_directory=True)
    report = run_settings(
        home, "project-add-plan", "--workspace", "review", "--project", str(link)
    )
    assert report["plan"]["ready"] is True
    assert report["plan"]["project"] == str(project)
    assert config.read_bytes() == original


def test_attach_to_a_new_workspace_is_planned_as_creating_it(
    tmp_path: Path, git_repo_factory
) -> None:
    home, project = make_home(tmp_path, git_repo_factory)

    plan = run_settings(
        home, "project-add-plan", "--workspace", "review", "--project", str(project)
    )["plan"]

    assert plan["ready"] and plan["creates_workspace"]
    assert plan["changes"][0] == "create workspace review"


def test_attach_blocks_an_already_attached_project(
    tmp_path: Path, git_repo_factory
) -> None:
    home, project = make_home(tmp_path, git_repo_factory)

    plan = run_settings(
        home, "project-add-plan", "--workspace", "dev", "--project", str(project)
    )["plan"]

    assert not plan["ready"]
    assert plan["blockers"] == ["project is already attached"]


def test_mount_mode_allows_a_plain_directory_in_multiple_workspaces(
    tmp_path: Path,
    git_repo_factory,
) -> None:
    home, project = make_home(tmp_path, git_repo_factory)
    shared = tmp_path / "shared-config"
    shared.mkdir()

    plan = run_settings(
        home,
        "project-add-plan",
        "--workspace",
        "ops",
        "--project",
        str(shared),
        "--project-mode",
        "mount",
    )["plan"]

    assert plan["ready"]
    assert plan["project_mode"] == "mount"
    assert "mount directory as-is" in plan["changes"]
    # A Git project can still be shared with another workspace as the same path.
    git_plan = run_settings(
        home,
        "project-add-plan",
        "--workspace",
        "ops",
        "--project",
        str(project),
        "--project-mode",
        "mount",
    )["plan"]
    assert git_plan["ready"]


def test_detach_removes_membership_but_keeps_files(
    tmp_path: Path, git_repo_factory
) -> None:
    home, project = make_home(tmp_path, git_repo_factory)

    result = run_settings(
        home,
        "project-detach-apply",
        "--workspace",
        "dev",
        "--project",
        str(project),
        "--yes",
    )

    assert result["ok"]
    config = json.loads((home / "orcan.config.json").read_text(encoding="utf-8"))
    assert config["workspaces"][0]["projects"] == []
    assert (project / ".git").exists()


def test_terminal_layout_review_rejects_stale_and_preserves_fallback(tmp_path):
    from ._scripts_loader import load_script

    home = tmp_path / "home"
    home.mkdir()
    config = home / "orcan.config.json"
    initial = {"workspaces": [], "tmux": {"initial_windows": 2, "window_prefix": "work", "history_limit": 30000}}
    config.write_text(json.dumps(initial))
    probe = load_script("studio-probe.py")

    def snapshot():
        return probe.context_snapshot(config, home / "sandbox", home / "index.json")["configuration"]

    def arguments(snapshot, draft):
        return ("--revision", snapshot["terminal_layout_editor"]["revision"], "--layout-json", json.dumps(draft))

    seen = snapshot()
    assert seen["terminal_layout"]["initial_window_names"] == ["work-1", "work-2"]
    config.write_text(json.dumps(initial, indent=2))
    preset = {"mode": "preset"}
    assert run_settings(home, "terminal-layout-plan", *arguments(seen, preset))["code"] == "conflict"

    args = arguments(snapshot(), preset)
    plan = run_settings(home, "terminal-layout-plan", *args)["plan"]
    assert plan["layout"]["initial_window_names"] == ["assistant", "coder", "reviewer"]
    assert plan["actions"] == ["orcan sync"]
    approve = ("--review", plan["review"], "--yes")
    assert not run_settings(home, "terminal-layout-apply", *args, "--review", plan["review"])["ok"]
    wrong = arguments(snapshot(), {"mode": "named", "names": ["other"]})
    assert not run_settings(home, "terminal-layout-apply", *wrong, *approve)["ok"]

    config.write_text("{")
    assert run_settings(home, "terminal-layout-apply", *args, *approve)["code"] == "conflict"
    assert config.read_text() == "{"

    config.write_text(json.dumps(initial | {"_comment": "Intervening CLI edit"}))
    assert run_settings(home, "terminal-layout-apply", *args, *approve)["code"] == "conflict"
    assert json.loads(config.read_text())["tmux"] == initial["tmux"]

    args = arguments(snapshot(), {"mode": "named", "names": ["QA, literal #;", "coder"]})
    plan = run_settings(home, "terminal-layout-plan", *args)["plan"]
    assert run_settings(home, "terminal-layout-apply", *args, "--review", plan["review"], "--yes")["ok"]
    assert snapshot()["terminal_layout"]["initial_window_names"] == ["QA, literal #;", "coder"]
    invalid = arguments(snapshot(), {"mode": "named", "names": ["duplicate", "duplicate"]})
    assert run_settings(home, "terminal-layout-plan", *invalid)["code"] == "invalid"

    args = arguments(snapshot(), {"mode": "count"})
    plan = run_settings(home, "terminal-layout-plan", *args)["plan"]
    assert run_settings(home, "terminal-layout-apply", *args, "--review", plan["review"], "--yes")["ok"]
    assert json.loads(config.read_text()) == initial | {"_comment": "Intervening CLI edit"}
    assert not (home / "mounts/runtime-config.json").exists()


@pytest.mark.parametrize("old_layout", [None, []])
def test_legacy_terminal_defaults_are_reported_without_write_capability(tmp_path, old_layout):
    from ._scripts_loader import load_script

    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({"tmux": old_layout}))
    probe = load_script("studio-probe.py")
    report = probe.context_snapshot(config, tmp_path, tmp_path / "index.json")["configuration"]
    assert report["terminal_layout"]["initial_window_names"] == ["tab-1"]
    assert "terminal_layout_editor" not in report


def test_tool_mounts_plan_save_and_stale_refusal(tmp_path, monkeypatch):
    from ._scripts_loader import load_script

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    config = home / "orcan.config.json"
    baseline = {"workspaces": [], "_comment": "Keep this"}
    config.write_text(json.dumps(baseline))
    source = home / "example # tool"
    source.mkdir()
    (source / "marker").write_text("synthetic-value")
    probe = load_script("studio-probe.py")

    def snapshot():
        return probe.context_snapshot(config, home / "sandbox", home / "index.json")["configuration"]

    def arguments(entries):
        return ("--revision", snapshot()["tool_config_mounts_editor"]["revision"],
                "--mounts-json", json.dumps(entries))

    assert snapshot()["tool_config_mounts"]["entries"] == []
    draft = [{"tool": "example", "source": "~/example # tool"}]
    args = arguments(draft)
    proposed = run_settings(home, "tool-mounts-plan", *args)["plan"]
    assert proposed["mounts"]["entries"] == [
        {"tool": "example", "source": str(source), "target": "/home/developer/.config/example", "access": "ro"}
    ]
    assert "synthetic-value" not in json.dumps(proposed)
    assert not run_settings(home, "tool-mounts-apply", *args, "--review", proposed["review"])["ok"]
    assert json.loads(config.read_text()) == baseline
    assert run_settings(home, "tool-mounts-apply", *args, "--review", proposed["review"], "--yes")["ok"]
    assert json.loads(config.read_text()) == baseline | {"tool_config_mounts": draft}

    next_args = arguments([proposed["mounts"]["entries"][0] | {"access": "rw"}])
    assert run_settings(home, "tool-mounts-plan", *next_args)["code"] == "invalid"
    next_args = arguments([])
    remove = run_settings(home, "tool-mounts-plan", *next_args)["plan"]
    config.write_text("{")
    assert run_settings(home, "tool-mounts-apply", *next_args, "--review", remove["review"], "--yes")["code"] == "conflict"
    assert config.read_text() == "{"
    config.write_text(json.dumps(baseline | {"tool_config_mounts": draft}))
    args = arguments([{"tool": "example", "source": str(source), "access": "ro"}, {"tool": "alias", "source": str(source), "access": "rw"}])
    proposed = run_settings(home, "tool-mounts-plan", *args)["plan"]
    assert proposed["warnings"]
    source.rename(home / "moved")
    refused = run_settings(home, "tool-mounts-apply", *args, "--review", proposed["review"], "--yes")
    assert refused["code"] == "invalid"
    assert json.loads(config.read_text()) == baseline | {"tool_config_mounts": draft}
    assert not (home / "mounts").exists()
