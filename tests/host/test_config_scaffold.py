"""Regression tests for idempotent ``orcan init PATH`` scaffolding."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
SCAFFOLD = ROOT / "scripts" / "repository" / "config-scaffold.py"


@pytest.mark.parametrize(
    ("existing", "expected"),
    [
        (None, {"workspaces": []}),
        (
            {"tmux": {"initial_windows": 1}},
            {"tmux": {"initial_windows": 1}, "workspaces": []},
        ),
        (
            {
                "workspaces": [
                    {"name": "dev", "projects": [{"name": "repo", "path": "/repo"}]}
                ]
            },
            None,
        ),
        ({"projects": [{"name": "repo", "path": "/repo"}]}, None),
    ],
)
def test_init_scratch(tmp_path, existing, expected):
    command = [str(ROOT / "bin" / "orcan"), "--instance", "test", "init", "--scratch"]
    config = tmp_path / "instances" / "test" / "orcan.config.json"
    config.parent.mkdir(parents=True)
    if existing is not None:
        config.write_text(json.dumps(existing), encoding="utf-8")
    first_save = None
    for _ in range(1 if expected is None else 2):
        result = subprocess.run(
            command,
            env={**os.environ, "ORCAN_INSTANCES_ROOT": str(tmp_path)},
            text=True,
            capture_output=True,
            check=False,
        )
        if expected is None:
            assert result.returncode != 0
            assert "orcan enter --scratch" in result.stderr
            assert config.read_text(encoding="utf-8") == json.dumps(existing)
        else:
            assert result.returncode == 0, result.stderr
            assert json.loads(config.read_text(encoding="utf-8")) == expected
            current = config.read_bytes()
            if first_save is not None:
                assert current == first_save
            first_save = current


class ConfigScaffoldTests(unittest.TestCase):
    # The project path validator rejects /var, where Orcan can place TMPDIR.
    def test_workspace_metadata_is_rejected_before_config_is_written(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            home = Path(tmp)
            project = home / "workspaces" / "dev"
            project.mkdir(parents=True)
            config = home / "orcan.config.json"
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCAFFOLD),
                    "--config",
                    str(config),
                    "--project-dir",
                    str(project),
                    "--workspace",
                    "review",
                ],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(str(project), result.stderr)
            self.assertIn("workspace meta", result.stderr)
            self.assertFalse(config.exists())

    def test_sibling_worktrees_keep_repository_and_branch_labels(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp)
            repo = root / "api"
            repo.mkdir()

            def git(*args):
                subprocess.run(
                    ["git", "-C", str(repo), *args],
                    check=True,
                    capture_output=True,
                    text=True,
                )

            git("init")
            git(
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                "commit",
                "--allow-empty",
                "-m",
                "Initial",
            )
            first = root / "one" / "checkout"
            second = root / "two" / "checkout"
            git("worktree", "add", "-b", "feature/login", str(first))
            git("worktree", "add", "-b", "feature-login", str(second))
            config = root / "orcan.config.json"
            for project in (repo, first, second, first, second):
                result = subprocess.run(
                    [
                        sys.executable,
                        str(SCAFFOLD),
                        "--config",
                        str(config),
                        "--project-dir",
                        str(project),
                        "--workspace",
                        "acme",
                    ],
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            projects = json.loads(config.read_text())["workspaces"][0]["projects"]
            self.assertEqual(
                [p["name"] for p in projects],
                ["api", "api--feature-login", "api--feature-login--2"],
            )
            self.assertEqual(
                [p["path"] for p in projects], [str(repo), str(first), str(second)]
            )

    def test_existing_project_at_same_path_is_already_connected(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp)
            project = root / "api"
            project.mkdir()
            config = root / "orcan.config.json"
            args = [
                sys.executable,
                str(SCAFFOLD),
                "--config",
                str(config),
                "--project-dir",
                str(project),
                "--workspace",
                "acme",
            ]
            first = subprocess.run(args, text=True, capture_output=True, check=False)
            second = subprocess.run(args, text=True, capture_output=True, check=False)

            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("project already connected", second.stdout)
            cfg = json.loads(config.read_text(encoding="utf-8"))
            self.assertEqual(len(cfg["workspaces"][0]["projects"]), 1)


if __name__ == "__main__":
    unittest.main()
