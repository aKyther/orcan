"""Safety contract for `orcan uninstall --purge-data`."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ._scripts_loader import load_script

uninstall_data = load_script("uninstall_data.py")


class PurgeTargetsTests(unittest.TestCase):
    def setUp(self) -> None:
        # Orcan's managed TMPDIR can be under /var, a protected system tree.
        directory = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)

    def test_default_nested_sandbox_is_preserved(self) -> None:
        data = self.base / "orcan"
        repo = data / "sandbox" / "app"
        repo.mkdir(parents=True)
        (repo / "README.md").write_text("keep\n", encoding="utf-8")
        (data / "cache").mkdir()
        (data / "cache" / "blob").write_text("drop\n", encoding="utf-8")
        (data / "orcan.config.json").write_text("{}\n", encoding="utf-8")

        kept = uninstall_data.purge_targets([data], [data / "sandbox"])

        self.assertEqual(kept, [(data / "sandbox").resolve()])
        self.assertEqual((repo / "README.md").read_text(encoding="utf-8"), "keep\n")
        self.assertFalse((data / "cache").exists())
        self.assertFalse((data / "orcan.config.json").exists())

    def test_external_projects_root_survives_full_data_removal(self) -> None:
        data = self.base / "orcan-data"
        projects = self.base / "projects"
        data.mkdir()
        projects.mkdir()
        (data / "cache").write_text("drop\n", encoding="utf-8")
        (projects / "repo").write_text("keep\n", encoding="utf-8")

        uninstall_data.purge_targets([data], [projects])

        self.assertFalse(data.exists())
        self.assertTrue((projects / "repo").is_file())

    def test_projects_root_equal_to_data_preserves_everything(self) -> None:
        data = self.base / "all-projects"
        data.mkdir()
        (data / "repo").write_text("keep\n", encoding="utf-8")

        uninstall_data.purge_targets([data], [data])

        self.assertTrue((data / "repo").is_file())

    def test_malformed_config_leaves_data_in_place(self) -> None:
        data = self.base / "data"
        data.mkdir()
        cache = data / "cache"
        cache.write_text("keep", encoding="utf-8")
        config = data / "orcan.config.json"
        config.write_text("{broken", encoding="utf-8")

        with patch(
            "sys.argv",
            ["uninstall_data.py", "--target", str(data), "--config", str(config)],
        ):
            self.assertEqual(uninstall_data.main(), 2)

        self.assertEqual(cache.read_text(encoding="utf-8"), "keep")

    def test_purge_does_not_follow_symlink_to_partially_protected_tree(self) -> None:
        data = self.base / "data"
        projects = self.base / "projects"
        data.mkdir()
        (projects / "protected").mkdir(parents=True)
        sibling = projects / "other-project.txt"
        sibling.write_text("external data", encoding="utf-8")
        alias = data / "sandbox"
        alias.symlink_to(projects, target_is_directory=True)
        (data / "cache").write_text("drop", encoding="utf-8")

        kept = uninstall_data.purge_targets([data], [alias / "protected"])

        self.assertEqual(kept, [projects / "protected"])
        self.assertTrue(alias.is_symlink())
        self.assertEqual(sibling.read_text(encoding="utf-8"), "external data")
        self.assertFalse((data / "cache").exists())

    def test_refuses_home_and_symlink_targets(self) -> None:
        with self.assertRaises(ValueError):
            uninstall_data.purge_targets([Path.home()], [])
        real = self.base / "real"
        link = self.base / "link"
        real.mkdir()
        link.symlink_to(real, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "refusing symlink purge target"):
            uninstall_data.purge_targets([link], [])


if __name__ == "__main__":
    unittest.main()
