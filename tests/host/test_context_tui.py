"""Tests for context_tui scan + non-interactive apply."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pytest

from ._scripts_loader import load_script

_mod = load_script("context_tui.py")


class GitRepoTests(unittest.TestCase):
    @pytest.fixture(autouse=True)
    def repository_factory(self, tracked_git_repo_factory):
        self.git_init = tracked_git_repo_factory


@pytest.mark.integration
def test_scan_classifies_checkout_and_plain_folders_at_requested_depth(
    tmp_path, tracked_git_repo_factory
):
    checkout = tracked_git_repo_factory(tmp_path / "api")
    group = tmp_path / "group"
    nested = tracked_git_repo_factory(group / "service")
    notes = group / "notes"
    notes.mkdir()

    assert dict(_mod.scan_dirs(tmp_path)) == {checkout: True, group: False}
    assert dict(_mod.scan_dirs(tmp_path, max_depth=2)) == {
        checkout: True, group: False, nested: True, notes: False,
    }
    assert set(_mod.scan_repos(tmp_path, max_depth=2)) == {checkout, nested}


def test_folder_only_scan_avoids_git_and_respects_hidden_dirs(tmp_path, monkeypatch):
    context = load_script("context_selection.py")
    shown = tmp_path / "project"
    shown.mkdir()
    third = tmp_path / "Zulu"
    third.mkdir()
    first = tmp_path / "Alpha"
    first.mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "project-alias").symlink_to(shown, target_is_directory=True)
    (tmp_path / "self").symlink_to(tmp_path, target_is_directory=True)

    def unexpected_git(_path):
        pytest.fail("Folder browsing should not launch Git")

    monkeypatch.setitem(context.scan_dirs.__globals__, "is_git_repo", unexpected_git)
    assert context.scan_dirs(tmp_path, classify_git=False) == [(first, False), (shown, False), (third, False)]


@pytest.mark.integration
def test_dirty_check_detects_tracked_and_untracked_changes(tmp_path, tracked_git_repo_factory):
    checkout = tracked_git_repo_factory(tmp_path / "checkout")
    tracked = checkout / "README"
    original = tracked.read_bytes()

    assert not _mod.worktree_is_dirty(tmp_path / "missing")
    assert not _mod.worktree_is_dirty(checkout)
    tracked.write_text("changed")
    assert _mod.worktree_is_dirty(checkout)

    tracked.write_bytes(original)
    assert not _mod.worktree_is_dirty(checkout)
    (checkout / "new.txt").write_text("untracked")
    assert _mod.worktree_is_dirty(checkout)


class WorkspaceMembershipTests(unittest.TestCase):
    def test_reads_names_and_resolved_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = root / "api"
            api.mkdir()
            cfg = root / "orcan.config.json"
            cfg.write_text(
                json.dumps(
                    {
                        "workspaces": [
                            {
                                "name": "acme",
                                "projects": [{"name": "api", "path": str(api)}],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            names, paths = _mod.workspace_membership(cfg, "acme")
            self.assertEqual(names, {"api"})
            self.assertEqual(paths, {str(api.resolve())})

    def test_missing_is_empty(self) -> None:
        self.assertEqual(
            _mod.workspace_membership(Path("/no/such/config.json"), "acme"),
            (set(), set()),
        )

    def test_project_entries_keep_configured_name_and_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = root / "api"
            web = root / "web"
            api.mkdir()
            web.mkdir()
            cfg = root / "orcan.config.json"
            cfg.write_text(
                json.dumps(
                    {
                        "workspaces": [
                            {
                                "name": "acme",
                                "projects": [
                                    {"name": "backend", "path": str(api)},
                                    {"name": "frontend", "path": str(web)},
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(
                _mod.workspace_project_entries(cfg, "acme"),
                [("backend", api.resolve()), ("frontend", web.resolve())],
            )


@pytest.mark.integration
class PerProjectModeTests(GitRepoTests):
    def test_partitions_git_worktrees_from_mounts_in_pick_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = root / "api"
            docs = root / "docs"
            web = root / "web"
            self.git_init(api)
            docs.mkdir()
            self.git_init(web)
            worktrees, mounts = _mod.partition_selection_by_mode(
                [api, docs, web], {web, docs}
            )
            self.assertEqual(worktrees, [web])
            self.assertEqual(mounts, [api, docs])
            self.assertEqual(
                _mod.selection_mode_summary([api, docs, web], {web}), (2, 1)
            )


class ListSubdirsTests(unittest.TestCase):
    def test_lists_dirs_sorted_and_skips_hidden(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "b").mkdir()
            (root / "a").mkdir()
            (root / ".hidden").mkdir()
            (root / "file.txt").write_text("x", encoding="utf-8")
            found = _mod.list_subdirs(root)
            self.assertEqual([p.name for p in found], ["a", "b"])

    def test_missing_dir_returns_empty(self) -> None:
        found = _mod.list_subdirs(Path("/no/such/directory"))
        self.assertEqual(found, [])


def test_parent_history_moves_reselected_paths_and_prunes_old_entries(tmp_path):
    newest, fresh, stale, overflow = [
        tmp_path / name for name in ("newest", "fresh", "stale", "overflow")
    ]
    for directory in (newest, fresh, stale, overflow):
        directory.mkdir()

    now = 10 * 86400
    existing = [
        {"path": str(fresh), "ts": now - 86400},
        {"path": str(stale), "ts": now - 4 * 86400},
        {"path": str(tmp_path / "missing"), "ts": now - 86400},
        {"path": str(overflow), "ts": now - 2 * 86400},
    ]
    history = _mod.update_parent_history(existing, newest, now=now, ttl_days=3)
    assert history == [{"path": str(newest), "ts": now}, existing[0], existing[3]]
    assert _mod.update_parent_history(history, fresh, now=now + 1, limit=2) == [
        {"path": str(fresh), "ts": now + 1},
        history[0],
    ]

class ExistingProjectNamesTests(unittest.TestCase):
    def test_missing_config_is_empty(self) -> None:
        self.assertEqual(
            _mod.existing_project_names(Path("/no/such/config.json"), "acme"), set()
        )

    def test_missing_workspace_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "orcan.config.json"
            cfg_path.write_text(
                json.dumps({"workspaces": [{"name": "other", "projects": []}]}),
                encoding="utf-8",
            )
            self.assertEqual(_mod.existing_project_names(cfg_path, "acme"), set())

    def test_returns_project_names_in_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "orcan.config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "workspaces": [
                            {
                                "name": "acme",
                                "projects": [
                                    {"name": "api", "path": "/x"},
                                    {"name": "web", "path": "/y"},
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(
                _mod.existing_project_names(cfg_path, "acme"), {"api", "web"}
            )


class FindPathConflictsTests(unittest.TestCase):
    def test_missing_config_is_empty(self) -> None:
        self.assertEqual(
            _mod.find_path_conflicts(Path("/no/such/config.json"), [Path("/x")]), {}
        )

    def test_flags_path_used_in_another_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = root / "api"
            api.mkdir()
            cfg_path = root / "orcan.config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "workspaces": [
                            {
                                "name": "other",
                                "projects": [{"name": "api", "path": str(api)}],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            result = _mod.find_path_conflicts(cfg_path, [api])
            self.assertEqual(result, {str(api): "other"})

    def test_unrelated_path_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = root / "api"
            other = root / "other"
            api.mkdir()
            other.mkdir()
            cfg_path = root / "orcan.config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "workspaces": [
                            {
                                "name": "ws",
                                "projects": [{"name": "api", "path": str(api)}],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(_mod.find_path_conflicts(cfg_path, [other]), {})


@pytest.mark.integration
class ApplySelectionTests(GitRepoTests):
    def test_second_managed_branch_keeps_first_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = root / "api"
            self.git_init(api)
            config = root / "orcan.config.json"
            with mock.patch.dict(
                os.environ, {"ORCAN_PROJECTS_ROOT": str(root / "managed")}
            ):
                for branch in ("feature/first", "feature/second", "feature/second"):
                    _mod.apply_selection(
                        config_path=config, workspace="acme", repos=[api], branch=branch
                    )
            projects = json.loads(config.read_text())["workspaces"][0]["projects"]
            self.assertEqual(
                [p["name"] for p in projects], ["api", "api--feature-second"]
            )
            self.assertNotEqual(projects[0]["path"], projects[1]["path"])

    def test_mount_as_is(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = root / "api"
            web = root / "web"
            self.git_init(api)
            self.git_init(web)
            cfg_path = root / "orcan.config.json"
            _mod.apply_selection(
                config_path=cfg_path,
                workspace="acme",
                repos=[api, web],
                branch=None,
            )
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            ws = data["workspaces"][0]
            self.assertEqual(ws["name"], "acme")
            self.assertEqual(
                sorted(p["name"] for p in ws["projects"]),
                ["api", "web"],
            )
            self.assertEqual(
                {p["name"]: p["path"] for p in ws["projects"]}["api"],
                str(api.resolve()),
            )

    def test_readding_existing_managed_worktree_is_a_noop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = root / "api"
            self.git_init(api)
            cfg_path = root / "orcan.config.json"
            with mock.patch.dict(
                os.environ, {"ORCAN_PROJECTS_ROOT": str(root / "managed")}
            ):
                _mod.apply_selection(
                    config_path=cfg_path,
                    workspace="acme",
                    repos=[api],
                    branch="feature/retry",
                )
                before = cfg_path.read_text(encoding="utf-8")
                _mod.apply_selection(
                    config_path=cfg_path,
                    workspace="acme",
                    repos=[api],
                    branch="feature/retry",
                )
            self.assertEqual(cfg_path.read_text(encoding="utf-8"), before)


class ManageRowsTests(unittest.TestCase):
    """manage_rows/manage_* are curses-free by design so the "manage existing
    config" screen's mutation logic is directly unit-testable."""

    def test_flattens_workspace_headers_and_project_rows(self) -> None:
        workspaces = [
            {"name": "acme", "projects": [{"name": "api", "path": "/x/api"}]},
            {"name": "other", "projects": []},
        ]
        rows = _mod.manage_rows(workspaces)
        self.assertEqual(
            rows,
            [("ws", 0, None), ("proj", 0, 0), ("ws", 1, None)],
        )


