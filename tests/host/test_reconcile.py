"""Unit tests for the in-container reconcile module (orcan.reconcile).

Same function container boot (init-workspace) and on-demand runtime
modification (orcan-runtime-reconcile) both call — tested here purely as a
filesystem transform, independent of Docker/tmux.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "docker" / "rootfs" / "usr" / "local" / "lib"
sys.path.insert(0, str(LIB))

# Loaded by file path (not "orcan.reconcile" on sys.path) so this doesn't
# collide with workspaces/orcan/ in this very checkout — a synced workspace
# happens to be named "orcan" and would otherwise shadow the real package.
_spec = importlib.util.spec_from_file_location(
    "orcan_reconcile_module", LIB / "orcan" / "reconcile.py"
)
assert _spec and _spec.loader
_reconcile = importlib.util.module_from_spec(_spec)
# Dataclasses (with `from __future__ import annotations`) resolve field
# types via sys.modules[cls.__module__] — must be registered before exec.
sys.modules[_spec.name] = _reconcile
_spec.loader.exec_module(_reconcile)
apply_workspaces = _reconcile.apply_workspaces


def _cfg(workspaces: list[dict]) -> dict:
    return {"workspaces": workspaces}


def _ws(name: str, root: Path, projects: list[dict]) -> dict:
    return {
        "name": name,
        "root": str(root),
        "tmux_session": name,
        "projects": projects,
    }


def _project(name: str, path: Path, workspace_path: Path) -> dict:
    return {
        "name": name,
        "path": str(path),
        "workspace_path": str(workspace_path),
        "container_path": str(path),
    }


class ApplyWorkspacesTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.defaults_root = self.tmp / "templates" / "workspace"
        self.defaults_root.mkdir(parents=True)

        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.workspaces_parent = self.tmp / "workspaces"
        self.ws_root = self.workspaces_parent / "demo"

    def _apply(self, cfg: dict):
        return apply_workspaces(
            cfg, self.defaults_root, self.workspaces_parent, agents={"cursor", "claude"}
        )

    def test_creates_workspace_links_and_documentation(self) -> None:
        cfg = _cfg(
            [
                _ws(
                    "demo",
                    self.ws_root,
                    [_project("app", self.repo, self.ws_root / "app")],
                )
            ]
        )

        report = self._apply(cfg)

        self.assertEqual(report.total_repos(), 1)
        self.assertTrue((self.ws_root / "app").is_symlink())
        self.assertEqual((self.ws_root / "app").resolve(), self.repo.resolve())
        self.assertTrue((self.ws_root / ".manifest.json").is_file())
        self.assertTrue((self.ws_root / "AGENTS.md").is_file())
        self.assertTrue((self.ws_root / "CLAUDE.md").is_file())
        agents = (self.ws_root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertEqual(
            agents, (self.ws_root / "CLAUDE.md").read_text(encoding="utf-8")
        )
        self.assertIn("project's `AGENTS.md` / `CLAUDE.md` is SoT", agents)
        self.assertIn("`orcan-review start --base REF --revision SHA --notes TEXT`", agents)
        self.assertIn("use `--reply-to TAB` to send it to another ready tab", agents)
        readme = (self.ws_root / "README.workspace.md").read_text(encoding="utf-8")
        self.assertIn(f"| `app` | `{self.repo}` | `{self.ws_root / 'app'}` |", readme)
        self.assertIn("[AGENTS.md](AGENTS.md)", readme)
        self.assertEqual(
            report.workspaces[0].symlinks_created, [str(self.ws_root / "app")]
        )

    def test_local_checks_are_independent_of_redis(self) -> None:
        from unittest.mock import patch

        cfg = _cfg([_ws("demo", self.ws_root, [])])
        for flag, expected in (("0", "DISABLED"), ("1", "ENABLED configuration")):
            with patch.dict(os.environ, {"ORCAN_REDIS_ENABLED": flag}):
                self._apply(cfg)
            body = (self.ws_root / "AGENTS.md").read_text()
            self.assertEqual(body, (self.ws_root / "CLAUDE.md").read_text())
            self.assertIn(expected, body)
            self.assertEqual(body.count("## Compact local checks"), 1)
            self.assertIn("project test command and its quiet mode first", body)
            self.assertIn("real exit status", body)
            self.assertIn("orcan-verify --help", body)
            self.assertIn("in place without isolation", body)
            self.assertIn("ready executor for the exact commit", body)
            self.assertIn("Keep successful logs out of model context", body)
        custom = self.ws_root / "CLAUDE.md"
        custom.write_text("Custom instructions")
        self._apply(cfg)
        self.assertEqual(custom.read_text(), "Custom instructions")

    def test_replaces_real_directory_blocking_symlink_slot(self) -> None:
        cfg = _cfg(
            [
                _ws(
                    "demo",
                    self.ws_root,
                    [_project("app", self.repo, self.ws_root / "app")],
                )
            ]
        )
        stale = self.ws_root / "app"
        stale.mkdir(parents=True, exist_ok=True)
        (stale / "old.txt").write_text("legacy\n", encoding="utf-8")

        report = self._apply(cfg)

        self.assertTrue((self.ws_root / "app").is_symlink())
        self.assertEqual((self.ws_root / "app").resolve(), self.repo.resolve())
        self.assertEqual(len(report.workspaces[0].dirs_relocated), 1)
        bak = self.ws_root / "app.orcan-reconcile-bak"
        self.assertTrue(bak.is_dir())
        self.assertEqual((bak / "old.txt").read_text(encoding="utf-8"), "legacy\n")

    def test_second_run_with_no_change_is_a_no_op(self) -> None:
        cfg = _cfg(
            [
                _ws(
                    "demo",
                    self.ws_root,
                    [_project("app", self.repo, self.ws_root / "app")],
                )
            ]
        )
        self._apply(cfg)
        agents_md = self.ws_root / "AGENTS.md"
        os.utime(agents_md, ns=(1_000_000_000, 1_000_000_000))

        report = self._apply(cfg)

        self.assertEqual(report.workspaces[0].symlinks_created, [])
        self.assertEqual(report.workspaces[0].symlinks_removed, [])
        self.assertFalse(report.changed())
        self.assertEqual(agents_md.stat().st_mtime_ns, 1_000_000_000)

    def test_removing_the_only_workspace_prunes_its_stale_dir(self) -> None:
        cfg_with = _cfg(
            [
                _ws(
                    "demo",
                    self.ws_root,
                    [_project("app", self.repo, self.ws_root / "app")],
                )
            ]
        )
        self._apply(cfg_with)
        self.assertTrue(self.ws_root.is_dir())

        # Config always keeps >=1 workspace in practice (apply-config.py
        # rejects an empty workspaces[]); "demo" here stands in for whatever
        # the one remaining workspace is — the point under test is that
        # pruning scans the fixed workspaces-parent directly, not just
        # parents derived from the surviving list, so a *sole* removed
        # workspace still gets cleaned up.
        other_root = self.workspaces_parent / "other"
        report = self._apply(_cfg([_ws("other", other_root, [])]))

        self.assertFalse(self.ws_root.exists())
        self.assertTrue(other_root.exists())
        self.assertEqual(report.stale_workspace_dirs_removed, [str(self.ws_root)])

    def test_project_changes_add_and_remove_only_the_target_link(self) -> None:
        main_link = self.ws_root / "app"
        extra_link = self.ws_root / "app2"
        main = _project("app", self.repo, main_link)
        repo2 = self.tmp / "repo2"
        repo2.mkdir()
        extra = _project("app2", repo2, extra_link)
        original = _cfg([_ws("demo", self.ws_root, [main])])
        expanded = _cfg([_ws("demo", self.ws_root, [main, extra])])

        self._apply(original)
        main_inode = main_link.lstat().st_ino
        added = self._apply(expanded).workspaces[0]
        self.assertEqual(added.symlinks_created, [str(extra_link)])
        self.assertEqual(added.symlinks_removed, [])
        self.assertTrue(extra_link.is_symlink())
        self.assertEqual(extra_link.resolve(), repo2.resolve())

        removed = self._apply(original).workspaces[0]
        self.assertEqual(removed.symlinks_created, [])
        self.assertEqual(removed.symlinks_removed, [str(extra_link)])
        self.assertFalse(extra_link.is_symlink())
        self.assertEqual(main_link.lstat().st_ino, main_inode)
        self.assertTrue(repo2.is_dir())

    def test_disabled_workspace_is_skipped(self) -> None:
        cfg = _cfg(
            [
                {
                    "name": "demo",
                    "root": str(self.ws_root),
                    "enabled": False,
                    "projects": [],
                }
            ]
        )
        report = self._apply(cfg)
        self.assertEqual(report.workspaces, [])
        self.assertFalse(self.ws_root.exists())


if __name__ == "__main__":
    unittest.main()
