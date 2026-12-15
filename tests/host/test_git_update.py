"""Host tests for orcan update --to / downgrade helpers (cli/lib/git.sh)."""

from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
GIT_SH = ROOT / "cli" / "lib" / "git.sh"
LOG_SH = ROOT / "cli" / "lib" / "log.sh"
DEPS_SH = ROOT / "cli" / "lib" / "deps.sh"


def _bash(
    script: str, *, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    full = f"""
set -Eeuo pipefail
ORCAN_NO_COLOR=1
source '{LOG_SH}'
source '{DEPS_SH}'
source '{GIT_SH}'
orcan_log_init
{script}
"""
    merged = dict(os.environ)
    if env:
        merged.update(env)
    return subprocess.run(
        ["bash", "-c", full],
        text=True,
        capture_output=True,
        env=merged,
        check=False,
    )


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def _init_tagged_repo(path: Path, tags: list[str]) -> None:
    _git(path, "init")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "test")
    (path / "VERSION").write_text("0.0.0\n", encoding="utf-8")
    _git(path, "add", "VERSION")
    _git(path, "commit", "-m", "init")
    for tag in tags:
        ver = tag.lstrip("v")
        (path / "VERSION").write_text(f"{ver}\n", encoding="utf-8")
        _git(path, "add", "VERSION")
        _git(path, "commit", "-m", f"release {tag}")
        _git(path, "tag", tag)
    # Self-origin so fetch --tags origin works offline.
    _git(path, "remote", "add", "origin", str(path))


def test_release_normalization_accepts_version_and_rejects_branch_name():
    result = _bash(
        "orcan_git_normalize_release_tag 1.2.3; "
        "orcan_git_normalize_release_tag v9.0.1; "
        "orcan_git_normalize_release_tag main"
    )
    assert result.returncode != 0
    assert result.stdout.splitlines() == ["v1.2.3", "v9.0.1"]


def test_release_navigation_rolls_back_one_step_and_pins_an_explicit_version(tmp_path):
    _init_tagged_repo(tmp_path, ["v0.1.0", "v0.2.0", "v0.3.0"])
    _git(tmp_path, "switch", "--detach", "v0.3.0")
    env = {"ORCAN_ROOT": str(tmp_path), "ORCAN_DATA": str(tmp_path / "data")}

    def current_tag():
        result = _bash("orcan_git_local_release_tag", env=env)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    previous = _bash("orcan_git_downgrade", env=env)
    assert previous.returncode == 0, previous.stderr
    assert current_tag() == "v0.2.0"

    refused = _bash("orcan_git_downgrade v0.3.0", env=env)
    assert refused.returncode != 0
    assert "newer" in refused.stderr
    assert current_tag() == "v0.2.0"

    pinned = _bash("orcan_git_upgrade to 0.1.0", env=env)
    assert pinned.returncode == 0, pinned.stderr
    assert current_tag() == "v0.1.0"


def test_development_tags_do_not_allow_implicit_rollback(tmp_path):
    _init_tagged_repo(tmp_path, ["v0.1.0"])
    _git(tmp_path, "switch", "--detach")
    (tmp_path / "VERSION").write_text("9.9.9\n")
    _git(tmp_path, "add", "VERSION")
    _git(tmp_path, "commit", "-m", "development version")
    _git(tmp_path, "tag", "checkpoint/v9.9.9")
    _git(tmp_path, "tag", "v9.9.9-rc.1")
    env = {"ORCAN_ROOT": str(tmp_path), "ORCAN_DATA": str(tmp_path / "data")}

    latest = _bash("orcan_git_latest_release_tag", env=env)
    assert latest.returncode == 0, latest.stderr
    assert latest.stdout.strip() == "v0.1.0"

    local = _bash("orcan_git_local_release_tag", env=env)
    assert local.returncode != 0
    assert local.stdout == ""

    refused = _bash("orcan_git_downgrade", env=env)
    assert refused.returncode != 0
    assert "not on a release tag" in refused.stderr
    assert (tmp_path / "VERSION").read_text() == "9.9.9\n"


class UpdateDowngradeCliTests(unittest.TestCase):
    def _cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(ROOT / "bin" / "orcan"), *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            env={**os.environ, "ORCAN_NO_COLOR": "1"},
            check=False,
        )

    def test_help_documents_version_pin_commands(self) -> None:
        update = self._cli("update", "--help")
        upgrade = self._cli("upgrade", "--help")
        downgrade = self._cli("downgrade", "--help")
        self.assertEqual(update.returncode, 0, update.stderr)
        self.assertEqual(upgrade.returncode, 0, upgrade.stderr)
        self.assertEqual(downgrade.returncode, 0, downgrade.stderr)
        self.assertIn("Dev channel", update.stdout)
        self.assertIn("--to VERSION", upgrade.stdout)
        self.assertIn("version tag in vX.Y.Z format", upgrade.stdout)
        self.assertIn("previous SemVer release", downgrade.stdout)

    def test_update_rejects_release_only_arguments(self) -> None:
        result = self._cli("update", "--main")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown argument", result.stderr)

    def test_downgrade_requires_version_after_to(self) -> None:
        result = self._cli("downgrade", "--to")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--to needs a version", result.stderr)


if __name__ == "__main__":
    unittest.main()