def test_workspace_rename_rejects_bad_names_before_updating_membership():
    workspaces = [
        {"name": "acme", "projects": [{"name": "api"}]},
        {"name": "other", "projects": []},
    ]
    assert _mod.manage_rename_workspace(workspaces, 1, "bad name!") == "invalid workspace name"
    assert _mod.manage_rename_workspace(workspaces, 1, "acme") == "workspace 'acme' already exists"
    assert [workspace["name"] for workspace in workspaces] == ["acme", "other"]

    assert _mod.manage_rename_workspace(workspaces, 0, "renamed") is None
    assert workspaces[0] == {"name": "renamed", "projects": [{"name": "api"}]}


def test_project_rename_preserves_paths_and_rejects_duplicate_name():
    workspace = {"name": "acme", "projects": [{"name": "api", "path": "/x"}, {"name": "web", "path": "/y"}]}
    assert _mod.manage_rename_project(workspace, 1, "api") == "project 'api' already in this workspace"
    assert workspace["projects"][1] == {"name": "web", "path": "/y"}

    assert _mod.manage_rename_project(workspace, 0, "renamed") is None
    assert workspace["projects"] == [{"name": "renamed", "path": "/x"}, {"name": "web", "path": "/y"}]


def test_change_project_path_validates_before_replacing_and_resolves_links(tmp_path):
    original = {"name": "api", "path": "/old"}
    workspace = {"name": "acme", "projects": [original.copy()]}
    assert "must be absolute" in _mod.manage_change_project_path(workspace, 0, "relative/dir")
    assert "not a directory" in _mod.manage_change_project_path(workspace, 0, str(tmp_path / "missing"))
    assert workspace["projects"] == [original]

    checkout = tmp_path / "checkout"
    checkout.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(checkout, target_is_directory=True)
    assert _mod.manage_change_project_path(workspace, 0, str(alias)) is None
    assert workspace["projects"] == [{"name": "api", "path": str(checkout)}]


class ManageDeleteTests(unittest.TestCase):
    def test_delete_project_removes_and_returns_it(self) -> None:
        ws = {
            "name": "acme",
            "projects": [{"name": "api", "path": "/x"}, {"name": "web", "path": "/y"}],
        }
        deleted = _mod.manage_delete_project(ws, 0)
        self.assertEqual(deleted["name"], "api")
        self.assertEqual([p["name"] for p in ws["projects"]], ["web"])

    def test_delete_workspace_removes_and_returns_it(self) -> None:
        workspaces = [
            {"name": "acme", "projects": []},
            {"name": "other", "projects": []},
        ]
        deleted = _mod.manage_delete_workspace(workspaces, 0)
        self.assertEqual(deleted["name"], "acme")
        self.assertEqual([ws["name"] for ws in workspaces], ["other"])


class ManagedProjectsTests(unittest.TestCase):
    def test_filters_to_paths_under_managed_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = f"{tmp}/sandbox"
            env = {
                k: v
                for k, v in os.environ.items()
                if k not in ("ORCAN_DATA", "ORCAN_PROJECTS_ROOT")
            }
            env["ORCAN_DATA"] = tmp
            env["ORCAN_PROJECTS_ROOT"] = sandbox
            with mock.patch.dict(os.environ, env, clear=True):
                managed_dir = Path(sandbox) / ".worktrees" / "acme" / "api"
                managed_dir.mkdir(parents=True)
                other_dir = Path(tmp) / "elsewhere"
                other_dir.mkdir()
                ws = {
                    "name": "acme",
                    "projects": [
                        {"name": "api", "path": str(managed_dir)},
                        {"name": "web", "path": str(other_dir)},
                    ],
                }
                result = _mod.managed_projects(ws)
                self.assertEqual([p["name"] for p in result], ["api"])

    def test_no_projects_is_empty(self) -> None:
        self.assertEqual(_mod.managed_projects({"name": "acme", "projects": []}), [])


if __name__ == "__main__":
    unittest.main()


def test_workspace_list_starts_collapsed_and_paths_are_optional(tmp_path, monkeypatch):
    import argparse
    import curses

    config=tmp_path/'config.json'
    config.write_text(json.dumps({'workspaces':[{'name':'daily','projects':[{'name':'api','path':'/example/projects/api'}]}]}))

    class Screen:
        def __init__(self):
            self.keys=iter([10,ord('v'),ord('q')])
            self.frames=[]
        def getmaxyx(self): return 24,120
        def erase(self): self.lines=[]
        def addnstr(self,row,col,value,*args): self.lines.append(value)
        def refresh(self): self.frames.append('\n'.join(self.lines))
        def getch(self): return next(self.keys)

    screen=Screen()
    monkeypatch.setattr(curses,'wrapper',lambda callback:callback(screen))
    monkeypatch.setattr(curses,'curs_set',lambda *_:None)
    monkeypatch.setattr(_mod,'_init_curses_session',lambda:None)
    args=argparse.Namespace(config=str(config),dir='',branch='',workspace='')
    before=config.read_bytes()
    assert _mod._run_manage(args)==0
    assert 'api' not in screen.frames[0]
    assert '+ Add project to this workspace' in screen.frames[0]
    assert '+ Create a new workspace' in screen.frames[0]
    assert 'Save changes' in screen.frames[0]
    assert 'api' in screen.frames[1] and '/example/projects/api' not in screen.frames[1]
    assert '/example/projects/api' in screen.frames[2]
    assert config.read_bytes()==before
